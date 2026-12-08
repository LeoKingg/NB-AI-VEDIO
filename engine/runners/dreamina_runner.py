"""Built-in Dreamina Canvas runner + zero-cost tail-frame & voice-anchor extractors."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import struct
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ..cli_probe import find_external_cli
from ..doctor import _find_ffmpeg
from ..ingest import ingest_bytes
from ..project_state import (
    bind_actor_audio,
    get_video_blind_audit_status,
    load_manifest,
    normalize_act_id,
    phase4_status,
    register_video_clip_version,
    save_manifest,
    save_video_qa,
)
from ..qa_visual import build_video_qa_sheet, inspect_video_clip, probe_video_meta
from ..registry import REGISTRY_ROOT, load_models
from ..services import run_and_persist_video_lint
from ..storage import MANIFEST_LOCK, ManifestError, project_dir, sandbox_path, utcnow
from ..video_linter import parse_video_document, resolve_binding_target
from .common import find_cached_remote_by_sha256, find_key, parse_json_output, record_remote_ref, resolve_proxy_env


def _resolve_dreamina_bin() -> str:
    found = find_external_cli("dreamina-canvas")
    return str(found) if found else "dreamina-canvas"


def _run_dc(dc_bin: str, args: list[str], env: dict[str, str], *, timeout: int = 180) -> tuple[int, dict[str, Any], str, str]:
    cmd = [dc_bin, "--format", "json", "--non-interactive", "--yes", *args]
    transient_markers = ("eof", "tls", "connection reset", "timed out")
    max_attempts = 3
    for attempt in range(max_attempts):
        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        parsed = parse_json_output(stdout)
        if proc.returncode == 0:
            return proc.returncode, parsed, stdout, stderr
        if proc.returncode in {2, 10}:
            return proc.returncode, parsed, stdout, stderr
        combined = f"{stdout}\n{stderr}".lower()
        if attempt + 1 < max_attempts and any(marker in combined for marker in transient_markers):
            time.sleep(2)
            continue
        return proc.returncode, parsed, stdout, stderr
    return 1, {}, "", ""


def _substitute_ref_aliases(prompt: str, upload_specs: list[dict[str, str]], sha_to_res: dict[str, str]) -> str:
    """Replace {{alias}} tokens with {{res:<resourceId>}} using resolved Dreamina uploads."""
    result = prompt
    for sp in upload_specs:
        alias = str(sp.get("role") or "").strip()
        if alias in {"", "first_frame", "last_frame", "ref"}:
            continue
        rid = sha_to_res.get(sp["sha256"]) or sp["cached_resource_id"]
        if alias and rid:
            result = result.replace(f"{{{{{alias}}}}}", f"{{{{res:{rid}}}}}")
    return result


def _probe_image_size(path: Path) -> tuple[int, int] | None:
    """Fast stdlib-only header probe for PNG/JPEG/WEBP image dimensions."""
    try:
        data = path.read_bytes()[:65536]
    except OSError:
        return None
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return (w, h) if w > 0 and h > 0 else None
    if len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return (w, h)
        if chunk == b"VP8 " and len(data) >= 30:
            w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
            h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
            return (w, h) if w > 0 and h > 0 else None
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        idx = 2
        n = len(data)
        while idx + 4 < n:
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            idx += 2
            if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                continue
            if idx + 2 > n:
                break
            seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3) and idx + 7 <= n:
                h, w = struct.unpack(">HH", data[idx + 3 : idx + 7])
                return (w, h) if w > 0 and h > 0 else None
            idx += max(2, seg_len)
    return None


def _measure_frame_yavg(ffmpeg_bin: str, img_path: Path) -> float:
    proc = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(img_path), "-vf", "signalstats,metadata=mode=print:file=-", "-f", "null", "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    m = re.search(r"lavfi\.signalstats\.YAVG=([0-9.]+)", (proc.stdout or "") + "\n" + (proc.stderr or ""))
    return float(m.group(1)) if m else 128.0


def _infer_tail_chain_depth(manifest: dict[str, Any], clip_rel_path: str) -> int:
    """Compute how many consecutive tail-frame hops produced the source clip."""
    cleaned = clip_rel_path.replace("\\", "/")
    stem = Path(cleaned).stem
    base_seg = re.sub(r"_v\d+$", "", stem)
    # Check if any existing unit records tail_chain_depth tied to this segment/clip.
    max_depth = 0
    for u in (manifest.get("units") or {}).values():
        for v in u.get("versions") or []:
            remote = v.get("remote") or {}
            if v.get("channel") == "tail_extract":
                src = str(remote.get("source_clip") or "").replace("\\", "/")
                if src == cleaned or (base_seg and base_seg in str(u.get("id") or "")):
                    max_depth = max(max_depth, int(remote.get("tail_chain_depth") or 1))
    # Also inspect manifest.tail_chains if tracked per clip
    chains = (manifest.get("project") or {}).get("tail_extract_chains") or {}
    if cleaned in chains:
        max_depth = max(max_depth, int(chains[cleaned] or 0))
    if base_seg in chains:
        max_depth = max(max_depth, int(chains[base_seg] or 0))
    return max_depth


def extract_video_tail_frame(
    slug: str,
    clip_rel_path: str,
    target_unit_id: str,
    *,
    max_chain_depth: int = 2,
    allow_deep_chain: bool = False,
    auto_create_unit: bool = True,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Smart zero-cost tail-frame extractor: avoids dark/blurry tail frames and enforces max 2-gen relay (G5-03)."""
    ffmpeg_info = _find_ffmpeg()
    if not ffmpeg_info.get("found") or not ffmpeg_info.get("path"):
        raise RuntimeError("ffmpeg not found; required for extract-tail")
    ffmpeg_bin = str(ffmpeg_info["path"])
    root = project_dir(slug, projects_root)
    norm_clip = clip_rel_path.replace("\\", "/")
    clip_path = sandbox_path(root, norm_clip)
    if not clip_path.is_file():
        raise FileNotFoundError(f"Clip not found: {clip_path}")

    manifest = load_manifest(slug, projects_root)
    prev_depth = _infer_tail_chain_depth(manifest, norm_clip)
    new_depth = prev_depth + 1
    if new_depth > max_chain_depth and not allow_deep_chain:
        raise ManifestError(
            f"尾帧连续接力已达 {max_chain_depth} 代工艺红线（本次为第 {new_depth} 代，来源：{norm_clip}），"
            "继续接力易导致画质塌方与人脸漂移；请回退原始高清角色/空间底座清零重启（或显式传 allow_deep_chain=True 覆盖）。"
        )

    # Auto-create continuation unit if missing so ad-hoc continuation clips don't fail on ingest.
    if target_unit_id not in (manifest.get("units") or {}):
        if not auto_create_unit:
            raise ManifestError(f"Unknown unit: {target_unit_id}")
        with MANIFEST_LOCK:
            m_u = load_manifest(slug, projects_root)
            if target_unit_id not in m_u.setdefault("units", {}):
                act_m = re.search(r"(?:ACT|E)(\d+)", target_unit_id, re.IGNORECASE)
                act_val = normalize_act_id(act_m.group(1)) if act_m else "01"
                m_u["units"][target_unit_id] = {
                    "id": target_unit_id,
                    "layer": "shot",
                    "kind": "image",
                    "act": act_val,
                    "shot_id": re.sub(r"-(?:START|MID|END)$", "", target_unit_id),
                    "shot_uid": target_unit_id,
                    "keyframe_slot": "start",
                    "prompt": f"Tail frame extracted from {norm_clip}",
                    "prompt_cn": f"从 {norm_clip} 抽取的续接首帧",
                    "refs": [],
                    "depends_on": [],
                    "aux_inputs": [],
                    "dirty": False,
                    "lint_status": "PASS",
                    "review_status": "pending",
                    "review_note": "",
                    "fallback_route": None,
                    "approved_version": None,
                    "versions": [],
                }
                save_manifest(slug, m_u, projects_root)

    # Sample multiple offsets within the last 0.5s and pick the cleanest non-black, sharpest frame.
    offsets = (-0.08, -0.20, -0.35, -0.48)
    best: dict[str, Any] | None = None
    candidates_checked: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="tail_") as td:
        td_path = Path(td)
        for idx, off in enumerate(offsets):
            cand_jpg = td_path / f"{target_unit_id}_cand_{idx}.jpg"
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-sseof", f"{off:.2f}", "-i", str(clip_path), "-frames:v", "1", "-q:v", "2", str(cand_jpg)],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode != 0 or not cand_jpg.is_file() or cand_jpg.stat().st_size == 0:
                continue
            yavg = _measure_frame_yavg(ffmpeg_bin, cand_jpg)
            size_bytes = cand_jpg.stat().st_size
            is_dark = yavg < 22.0
            score = (0.0 if is_dark else 100000.0) + float(size_bytes) + (off * 1000.0)
            entry = {
                "offset_sec": off,
                "yavg": round(yavg, 2),
                "size_bytes": size_bytes,
                "is_dark": is_dark,
                "score": score,
                "bytes": cand_jpg.read_bytes(),
                "name": f"{target_unit_id}_tail.jpg",
            }
            candidates_checked.append({k: v for k, v in entry.items() if k not in {"bytes", "name", "score"}})
            if best is None or entry["score"] > best["score"]:
                best = entry

        if best is None:
            raise RuntimeError(f"Failed to extract tail frame from {clip_rel_path}")

        ing = ingest_bytes(
            slug,
            target_unit_id,
            best["bytes"],
            best["name"],
            projects_root=projects_root,
            channel="tail_extract",
            remote={
                "source_clip": norm_clip,
                "tail_chain_depth": new_depth,
                "selected_offset_sec": best["offset_sec"],
                "yavg": best["yavg"],
            },
        )
    with MANIFEST_LOCK:
        m_c = load_manifest(slug, projects_root)
        chains = m_c.setdefault("project", {}).setdefault("tail_extract_chains", {})
        chains[target_unit_id] = new_depth
        save_manifest(slug, m_c, projects_root)
    return {
        "status": "ok",
        "unit_id": target_unit_id,
        "source_clip": clip_rel_path,
        "tail_chain_depth": new_depth,
        "selected_offset_sec": best["offset_sec"],
        "yavg": best["yavg"],
        "is_dark_warning": best["is_dark"],
        "candidates_checked": candidates_checked,
        **ing,
    }


