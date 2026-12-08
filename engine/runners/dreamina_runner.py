"""Built-in Dreamina Canvas runner + zero-cost tail-frame & voice-anchor extractors."""
from __future__ import annotations

import hashlib
import json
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
    save_manifest,
    save_video_qa,
)
from ..qa_visual import build_video_qa_sheet, inspect_video_clip
from ..services import run_and_persist_video_lint
from ..storage import MANIFEST_LOCK, ManifestError, project_dir, sandbox_path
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


def extract_video_tail_frame(
    slug: str,
    clip_rel_path: str,
    target_unit_id: str,
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Zero-cost extract the final frame of an approved MP4 clip and ingest it as next-segment anchor."""
    ffmpeg_info = _find_ffmpeg()
    if not ffmpeg_info.get("found") or not ffmpeg_info.get("path"):
        raise RuntimeError("ffmpeg not found; required for extract-tail")
    ffmpeg_bin = str(ffmpeg_info["path"])
    root = project_dir(slug, projects_root)
    clip_path = sandbox_path(root, clip_rel_path.replace("\\", "/"))
    if not clip_path.is_file():
        raise FileNotFoundError(f"Clip not found: {clip_path}")

    with tempfile.TemporaryDirectory(prefix="tail_") as td:
        out_jpg = Path(td) / f"{target_unit_id}_tail.jpg"
        proc = subprocess.run(
            [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-sseof", "-0.1", "-i", str(clip_path), "-frames:v", "1", "-q:v", "2", str(out_jpg)],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not out_jpg.is_file():
            raise RuntimeError(f"Failed to extract tail frame from {clip_rel_path}: {proc.stderr[:300]}")
        ing = ingest_bytes(
            slug,
            target_unit_id,
            out_jpg.read_bytes(),
            out_jpg.name,
            projects_root=projects_root,
            channel="tail_extract",
            remote={"source_clip": clip_rel_path.replace("\\", "/")},
        )
    return {"status": "ok", "unit_id": target_unit_id, "source_clip": clip_rel_path, **ing}


def extract_actor_voice_anchor(
    slug: str,
    clip_rel_path: str,
    actor_id: str,
    *,
    start_sec: float = 0.0,
    duration_sec: float = 4.0,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Zero-cost extract a 3-5s clean WAV voice sample from an approved clip and bind it to an actor."""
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
    proc = subprocess.run(
        [
            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, float(start_sec)):.3f}",
            "-t", f"{max(1.0, float(duration_sec)):.3f}",
            "-i", str(clip_path),
            "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1",
            str(out_wav),
        ],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0 or not out_wav.is_file():
        raise RuntimeError(f"Failed to extract actor audio: {proc.stderr[:300]}")
    bind_actor_audio(slug, actor_id, rel_audio, projects_root=projects_root)
    return {"status": "ok", "actor_id": actor_id, "ref_audio_path": rel_audio, "size_bytes": out_wav.stat().st_size}