def _analyze_audio_qa(ffmpeg_bin: str, wav_path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(wav_path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    log = (proc.stdout or "") + "\n" + (proc.stderr or "")
    mean_m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", log)
    max_m = re.search(r"max_volume:\s*([-\d.]+)\s*dB", log)
    mean_db = float(mean_m.group(1)) if mean_m else -91.0
    max_db = float(max_m.group(1)) if max_m else -91.0
    issues: list[str] = []
    if mean_db < -42.0:
        issues.append("near_silent_audio")
    if max_db >= -0.2:
        issues.append("clipping_distortion_risk")
    return {
        "status": "WARN" if issues else "PASS",
        "mean_volume_db": round(mean_db, 2),
        "max_volume_db": round(max_db, 2),
        "issues": issues,
    }


def extract_actor_voice_anchor(
    slug: str,
    clip_rel_path: str,
    actor_id: str,
    *,
    start_sec: float = 0.0,
    duration_sec: float = 4.0,
    strict_qa: bool = False,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Zero-cost extract a 3-5s clean WAV voice sample with audio QA & versioned backup (G5-03)."""
    ffmpeg_info = _find_ffmpeg()
    if not ffmpeg_info.get("found") or not ffmpeg_info.get("path"):
        raise RuntimeError("ffmpeg not found; required for extract-voice")
    ffmpeg_bin = str(ffmpeg_info["path"])
    root = project_dir(slug, projects_root)
    clip_path = sandbox_path(root, clip_rel_path.replace("\\", "/"))
    if not clip_path.is_file():
        raise FileNotFoundError(f"Clip not found: {clip_path}")

    rel_audio = f"assets/audio/{actor_id}_ref.wav"
    out_wav = sandbox_path(root, rel_audio)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    versions_dir = out_wav.parent / "versions"
    versions_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="voice_") as td:
        tmp_wav = Path(td) / f"{actor_id}_ref.wav"
        proc = subprocess.run(
            [
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{max(0.0, float(start_sec)):.3f}",
                "-t", f"{max(1.0, float(duration_sec)):.3f}",
                "-i", str(clip_path),
                "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1",
                str(tmp_wav),
            ],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not tmp_wav.is_file():
            raise RuntimeError(f"Failed to extract actor audio: {proc.stderr[:300]}")
        audio_qa = _analyze_audio_qa(ffmpeg_bin, tmp_wav)
        if strict_qa and audio_qa["issues"]:
            raise ManifestError(
                f"干声质检未通过（{', '.join(audio_qa['issues'])}，mean={audio_qa['mean_volume_db']}dB, max={audio_qa['max_volume_db']}dB），已拦截覆盖角色声纹。"
            )
        # Preserve version history so prior voice anchor is never silently destroyed.
        existing_vers = sorted(versions_dir.glob(f"{actor_id}_ref_v*.wav"))
        next_idx = len(existing_vers) + 1
        backup_rel: str | None = None
        if out_wav.is_file() and next_idx == 1:
            bak_path = versions_dir / f"{actor_id}_ref_v1.wav"
            shutil.copy2(out_wav, bak_path)
            backup_rel = bak_path.relative_to(root.resolve()).as_posix()
            next_idx = 2
        shutil.copy2(tmp_wav, out_wav)
        ver_path = versions_dir / f"{actor_id}_ref_v{next_idx}.wav"
        shutil.copy2(tmp_wav, ver_path)
        ver_rel = ver_path.relative_to(root.resolve()).as_posix()

    bind_actor_audio(slug, actor_id, rel_audio, projects_root=projects_root)
    return {
        "status": "ok",
        "actor_id": actor_id,
        "ref_audio_path": rel_audio,
        "versioned_path": ver_rel,
        "backup_path": backup_rel,
        "audio_qa": audio_qa,
        "size_bytes": out_wav.stat().st_size,
    }


def _map_dreamina_model(manifest: dict[str, Any], override_model: str | None) -> str:
    raw = str(override_model or (manifest.get("project") or {}).get("default_video_model") or "seedance-2.5").strip().lower()
    mapping = {
        "seedance-2.5": "seedance_2.5",
        "seedance_2.5": "seedance_2.5",
        "seedance-2.5-draft": "Seedance_2.5_draft",
        "seedance_2.5_draft": "Seedance_2.5_draft",
        "seedance-2.5-flash": "seedance_2.5_flash",
        "seedance_2.5_flash": "seedance_2.5_flash",
        "seedance-2.0": "seedance_2.0_mini",
        "seedance-2.0-mini": "seedance_2.0_mini",
        "seedance_2.0_mini": "seedance_2.0_mini",
        "seedance-2.0-fast": "seedance_2.0_fast",
        "seedance_2.0_fast": "seedance_2.0_fast",
        "seedance-2.0-pro": "seedance_2.0",
        "seedance_2.0": "seedance_2.0",
    }
    return mapping.get(raw, raw.replace("-", "_"))


def _resolve_platform_ratio(manifest: dict[str, Any]) -> str:
    platform = str((manifest.get("project") or {}).get("platform") or "").strip().lower()
    if "9x16" in platform or "9:16" in platform:
        return "9:16"
    if "239x1" in platform or "2.39" in platform or "21:9" in platform or "21x9" in platform:
        return "21:9"
    return "16:9"


def _resolve_video_resolution(manifest: dict[str, Any], norm_act: str, override_resolution: str | None) -> str:
    if override_resolution:
        clean = str(override_resolution).strip().lower()
        if clean not in {"480p", "720p", "1080p"}:
            raise ManifestError(f"不支持的视频分辨率档位：{override_resolution}（可选 480p / 720p / 1080p）")
        return clean
    budget = str((manifest.get("project") or {}).get("budget_track") or "free_preview").strip()
    if norm_act == "00" and budget == "free_preview":
        return "480p"
    return "720p"


def _ratio_float(ratio_str: str) -> float:
    if ratio_str == "9:16":
        return 9.0 / 16.0
    if ratio_str == "21:9":
        return 21.0 / 9.0
    return 16.0 / 9.0


def _validate_video_ref_slots_and_ratios(
    seg_id: str,
    dc_model: str,
    target_ratio: str,
    upload_specs: list[dict[str, str]],
    registry_root: Path | None,
    *,
    strict_ratio: bool = False,
) -> list[str]:
    """Validate total/per-type reference slot limits (P0) and cross-aspect-ratio compatibility (G5-S2)."""
    card_id = "seedance-2.0" if "2.0" in dc_model else "seedance-2.5"
    try:
        models = load_models(registry_root or REGISTRY_ROOT)
    except Exception:
        models = {}
    caps = (models.get(card_id) or {}).get("capabilities") or {}
    is_flash = "flash" in dc_model.lower()
    max_total = 20 if is_flash else int(caps.get("max_refs") or (15 if card_id == "seedance-2.0" else 50))
    by_type_cap = (
        {"image": 10, "video": 5, "audio": 5}
        if is_flash
        else {str(k): int(v) for k, v in (caps.get("max_refs_by_type") or {}).items()}
    )

    if len(upload_specs) > max_total:
        raise ManifestError(f"{seg_id} 总参考槽位（{len(upload_specs)}个）超出模型 {dc_model} 上限（{max_total}个）")

    counts: dict[str, int] = {"image": 0, "video": 0, "audio": 0}
    ratio_warnings: list[str] = []
    target_ar = _ratio_float(target_ratio)

    for sp in upload_specs:
        ext = Path(sp.get("abs_path") or sp.get("rel") or "").suffix.lower()
        if ext in {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}:
            mtype = "audio"
        elif ext in {".mp4", ".mov", ".webm", ".mkv"}:
            mtype = "video"
        else:
            mtype = "image"
        counts[mtype] += 1
        if by_type_cap.get(mtype) and counts[mtype] > by_type_cap[mtype]:
            raise ManifestError(
                f"{seg_id} 的 {mtype} 类参考槽位（{counts[mtype]}个）超出模型 {dc_model} 上限（{by_type_cap[mtype]}个），防多图挤占干声槽位"
            )
        if mtype == "image" and sp.get("abs_path"):
            dims = _probe_image_size(Path(sp["abs_path"]))
            if dims and dims[1] > 0:
                img_ar = dims[0] / dims[1]
                divergence = max(img_ar / target_ar, target_ar / img_ar)
                if divergence > 1.85:
                    msg = (
                        f"{seg_id} 参考图 {sp.get('rel')} 画幅（{dims[0]}x{dims[1]}）与成片目标画幅 {target_ratio} 差异过大（{divergence:.2f}x），存在裁切变形风险"
                    )
                    if strict_ratio:
                        raise ManifestError(msg)
                    ratio_warnings.append(msg)
    return ratio_warnings


def _next_clip_output_path(out_dir: Path, seg_id: str) -> tuple[Path, str]:
    """Allocate non-overwriting versioned MP4 path: S01_v1.mp4, S01_v2.mp4, ... (G5-02)."""
    existing_nums: list[int] = []
    if (out_dir / f"{seg_id}.mp4").is_file():
        existing_nums.append(1)
    for p in out_dir.glob(f"{seg_id}_v*.mp4"):
        m = re.fullmatch(rf"{re.escape(seg_id)}_v(\d+)", p.stem)
        if m:
            existing_nums.append(int(m.group(1)))
    next_n = max(existing_nums, default=0) + 1
    ver = f"v{next_n}"
    return out_dir / f"{seg_id}_{ver}.mp4", ver


def _quote_signature(
    target_canvas_id: str,
    item: dict[str, Any],
    final_prompt: str,
    ref_rids: list[str],
) -> str:
    payload = {
        "canvas": target_canvas_id,
        "model": item["model"],
        "mode": item["mode"],
        "ratio": item["ratio"],
        "resolution": item["resolution"],
        "duration": item["duration"],
        "prompt": final_prompt,
        "refs": ref_rids,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _resolve_upload_specs(seg: dict[str, Any], root: Path, manifest: dict[str, Any]) -> list[dict[str, str]]:
    binding = seg.get("binding") or {}
    specs: list[dict[str, str]] = []
    targets: list[tuple[str, str]] = []
    if binding.get("first_frame"):
        targets.append(("first_frame", str(binding["first_frame"])))
    if binding.get("last_frame"):
        targets.append(("last_frame", str(binding["last_frame"])))
    for ref_item in binding.get("refs") or []:
        targets.append((str(ref_item.get("alias") or "ref"), str(ref_item.get("target") or "")))

    for role, target in targets:
        unit, rel, err = resolve_binding_target(target, root, manifest)
        if err or not rel:
            raise ManifestError(f"{seg['id']} 绑定资源无效 ({err}): {target}")
        abs_path = (root / rel).resolve()
        sha = hashlib.sha256(abs_path.read_bytes()).hexdigest() if abs_path.is_file() else ""
        ver = str((unit or {}).get("approved_version") or "")
        uid = str((unit or {}).get("id") or "")
        cached_res = find_cached_remote_by_sha256(manifest, sha, "dreamina_resource_id") if sha else None
        specs.append({
            "role": role,
            "target": target,
            "rel": rel,
            "abs_path": str(abs_path),
            "sha256": sha,
            "unit_id": uid,
            "version": ver,
            "cached_resource_id": cached_res or "",
        })
    return specs


def _extract_quote_credits(quote_data: Any) -> int:
    raw = find_key(quote_data, ["minimumCreditCeiling", "credits", "creditCost", "cost", "estimatedCredits"])
    try:
        return max(0, int(round(float(raw)))) if raw is not None else 0
    except (TypeError, ValueError):
        return 0


def run_dreamina_batch(
    slug: str,
    script_file: str,
    *,
    act: str | None = None,
    model: str | None = None,
    resolution: str | None = None,
    quote_only: bool = False,
    confirm_ceiling: int | None = None,
    canvas_id: str | None = None,
    live_quote: bool = False,
    force_resubmit: bool = False,
    strict_ratio: bool = False,
    max_upload_workers: int = 3,
    poll_interval: float = 5.0,
    dry_run: bool = False,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Run Dreamina video batch with Phase-4, blind-audit, live quote cache, slot/ratio checks, resume & v1/v2 versioning."""
    manifest = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    norm_act = normalize_act_id(act) if act else "01"
    ready, blockers = phase4_status(manifest, project_root=root, act=norm_act)
    if not ready:
        raise ManifestError(f"阶段 4 闸门未解锁 (act={norm_act})：{', '.join(blockers)}")

    target_path = (root / script_file).resolve()
    if target_path != root.resolve() and root.resolve() not in target_path.parents:
        raise ManifestError("Video script path escapes project sandbox")
    lint_res = run_and_persist_video_lint(slug, target_path, model_id=model, act=norm_act, projects_root=projects_root, registry_root=registry_root)
    if lint_res["status"] != "PASS":
        raise ManifestError(f"视频机械门禁未通过（P0={lint_res['p0']}），已拦截生成")

    parsed = parse_video_document(target_path.read_text(encoding="utf-8"))
    segments = parsed.get("segments") or []
    if not segments:
        raise ManifestError(f"未在 {script_file} 中找到视频分镜段")

    dc_model = _map_dreamina_model(manifest, model)
    platform_ratio = _resolve_platform_ratio(manifest)
    target_resolution = _resolve_video_resolution(manifest, norm_act, resolution)
    plan_items: list[dict[str, Any]] = []
    all_ratio_warnings: list[str] = []
    for seg in segments:
        specs = _resolve_upload_specs(seg, root, manifest)
        binding = seg.get("binding") or {}
        if binding.get("has_ref"):
            mode = "m2v"
        elif binding.get("first_frame") or binding.get("last_frame"):
            mode = "first_last_frame"
        else:
            mode = "t2v"
        ratio_warns = _validate_video_ref_slots_and_ratios(
            seg["id"], dc_model, platform_ratio, specs, registry_root, strict_ratio=strict_ratio
        )
        all_ratio_warnings.extend(ratio_warns)
        dur = int(round(float(seg.get("total_duration") or (seg.get("table") or {}).get("duration_sec") or 5.0)))
        plan_items.append({
            "seg_id": seg["id"],
            "mode": mode,
            "duration": dur,
            "model": dc_model,
            "ratio": platform_ratio,
            "resolution": target_resolution,
            "prompt": seg["body"],
            "expect_dialogue": bool(seg.get("dialogues")),
            "upload_specs": specs,
            "ratio_warnings": ratio_warns,
        })

    if dry_run:
        return {
            "slug": slug,
            "act": norm_act,
            "status": "dry_run",
            "ratio": platform_ratio,
            "resolution": target_resolution,
            "ratio_warnings": all_ratio_warnings,
            "message": "离线预演完成（未连网询价与扣费）；请执行 --quote-only 获取实价报价单，再传 --confirm-ceiling <总积分上限> 启动生成。",
            "segments": [
                {k: v for k, v in item.items() if k != "prompt"}
                for item in plan_items
            ],
        }

    is_quote_only = bool(quote_only or live_quote)
    if not is_quote_only and confirm_ceiling is None:
        return {
            "slug": slug,
            "act": norm_act,
            "status": "quote_required",
            "ratio": platform_ratio,
            "resolution": target_resolution,
            "ratio_warnings": all_ratio_warnings,
            "message": "请先运行 --quote-only 获取云端实价报价单并确认总积分后，再传 --confirm-ceiling <整批总积分上限> 启动真实生成（绝不未经确认扣费）。",
            "segments": [
                {k: v for k, v in item.items() if k != "prompt"}
                for item in plan_items
            ],
        }

    if not is_quote_only:
        if int(confirm_ceiling) <= 0:
            raise ManifestError("整批预算上限（--confirm-ceiling）必须为正整数")
        if norm_act != "00" and target_resolution != "480p":
            audit_status, _ = get_video_blind_audit_status(manifest, target_path, root)
            if audit_status != "PASS":
                raise ManifestError(
                    f"阶段 4 正式扣费前独立视频盲审未通过（当前状态：{audit_status}）；"
                    "请先由独立只读上下文盲审通过后运行 studio.py video-blind-audit 记账。"
                )
        pre_quotes = (manifest.get("project") or {}).get("dreamina_quoted_nodes") or {}
        pre_inflight = (manifest.get("project") or {}).get("dreamina_inflight_jobs") or {}
        pre_clips = manifest.get("video_clips") or {}
        missing_act_quotes = []
        for it in plan_items:
            q_k = f"E{norm_act}:{it['seg_id']}"
            c_k = f"E{norm_act}/{it['seg_id']}"
            has_q = isinstance(pre_quotes.get(q_k), dict) and bool(pre_quotes[q_k].get("node_id"))
            has_inf = (not force_resubmit) and isinstance(pre_inflight.get(q_k), dict) and bool(pre_inflight[q_k].get("op_ref"))
            has_done = (not force_resubmit) and bool((pre_clips.get(c_k) or {}).get("versions"))
            if not (has_q or has_inf or has_done):
                missing_act_quotes.append(it["seg_id"])
        if missing_act_quotes:
            raise ManifestError(
                f"以下片段未完成实价询价，严禁直接开机：{', '.join(missing_act_quotes)}。"
                "请先运行 `studio.py run-dreamina <slug> --file ... --quote-only` 获取真实报价。"
            )

    dc_bin = _resolve_dreamina_bin()
    env = resolve_proxy_env()
    proj_cfg = manifest.get("project") or {}
    existing_canvas_id = str(proj_cfg.get("dreamina_canvas_id") or "").strip()
    target_canvas_id = str(canvas_id or existing_canvas_id).strip()
    if not target_canvas_id:
        rc, data, out, err = _run_dc(dc_bin, ["canvas", "create", str(proj_cfg.get("title") or slug)], env)
        if rc != 0 or not data.get("ok"):
            raise RuntimeError(f"Dreamina canvas create failed: {(out or err)[:400]}")
        target_canvas_id = str(find_key(data.get("data"), ["projectId", "canvasId", "id"]) or "")
        if not target_canvas_id:
            raise RuntimeError("Dreamina canvas create returned no canvasId")
    if target_canvas_id != existing_canvas_id:
        with MANIFEST_LOCK:
            m2 = load_manifest(slug, projects_root)
            m2.setdefault("project", {})["dreamina_canvas_id"] = target_canvas_id
            save_manifest(slug, m2, projects_root)

    # Deduplicate uploads by sha256 and upload missing ones concurrently (max 3 workers).
    unique_to_upload: dict[str, dict[str, str]] = {}
    sha_to_res: dict[str, str] = {}
    for item in plan_items:
        for sp in item["upload_specs"]:
            if sp["cached_resource_id"]:
                sha_to_res[sp["sha256"]] = sp["cached_resource_id"]
            elif sp["sha256"] and sp["sha256"] not in unique_to_upload:
                unique_to_upload[sp["sha256"]] = sp

    def _upload_one(sp: dict[str, str]) -> tuple[str, dict[str, str], str]:
        rc, data, out, err = _run_dc(
            dc_bin,
            [
                "resource", "upload",
                "--project-id", target_canvas_id,
                "--file", sp["abs_path"],
                "--import-kind", "external_generated",
                "--name", Path(sp["rel"]).stem,
            ],
            env,
            timeout=120,
        )
        if rc != 0 or not data.get("ok"):
            raise RuntimeError(f"Dreamina upload failed for {sp['rel']}: {(out or err)[:300]}")
        res_id = str(find_key(data.get("data"), ["resourceId", "id"]) or "")
        if not res_id:
            raise RuntimeError(f"Dreamina upload returned empty resourceId for {sp['rel']}")
        return sp["sha256"], sp, res_id

    if unique_to_upload:
        with ThreadPoolExecutor(max_workers=max(1, min(3, int(max_upload_workers)))) as pool:
            for sha, sp, res_id in pool.map(_upload_one, unique_to_upload.values()):
                sha_to_res[sha] = res_id
                if sp["unit_id"] and sp["version"]:
                    record_remote_ref(
                        slug,
                        sp["unit_id"],
                        sp["version"],
                        {"dreamina_canvas_id": target_canvas_id, "dreamina_resource_id": res_id},
                        projects_root=projects_root,
                    )

    if is_quote_only:
        quoted_segments: list[dict[str, Any]] = []
        quoted_records: dict[str, dict[str, Any]] = {}
        total_credits = 0
        for idx, item in enumerate(plan_items):
            sid = item["seg_id"]
            final_prompt = _substitute_ref_aliases(item["prompt"], item["upload_specs"], sha_to_res)
            ref_rids = [
                str(sha_to_res.get(sp["sha256"]) or sp["cached_resource_id"])
                for sp in item["upload_specs"]
            ]
            cmd = [
                "node", "create", "video",
                "--project-id", target_canvas_id,
                "--title", f"E{norm_act}-{sid} ({item['duration']}s)",
                "--model", item["model"],
                "--mode", item["mode"],
                "--ratio", item["ratio"],
                "--resolution", item["resolution"],
                "--duration", str(item["duration"]),
                "--prompt", final_prompt,
                "--x", str(idx * 420),
                "--y", "100",
            ]
            if item["mode"] == "first_last_frame":
                for sp, rid in zip(item["upload_specs"], ref_rids):
                    if sp["role"] == "first_frame":
                        cmd.extend(["--first-frame", f"res:{rid}"])
                    elif sp["role"] == "last_frame":
                        cmd.extend(["--last-frame", f"res:{rid}"])
                    else:
                        cmd.extend(["--ref", f"res:{rid}"])
            else:
                for rid in ref_rids:
                    cmd.extend(["--ref", f"res:{rid}"])
            rc, data, out, err = _run_dc(dc_bin, cmd, env, timeout=180)
            if rc != 0 or not data.get("ok"):
                quoted_segments.append({"seg_id": sid, "status": "draft_failed", "error": (out or err)[:400]})
                continue
            d = data.get("data") or {}
            node_id = str(find_key(d, ["nodeId"]) or "")
            rc_q, data_q, out_q, err_q = _run_dc(
                dc_bin,
                ["node", "quote", "--project-id", target_canvas_id, "--node-id", node_id],
                env,
                timeout=60,
            )
            if rc_q != 0 or not data_q.get("ok"):
                quoted_segments.append({
                    "seg_id": sid,
                    "mode": item["mode"],
                    "duration": item["duration"],
                    "model": item["model"],
                    "ratio": item["ratio"],
                    "resolution": item["resolution"],
                    "node_id": node_id,
                    "status": "quote_failed",
                    "error": (out_q or err_q)[:400],
                })
                continue
            quote_payload = data_q.get("data") or {}
            seg_credits = _extract_quote_credits(quote_payload)
            total_credits += seg_credits
            if node_id:
                quoted_records[f"E{norm_act}:{sid}"] = {
                    "node_id": node_id,
                    "sig": _quote_signature(target_canvas_id, item, final_prompt, ref_rids),
                    "credits": seg_credits,
                    "quote": quote_payload,
                }
            quoted_segments.append({
                "seg_id": sid,
                "mode": item["mode"],
                "duration": item["duration"],
                "model": item["model"],
                "ratio": item["ratio"],
                "resolution": item["resolution"],
                "node_id": node_id,
                "credits": seg_credits,
                "status": "quoted",
                "quote": quote_payload,
            })
        if quoted_records:
            with MANIFEST_LOCK:
                m_q = load_manifest(slug, projects_root)
                m_q.setdefault("project", {}).setdefault("dreamina_quoted_nodes", {}).update(quoted_records)
                save_manifest(slug, m_q, projects_root)
        return {
            "slug": slug,
            "act": norm_act,
            "status": "live_quoted",
            "total_credits": total_credits,
            "dreamina_canvas_id": target_canvas_id,
            "web_url": f"https://dreamina.capcut.com/ai-tool/ai-canvas/{target_canvas_id}",
            "segments": quoted_segments,
        }

    # Resume & anti-double-charge check (G5-S1): skip already-completed matching sigs & recover inflight ops BEFORE spending 1 credit.
    latest_m = load_manifest(slug, projects_root)
    quoted_cache = dict((latest_m.get("project") or {}).get("dreamina_quoted_nodes") or {})
    inflight_map = dict((latest_m.get("project") or {}).get("dreamina_inflight_jobs") or {})
    video_clips_map = dict(latest_m.get("video_clips") or {})

    out_dir = root / "out" / f"E{norm_act}"
    out_dir.mkdir(parents=True, exist_ok=True)
    consumed_quote_keys: list[str] = []
    cleared_inflight_keys: list[str] = []
    pending: dict[str, dict[str, Any]] = {}
    submitted: list[dict[str, Any]] = []
    prepared_items: list[dict[str, Any]] = []
    missing_quotes: list[str] = []
    total_quoted_credits = 0
    for item in plan_items:
        sid = item["seg_id"]
        q_key = f"E{norm_act}:{sid}"
        clip_key = f"E{norm_act}/{sid}"
        final_prompt = _substitute_ref_aliases(item["prompt"], item["upload_specs"], sha_to_res)
        ref_rids = [
            str(sha_to_res.get(sp["sha256"]) or sp["cached_resource_id"])
            for sp in item["upload_specs"]
        ]
        sig = _quote_signature(target_canvas_id, item, final_prompt, ref_rids)

        if not force_resubmit:
            vc_rec = video_clips_map.get(clip_key) or {}
            matched_ver = next(
                (
                    v
                    for v in reversed(vc_rec.get("versions") or [])
                    if v.get("sig") == sig and v.get("file") and (root / str(v["file"])).is_file()
                ),
                None,
            )
            if matched_ver:
                submitted.append({
                    "seg_id": sid,
                    "status": "skipped_already_completed",
                    "version": matched_ver.get("version"),
                    "file": matched_ver.get("file"),
                })
                continue

            inflight = inflight_map.get(q_key)
            if isinstance(inflight, dict) and inflight.get("sig") == sig and inflight.get("op_ref") and inflight.get("node_id"):
                rc_chk, data_chk, _, _ = _run_dc(
                    dc_bin,
                    ["operation", "status", str(inflight["op_ref"]), "--project-id", target_canvas_id],
                    env,
                    timeout=60,
                )
                d_chk = data_chk.get("data") or {}
                st_chk = str(find_key(d_chk, ["status", "state", "runState"]) or "").lower()
                if rc_chk == 0 and st_chk not in {"failed", "error", "canceled", "cancelled"}:
                    pending[sid] = {
                        **item,
                        "q_key": q_key,
                        "sig": sig,
                        "node_id": str(inflight["node_id"]),
                        "op_ref": str(inflight["op_ref"]),
                        "resumed": True,
                    }
                    continue
                cleared_inflight_keys.append(q_key)

        cached = quoted_cache.get(q_key)
        if not isinstance(cached, dict) or cached.get("sig") != sig or not cached.get("node_id"):
            missing_quotes.append(sid)
            continue
        seg_credits = int(cached.get("credits") if cached.get("credits") is not None else _extract_quote_credits(cached.get("quote")))
        total_quoted_credits += max(0, seg_credits)
        prepared_items.append({
            **item,
            "q_key": q_key,
            "sig": sig,
            "node_id": str(cached["node_id"]),
            "seg_credits": max(0, seg_credits),
        })

    if cleared_inflight_keys:
        with MANIFEST_LOCK:
            m_cl = load_manifest(slug, projects_root)
            inf = (m_cl.get("project") or {}).get("dreamina_inflight_jobs")
            if isinstance(inf, dict):
                for k in cleared_inflight_keys:
                    inf.pop(k, None)
                save_manifest(slug, m_cl, projects_root)

    if missing_quotes:
        raise ManifestError(
            f"以下片段未完成实价询价或提示词/素材已改动，严禁直接开机：{', '.join(missing_quotes)}。"
            "请先运行 `studio.py run-dreamina <slug> --file ... --quote-only` 获取最新真实报价。"
        )
    batch_budget = int(confirm_ceiling)
    if total_quoted_credits > batch_budget:
        raise ManifestError(
            f"整批真实报价共需 {total_quoted_credits} 积分，超出授权总上限 {batch_budget} 积分，已拦截全部生成（请调高上限或缩减本批分段）。"
        )

    # Submit quoted video nodes with per-segment decremented budget ceiling & inflight tracking.
    remaining_budget = batch_budget
    for item in prepared_items:
        sid = item["seg_id"]
        q_key = item["q_key"]
        cached_nid = item["node_id"]
        seg_credits = item["seg_credits"]
        if seg_credits > remaining_budget:
            submitted.append({
                "seg_id": sid,
                "status": "budget_exceeded",
                "needed_credits": seg_credits,
                "remaining_budget": remaining_budget,
            })
            continue
        seg_ceiling = max(1, seg_credits) if seg_credits > 0 else max(1, remaining_budget)
        rc_c, data_c, out_c, err_c = _run_dc(
            dc_bin,
            ["node", "confirm", "--project-id", target_canvas_id, "--node-id", cached_nid, "--credit-ceiling", str(seg_ceiling)],
            env,
            timeout=60,
        )
        token = str(find_key(data_c.get("data"), ["creditConfirmationToken", "token"]) or "") if rc_c == 0 and data_c.get("ok") else ""
        if not token:
            submitted.append({"seg_id": sid, "status": "confirm_failed", "error": (out_c or err_c)[:400]})
            continue
        rc_r, data_r, out_r, err_r = _run_dc(
            dc_bin,
            ["node", "run", "--project-id", target_canvas_id, "--node-id", cached_nid, "--credit-token", token],
            env,
            timeout=60,
        )
        if rc_r != 0 or not data_r.get("ok"):
            submitted.append({"seg_id": sid, "status": "submit_failed", "error": (out_r or err_r)[:400]})
            continue
        remaining_budget -= seg_credits
        d_r = data_r.get("data") or {}
        op_ref = str(find_key(d_r, ["operationRef", "submitId"]) or "")
        consumed_quote_keys.append(q_key)
        pending[sid] = {**item, "node_id": cached_nid, "op_ref": op_ref, "resumed": False}
        with MANIFEST_LOCK:
            m_inf = load_manifest(slug, projects_root)
            m_inf.setdefault("project", {}).setdefault("dreamina_inflight_jobs", {})[q_key] = {
                "seg_id": sid,
                "sig": item["sig"],
                "node_id": cached_nid,
                "op_ref": op_ref,
                "status": "running",
                "submitted_at": utcnow(),
            }
            save_manifest(slug, m_inf, projects_root)

    if consumed_quote_keys:
        with MANIFEST_LOCK:
            m_c = load_manifest(slug, projects_root)
            qn = (m_c.get("project") or {}).get("dreamina_quoted_nodes")
            if isinstance(qn, dict):
                for q_key in consumed_quote_keys:
                    qn.pop(q_key, None)
                save_manifest(slug, m_c, projects_root)

    # Aggregate polling: download to versioned filename (v1/v2) & inspect each segment as soon as it finishes.
    while pending:
        done_ids: list[str] = []
        for sid, info in list(pending.items()):
            q_key = info.get("q_key") or f"E{norm_act}:{sid}"
            rc, data, out, err = _run_dc(
                dc_bin,
                ["operation", "status", info["op_ref"], "--project-id", target_canvas_id],
                env,
                timeout=60,
            )
            d = data.get("data") or {}
            state_str = str(find_key(d, ["status", "state", "runState"]) or "").lower()
            if state_str in {"failed", "error", "canceled", "cancelled"}:
                submitted.append({"seg_id": sid, "status": state_str, "error": (out or err)[:400]})
                with MANIFEST_LOCK:
                    m_f = load_manifest(slug, projects_root)
                    ((m_f.get("project") or {}).get("dreamina_inflight_jobs") or {}).pop(q_key, None)
                    save_manifest(slug, m_f, projects_root)
                done_ids.append(sid)
            elif state_str in {"succeeded", "success", "completed", "done"}:
                _, n_data, _, _ = _run_dc(dc_bin, ["node", "show", "--project-id", target_canvas_id, "--node-id", info["node_id"]], env, timeout=60)
                sel_res = str(find_key(n_data.get("data"), ["selectedResourceId"]) or find_key(d, ["selectedResourceId", "resourceId"]) or "")
                out_mp4, ver_tag = _next_clip_output_path(out_dir, sid)
                rc_dl, _, out_dl, err_dl = _run_dc(
                    dc_bin,
                    ["resource", "download", sel_res, "--project-id", target_canvas_id, "--output", str(out_mp4)],
                    env,
                    timeout=180,
                )
                if rc_dl == 0 and out_mp4.is_file():
                    rel_mp4 = f"out/E{norm_act}/{out_mp4.name}"
                    qa_res = inspect_video_clip(out_mp4, expected_dur=float(info["duration"]), expect_dialogue=info["expect_dialogue"])
                    qa_rel = f"out/E{norm_act}/{out_mp4.stem}_qa.jpg"
                    qa_sheet_path = out_dir / f"{out_mp4.stem}_qa.jpg"
                    saved_sheet_rel = None
                    try:
                        build_video_qa_sheet(out_mp4, qa_sheet_path, frames=6, clip_label=f"E{norm_act}/{out_mp4.stem}")
                        if qa_sheet_path.is_file():
                            saved_sheet_rel = qa_rel
                    except RuntimeError:
                        pass
                    meta_dur = float(probe_video_meta(out_mp4).get("duration_sec") or info["duration"])
                    register_video_clip_version(
                        slug,
                        f"E{norm_act}/{sid}",
                        rel_mp4,
                        model=info["model"],
                        resolution=info["resolution"],
                        duration_sec=meta_dur,
                        sig=info.get("sig"),
                        select=True,
                        projects_root=projects_root,
                    )
                    save_video_qa(
                        slug,
                        f"E{norm_act}/{sid}",
                        qa_res,
                        qa_sheet=saved_sheet_rel,
                        projects_root=projects_root,
                    )
                    with MANIFEST_LOCK:
                        m_d = load_manifest(slug, projects_root)
                        ((m_d.get("project") or {}).get("dreamina_inflight_jobs") or {}).pop(q_key, None)
                        save_manifest(slug, m_d, projects_root)
                    submitted.append({
                        "seg_id": sid,
                        "status": "succeeded",
                        "resumed": bool(info.get("resumed")),
                        "version": ver_tag,
                        "file": rel_mp4,
                        "qa": qa_res,
                        "qa_sheet": saved_sheet_rel,
                    })
                else:
                    submitted.append({"seg_id": sid, "status": "download_failed", "error": (out_dl or err_dl)[:400]})
                done_ids.append(sid)
        for sid in done_ids:
            pending.pop(sid, None)
        if pending:
            time.sleep(max(0.1, float(poll_interval)))

    return {
        "slug": slug,
        "act": norm_act,
        "dreamina_canvas_id": target_canvas_id,
        "ratio": platform_ratio,
        "resolution": target_resolution,
        "ratio_warnings": all_ratio_warnings,
        "segments": submitted,
    }