def _map_dreamina_model(manifest: dict[str, Any], override_model: str | None) -> str:
    raw = str(override_model or (manifest.get("project") or {}).get("default_video_model") or "seedance-2.5").strip().lower()
    mapping = {
        "seedance-2.5": "seedance_2.5",
        "seedance-2.0": "seedance_2.0_mini",
        "seedance-2.0-mini": "seedance_2.0_mini",
        "seedance_2.0_mini": "seedance_2.0_mini",
        "seedance-2.0-fast": "seedance_2.0_fast",
        "seedance_2.0_fast": "seedance_2.0_fast",
        "seedance_2.0": "seedance_2.0",
        "seedance_2.5": "seedance_2.5",
        "seedance_2.5_flash": "seedance_2.5_flash",
    }
    return mapping.get(raw, raw.replace("-", "_"))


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
    quote_only: bool = False,
    confirm_ceiling: int | None = None,
    canvas_id: str | None = None,
    live_quote: bool = False,
    max_upload_workers: int = 3,
    poll_interval: float = 5.0,
    dry_run: bool = False,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Run Dreamina video batch with Phase-4, video blind-audit, live quote cache, and batch-total credit ceiling."""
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
    platform_ratio = "9:16" if "9x16" in str((manifest.get("project") or {}).get("platform") or "") else "16:9"
    plan_items: list[dict[str, Any]] = []
    for seg in segments:
        specs = _resolve_upload_specs(seg, root, manifest)
        binding = seg.get("binding") or {}
        mode = "m2v" if binding.get("has_ref") else "first_last_frame"
        dur = int(round(float(seg.get("total_duration") or (seg.get("table") or {}).get("duration_sec") or 5.0)))
        plan_items.append({
            "seg_id": seg["id"],
            "mode": mode,
            "duration": dur,
            "model": dc_model,
            "ratio": platform_ratio,
            "resolution": "720p",
            "prompt": seg["body"],
            "expect_dialogue": bool(seg.get("dialogues")),
            "upload_specs": specs,
        })

    if dry_run:
        return {
            "slug": slug,
            "act": norm_act,
            "status": "dry_run",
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
            "message": "请先运行 --quote-only 获取云端实价报价单并确认总积分后，再传 --confirm-ceiling <整批总积分上限> 启动真实生成（绝不未经确认扣费）。",
            "segments": [
                {k: v for k, v in item.items() if k != "prompt"}
                for item in plan_items
            ],
        }

    if not is_quote_only:
        if int(confirm_ceiling) <= 0:
            raise ManifestError("整批预算上限（--confirm-ceiling）必须为正整数")
        if norm_act != "00":
            audit_status, _ = get_video_blind_audit_status(manifest, target_path, root)
            if audit_status != "PASS":
                raise ManifestError(
                    f"阶段 4 正式扣费前独立视频盲审未通过（当前状态：{audit_status}）；"
                    "请先由独立只读上下文盲审通过后运行 studio.py video-blind-audit 记账。"
                )
        pre_quotes = (manifest.get("project") or {}).get("dreamina_quoted_nodes") or {}
        missing_act_quotes = [
            it["seg_id"]
            for it in plan_items
            if not isinstance(pre_quotes.get(f"E{norm_act}:{it['seg_id']}"), dict)
            or not pre_quotes[f"E{norm_act}:{it['seg_id']}"].get("node_id")
        ]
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

    # Verify cached real quotes for ALL segments & enforce batch-total credit ceiling BEFORE spending 1 credit.
    quoted_cache = dict((load_manifest(slug, projects_root).get("project") or {}).get("dreamina_quoted_nodes") or {})
    prepared_items: list[dict[str, Any]] = []
    missing_quotes: list[str] = []
    total_quoted_credits = 0
    for item in plan_items:
        sid = item["seg_id"]
        q_key = f"E{norm_act}:{sid}"
        final_prompt = _substitute_ref_aliases(item["prompt"], item["upload_specs"], sha_to_res)
        ref_rids = [
            str(sha_to_res.get(sp["sha256"]) or sp["cached_resource_id"])
            for sp in item["upload_specs"]
        ]
        sig = _quote_signature(target_canvas_id, item, final_prompt, ref_rids)
        cached = quoted_cache.get(q_key)
        if not isinstance(cached, dict) or cached.get("sig") != sig or not cached.get("node_id"):
            missing_quotes.append(sid)
            continue
        seg_credits = int(cached.get("credits") if cached.get("credits") is not None else _extract_quote_credits(cached.get("quote")))
        total_quoted_credits += max(0, seg_credits)
        prepared_items.append({
            **item,
            "q_key": q_key,
            "node_id": str(cached["node_id"]),
            "seg_credits": max(0, seg_credits),
        })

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

    # Submit quoted video nodes with per-segment decremented budget ceiling.
    out_dir = root / "out" / f"E{norm_act}"
    out_dir.mkdir(parents=True, exist_ok=True)
    consumed_quote_keys: list[str] = []
    pending: dict[str, dict[str, Any]] = {}
    submitted: list[dict[str, Any]] = []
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
        pending[sid] = {**item, "node_id": cached_nid, "op_ref": op_ref}

    if consumed_quote_keys:
        with MANIFEST_LOCK:
            m_c = load_manifest(slug, projects_root)
            qn = (m_c.get("project") or {}).get("dreamina_quoted_nodes")
            if isinstance(qn, dict):
                for q_key in consumed_quote_keys:
                    qn.pop(q_key, None)
                save_manifest(slug, m_c, projects_root)

    # Aggregate polling: download & inspect each segment as soon as it finishes.
    while pending:
        done_ids: list[str] = []
        for sid, info in list(pending.items()):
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
                done_ids.append(sid)
            elif state_str in {"succeeded", "success", "completed", "done"}:
                _, n_data, _, _ = _run_dc(dc_bin, ["node", "show", "--project-id", target_canvas_id, "--node-id", info["node_id"]], env, timeout=60)
                sel_res = str(find_key(n_data.get("data"), ["selectedResourceId"]) or find_key(d, ["selectedResourceId", "resourceId"]) or "")
                out_mp4 = out_dir / f"{sid}.mp4"
                rc_dl, _, out_dl, err_dl = _run_dc(
                    dc_bin,
                    ["resource", "download", sel_res, "--project-id", target_canvas_id, "--output", str(out_mp4)],
                    env,
                    timeout=180,
                )
                if rc_dl == 0 and out_mp4.is_file():
                    qa_res = inspect_video_clip(out_mp4, expected_dur=float(info["duration"]), expect_dialogue=info["expect_dialogue"])
                    qa_rel = f"out/E{norm_act}/{sid}_qa.jpg"
                    qa_sheet_path = out_dir / f"{sid}_qa.jpg"
                    saved_sheet_rel = None
                    try:
                        build_video_qa_sheet(out_mp4, qa_sheet_path, frames=6, clip_label=f"E{norm_act}/{sid}")
                        if qa_sheet_path.is_file():
                            saved_sheet_rel = qa_rel
                    except RuntimeError:
                        pass
                    save_video_qa(
                        slug,
                        f"E{norm_act}/{sid}",
                        qa_res,
                        qa_sheet=saved_sheet_rel,
                        projects_root=projects_root,
                    )
                    submitted.append({"seg_id": sid, "status": "succeeded", "file": f"out/E{norm_act}/{sid}.mp4", "qa": qa_res, "qa_sheet": saved_sheet_rel})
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
        "segments": submitted,
    }
