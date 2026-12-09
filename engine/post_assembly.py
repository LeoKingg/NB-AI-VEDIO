"""Zero-paid-music dual-delivery assembly: playable master MP4 + SRT + Jianying VIP spotting sheet + draft."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .doctor import _find_ffmpeg
from .project_state import load_manifest, save_manifest, normalize_act_id, record_episode_delivery
from .qa_visual import probe_video_meta
from .registry import REGISTRY_ROOT
from .storage import MANIFEST_LOCK, ManifestError, REPO_ROOT, atomic_write_text, project_dir, sandbox_path, utcnow
from .video_linter import (
    CJK_CHAR_RE,
    QUOTED_DIALOGUE_RE,
    _extract_dialogues_and_strip,
    parse_video_document,
)

CLIP_NUM_RE = re.compile(r"(\d+)")
VERSION_SUFFIX_RE = re.compile(r"_v(\d+)$", re.IGNORECASE)
EXPLICIT_ORTHO_BLOCK_RE = re.compile(
    r"(?:<!--\s*(?:字幕正字|正字替换|正字映射)\s*[:：]\s*(.*?)\s*-->|^(?:字幕正字|正字替换)\s*[:：]\s*(.+)$)",
    re.MULTILINE | re.DOTALL,
)
EXPLICIT_SUB_OVERRIDE_RE = re.compile(
    r"<!--\s*(?:正式字幕|正字字幕|字幕覆盖)\s*[:：]\s*(.*?)\s*-->",
    re.DOTALL,
)
TS_CLAUSE_RE = re.compile(
    r"(?:^|\n)\s*(?:\[)?(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*[-–—~到至]\s*(\d+(?:\.\d+)?)\s*(?:s|秒)(?:\])?\s*[:：|｜]?",
    re.IGNORECASE,
)
SHOT_CLAUSE_RE = re.compile(
    r"(?:^|\n)\s*(?:分镜|镜头|Shot)\s*(\d+)\s*(?:[:：|｜]\s*(?:(\d+(?:\.\d+)?)\s*(?:s|秒))?)?",
    re.IGNORECASE,
)
SCRIPT_SPEAKER_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:\*\*)?([\u4e00-\u9fffA-Za-z0-9_·]{1,12})(?:\*\*)?\s*(?:（[^）]{1,20}）|\([^)]{1,20}\))?\s*[:：]\s*(.+?)\s*$"
)
CLIMAX_KEYWORDS_RE = re.compile(r"高潮|爆发|反转|冲突|崩溃|对峙|收束|升华|核心|转折|定格|点题|揭晓")


def _base_segment_id(stem: str) -> str:
    return VERSION_SUFFIX_RE.sub("", str(stem or "").strip())


def _clip_version_num(stem: str) -> int:
    m = VERSION_SUFFIX_RE.search(str(stem or "").strip())
    return int(m.group(1)) if m else 0


def _clip_sort_key(path_or_id: Path | str) -> tuple[int, str]:
    raw = path_or_id.stem if isinstance(path_or_id, Path) else str(path_or_id)
    base = _base_segment_id(raw)
    m = CLIP_NUM_RE.search(base)
    return (int(m.group(1)) if m else 999999, base)


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def _default_jianying_draft_root() -> Path:
    if sys.platform == "darwin":
        candidates = [
            Path.home() / "Movies" / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft",
            Path.home()
            / "Library"
            / "Containers"
            / "com.lemon.lvpro"
            / "Data"
            / "Movies"
            / "JianyingPro"
            / "User Data"
            / "Projects"
            / "com.lveditor.draft",
        ]
        for cand in candidates:
            if cand.is_dir():
                return cand
        return candidates[0]
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft"


def _resolve_platform_canvas(manifest: dict[str, Any]) -> dict[str, Any]:
    proj = manifest.get("project") or {}
    platform = str(proj.get("platform") or "cinema-16x9").strip()
    low = platform.lower()
    width, height = 1920, 1080
    aspect_mode = "16:9"
    safe_zone = {"top": 5, "right": 5, "bottom": 14, "left": 5}

    plat_file = REGISTRY_ROOT / "platforms" / f"{platform}.json"
    if plat_file.is_file():
        try:
            pdata = json.loads(plat_file.read_text(encoding="utf-8"))
            rec_res = str(pdata.get("recommended_resolution") or "")
            m = re.fullmatch(r"(\d+)x(\d+)", rec_res.strip(), re.IGNORECASE)
            if m:
                width, height = int(m.group(1)), int(m.group(2))
            if isinstance(pdata.get("safe_zone_margins_pct"), dict):
                safe_zone = {k: int(v) for k, v in pdata["safe_zone_margins_pct"].items()}
            if pdata.get("target_cinema_ratio"):
                aspect_mode = str(pdata["target_cinema_ratio"])
            elif pdata.get("aspect_ratio"):
                aspect_mode = str(pdata["aspect_ratio"])
        except (OSError, ValueError, TypeError):
            pass

    if "9x16" in low or "9:16" in low or height > width:
        width, height = (width, height) if height > width else (1080, 1920)
        aspect_mode = "9:16"
        safe_zone.setdefault("top", 13)
        safe_zone.setdefault("right", 16)
        safe_zone.setdefault("bottom", 28)
        safe_zone.setdefault("left", 5)
    elif "239" in low or "2.39" in low or "21x9" in low or "21:9" in low or (width / max(1, height)) > 2.1:
        width, height = (width, height) if (width / max(1, height)) > 2.1 else (2560, 1080)
        aspect_mode = "2.39:1"
    else:
        aspect_mode = "16:9"

    return {
        "platform": platform,
        "aspect_mode": aspect_mode,
        "width": width,
        "height": height,
        "safe_zone": safe_zone,
    }


def _lookup_video_review(
    seg_id: str,
    clip_stem: str,
    act_label: str,
    reviews: dict[str, Any],
) -> dict[str, Any]:
    for key in (f"{act_label}/{clip_stem}", f"{act_label}/{seg_id}", clip_stem, seg_id):
        entry = reviews.get(key)
        if isinstance(entry, dict):
            return entry
    return {}


def _clip_review_status(seg_id: str, clip_stem: str, act_label: str, reviews: dict[str, Any]) -> str:
    entry = _lookup_video_review(seg_id, clip_stem, act_label, reviews)
    return str(entry.get("status") or "pending")


def _is_skipped_by_review(seg_id: str, clip_stem: str, act_label: str, reviews: dict[str, Any]) -> bool:
    return _clip_review_status(seg_id, clip_stem, act_label, reviews) == "reshoot"


def _resolve_selected_clip_for_segment(
    root: Path,
    act_label: str,
    seg_id: str,
    disk_candidates: list[Path],
    video_clips: dict[str, Any],
) -> tuple[Path | None, str | None]:
    """Return the single authoritative clip path & version tag for seg_id, isolating unselected takes (G6-02)."""
    rec = video_clips.get(f"{act_label}/{seg_id}") or video_clips.get(seg_id)
    if isinstance(rec, dict):
        sel_ver = str(rec.get("selected_version") or "").strip()
        versions = rec.get("versions") or []
        chosen_rec = next((v for v in versions if str(v.get("version") or "") == sel_ver), None) if sel_ver else None
        if chosen_rec and chosen_rec.get("file"):
            cand = sandbox_path(root, str(chosen_rec["file"]).replace("\\", "/"))
            if cand.is_file():
                return cand.resolve(), sel_ver
        # Fallback to latest existing version registered in manifest
        for v in reversed(versions):
            if v.get("file"):
                cand = sandbox_path(root, str(v["file"]).replace("\\", "/"))
                if cand.is_file():
                    return cand.resolve(), str(v.get("version") or "") or None

    if not disk_candidates:
        return None, None
    ranked = sorted(disk_candidates, key=lambda p: (_clip_version_num(p.stem), p.stem))
    best = ranked[-1].resolve()
    vnum = _clip_version_num(best.stem)
    return best, (f"v{vnum}" if vnum > 0 else None)


def _collect_episode_clips(
    root: Path,
    manifest: dict[str, Any],
    act_label: str,
    explicit_clips: list[str] | None = None,
) -> list[dict[str, Any]]:
    reviews = manifest.get("video_reviews") or {}
    video_clips = manifest.get("video_clips") or {}
    out_act_dir = root / "out" / act_label
    resolved_items: list[tuple[str, Path, str | None]] = []

    if explicit_clips:
        for item in explicit_clips:
            raw = str(item).replace("\\", "/").strip()
            if "/" in raw:
                cand = sandbox_path(root, raw)
                if not cand.is_file():
                    raise FileNotFoundError(f"Requested clip not found: {cand}")
                seg_id = _base_segment_id(cand.stem)
                vnum = _clip_version_num(cand.stem)
                resolved_items.append((seg_id, cand.resolve(), f"v{vnum}" if vnum > 0 else None))
            else:
                direct = out_act_dir / (raw if raw.endswith(".mp4") else f"{raw}.mp4")
                seg_id = _base_segment_id(Path(raw).stem)
                if direct.is_file():
                    vnum = _clip_version_num(direct.stem)
                    resolved_items.append((seg_id, direct.resolve(), f"v{vnum}" if vnum > 0 else None))
                else:
                    disk_cands = [
                        p
                        for p in (out_act_dir.iterdir() if out_act_dir.is_dir() else [])
                        if p.is_file() and p.suffix.lower() == ".mp4" and _base_segment_id(p.stem) == seg_id
                    ]
                    chosen, sel_ver = _resolve_selected_clip_for_segment(root, act_label, seg_id, disk_cands, video_clips)
                    if chosen is None:
                        raise FileNotFoundError(f"Requested clip not found: {direct}")
                    resolved_items.append((seg_id, chosen, sel_ver))
    else:
        if not out_act_dir.is_dir():
            raise FileNotFoundError(f"Episode output directory not found: {out_act_dir}")
        by_seg: dict[str, list[Path]] = {}
        for p in out_act_dir.iterdir():
            if not (p.is_file() and p.suffix.lower() == ".mp4"):
                continue
            if p.name.startswith(("_", ".")):
                continue
            seg_id = _base_segment_id(p.stem)
            by_seg.setdefault(seg_id, []).append(p)
        # Also include segments registered in video_clips for this act (even if stored in a subfolder)
        prefix = f"{act_label}/"
        for clip_key in video_clips:
            if clip_key.startswith(prefix):
                seg_id = _base_segment_id(clip_key[len(prefix) :])
                by_seg.setdefault(seg_id, [])

        for seg_id in sorted(by_seg.keys(), key=_clip_sort_key):
            chosen, sel_ver = _resolve_selected_clip_for_segment(root, act_label, seg_id, by_seg[seg_id], video_clips)
            if chosen is None:
                continue
            if _is_skipped_by_review(seg_id, chosen.stem, act_label, reviews):
                continue
            resolved_items.append((seg_id, chosen, sel_ver))

    if not resolved_items:
        raise ManifestError(f"未在 out/{act_label} 找到可合成的成片片段")

    entries: list[dict[str, Any]] = []
    for seg_id, p, sel_ver in resolved_items:
        meta = probe_video_meta(p)
        raw_dur = float(meta.get("duration_sec") or 0.0)
        rev_entry = _lookup_video_review(seg_id, p.stem, act_label, reviews)
        raw_ts = rev_entry.get("trim_start")
        raw_te = rev_entry.get("trim_end")
        trim_start = max(0.0, float(raw_ts)) if raw_ts is not None else 0.0
        trim_end = min(raw_dur, float(raw_te)) if (raw_te is not None and raw_dur > 0) else (float(raw_te) if raw_te is not None else raw_dur)
        if raw_dur > 0 and trim_start >= raw_dur - 0.05:
            raise ManifestError(f"片段 {seg_id} 裁剪起点（{trim_start:.2f}s）超出原片时长（{raw_dur:.2f}s）")
        if raw_dur > 0 and trim_end <= trim_start + 0.05:
            raise ManifestError(f"片段 {seg_id} 裁剪区间无效（{trim_start:.2f}s - {trim_end:.2f}s）")
        eff_dur = round(max(0.0, trim_end - trim_start), 3) if raw_dur > 0 else 0.0
        is_trimmed = (raw_ts is not None and trim_start > 0.001) or (raw_te is not None and raw_dur > 0 and trim_end < raw_dur - 0.001)
        entries.append({
            "seg_id": seg_id,
            "stem": p.stem,
            "selected_version": sel_ver,
            "path": p,
            "rel": p.relative_to(root.resolve()).as_posix(),
            "raw_duration_sec": round(raw_dur, 3),
            "trim_start": round(trim_start, 3),
            "trim_end": round(trim_end, 3),
            "trimmed": is_trimmed,
            "duration_sec": eff_dur,
            "width": int(meta.get("width") or 1280),
            "height": int(meta.get("height") or 720),
            "fps": float(meta.get("fps") or 24.0),
            "has_audio": bool(meta.get("has_audio")),
            "review_status": str(rev_entry.get("status") or "pending"),
            "review_note": str(rev_entry.get("note") or ""),
        })
    return entries


def _norm_cjk(text: str) -> str:
    return "".join(CJK_CHAR_RE.findall(str(text or "")))


def _strip_speaker_prefix(line: str) -> str:
    cleaned = str(line or "").strip().strip("“”\"'")
    m = re.match(r"^[\u4e00-\u9fffA-Za-z0-9_·]{1,10}\s*(?:（[^）]{1,16}）|\([^)]{1,16}\))?\s*[:：]\s*(.+)$", cleaned)
    return m.group(1).strip().strip("“”\"'") if m else cleaned


def _parse_orthography_map(shots_text: str, manifest: dict[str, Any]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    proj_map = (manifest.get("project") or {}).get("subtitle_orthography_map") or {}
    if isinstance(proj_map, dict):
        for k, v in proj_map.items():
            ks, vs = str(k).strip(), str(v).strip()
            if ks and vs and ks != vs:
                mapping[ks] = vs

    for m in EXPLICIT_ORTHO_BLOCK_RE.finditer(shots_text or ""):
        raw = (m.group(1) or m.group(2) or "").strip()
        for part in re.split(r"[;；\n,，]+", raw):
            part = part.strip()
            if not part:
                continue
            sep_m = re.split(r"\s*(?:->|=>|→|=)\s*", part, maxsplit=1)
            if len(sep_m) == 2 and sep_m[0].strip() and sep_m[1].strip():
                mapping[sep_m[0].strip()] = sep_m[1].strip()
    return mapping


def _extract_script_canonical_dialogues(script_path: Path) -> list[str]:
    if not script_path.is_file():
        return []
    text = script_path.read_text(encoding="utf-8", errors="replace")
    pool: list[str] = []
    seen: set[str] = set()

    def _add(cand: str) -> None:
        cleaned = _strip_speaker_prefix(cand)
        if len(_norm_cjk(cleaned)) < 2:
            return
        if cleaned not in seen:
            seen.add(cleaned)
            pool.append(cleaned)

    for m in QUOTED_DIALOGUE_RE.finditer(text):
        _add(m.group(1))
    for raw_line in text.splitlines():
        sm = SCRIPT_SPEAKER_LINE_RE.match(raw_line)
        if sm:
            speaker = sm.group(1).strip()
            if speaker in {"全片固定风格句", "全片底层成像锁", "场次光色氛围词", "视觉风格", "地点", "时间", "人物", "场景", "情绪", "字幕正字"}:
                continue
            val = sm.group(2).strip()
            for qm in QUOTED_DIALOGUE_RE.finditer(val):
                _add(qm.group(1))
            if "“" not in val and '"' not in val and len(_norm_cjk(val)) <= 60:
                _add(val)
    return pool


def _extract_table_dialogues(table_entry: dict[str, Any] | None) -> list[str]:
    if not isinstance(table_entry, dict):
        return []
    raw = str(table_entry.get("dialogue") or "").strip()
    if not raw or raw in {"-", "—", "无", "无台词", "静默"}:
        return []
    parts = [p.strip() for p in re.split(r"\s*[/／|｜;；]\s*", raw) if p.strip()]
    out: list[str] = []
    for p in parts:
        cleaned = _strip_speaker_prefix(p)
        if cleaned and cleaned not in {"无", "无台词", "静默", "-"}:
            out.append(cleaned)
    return out


def _extract_explicit_segment_subtitles(body: str) -> list[str]:
    m = EXPLICIT_SUB_OVERRIDE_RE.search(body or "")
    if not m:
        return []
    raw = m.group(1).strip()
    return [_strip_speaker_prefix(p) for p in re.split(r"\s*[|｜\n]\s*", raw) if p.strip()]


def _extract_subshot_windows(body_no_tail: str, raw_dur: float) -> list[dict[str, Any]]:
    """Split multi-shot segment body into ordered time windows with their own spoken dialogues (G6-02)."""
    ts_matches = list(TS_CLAUSE_RE.finditer(body_no_tail))
    windows: list[dict[str, Any]] = []
    if ts_matches:
        declared_end = 0.0
        for idx, m in enumerate(ts_matches):
            t0, t1 = float(m.group(1)), float(m.group(2))
            seg_end = ts_matches[idx + 1].start() if idx + 1 < len(ts_matches) else len(body_no_tail)
            clause = body_no_tail[m.end() : seg_end].strip()
            dlgs, _ = _extract_dialogues_and_strip(clause)
            declared_end = max(declared_end, t1)
            windows.append({"start": t0, "end": max(t0 + 0.2, t1), "dialogues": dlgs, "clause": clause})
        scale = (raw_dur / declared_end) if (declared_end > 0 and raw_dur > 0) else 1.0
        for w in windows:
            w["start"] = w["start"] * scale
            w["end"] = w["end"] * scale
        return windows

    shot_matches = list(SHOT_CLAUSE_RE.finditer(body_no_tail))
    if shot_matches:
        raw_durs: list[float] = []
        clauses: list[str] = []
        for idx, m in enumerate(shot_matches):
            seg_end = shot_matches[idx + 1].start() if idx + 1 < len(shot_matches) else len(body_no_tail)
            clause = body_no_tail[m.end() : seg_end].strip()
            dur_str = m.group(2)
            raw_durs.append(float(dur_str) if dur_str else 0.0)
            clauses.append(clause)
        known_sum = sum(d for d in raw_durs if d > 0)
        missing_cnt = sum(1 for d in raw_durs if d <= 0)
        fallback_each = max(1.0, (max(raw_dur, known_sum + missing_cnt * 2.0) - known_sum) / max(1, missing_cnt)) if missing_cnt else 0.0
        resolved_durs = [d if d > 0 else fallback_each for d in raw_durs]
        declared_total = sum(resolved_durs)
        scale = (raw_dur / declared_total) if (declared_total > 0 and raw_dur > 0) else 1.0
        cur = 0.0
        for d, clause in zip(resolved_durs, clauses):
            span = d * scale
            dlgs, _ = _extract_dialogues_and_strip(clause)
            windows.append({"start": cur, "end": cur + span, "dialogues": dlgs, "clause": clause})
            cur += span
        return windows

    dlgs, _ = _extract_dialogues_and_strip(body_no_tail)
    return [{"start": 0.0, "end": max(0.5, raw_dur), "dialogues": dlgs, "clause": body_no_tail}]


def _resolve_canonical_subtitle_line(
    prompt_line: str,
    line_idx: int,
    total_lines: int,
    *,
    ortho_map: dict[str, str],
    explicit_subs: list[str],
    table_lines: list[str],
    script_pool: list[str],
) -> tuple[str, str | None]:
    """Prefer canonical screenplay text over video-prompt homophone workarounds (G6-02)."""
    if explicit_subs and len(explicit_subs) == total_lines:
        cand = explicit_subs[line_idx]
        if cand != prompt_line:
            return cand, "explicit_segment_subtitle"
        return cand, None

    working = prompt_line
    applied_map = False
    for wrong, right in sorted(ortho_map.items(), key=lambda kv: -len(kv[0])):
        if wrong in working:
            working = working.replace(wrong, right)
            applied_map = True
    if applied_map and working != prompt_line:
        return working, "orthography_map"

    p_norm = _norm_cjk(working)
    if not p_norm:
        return working, None

    # 1. Check same-segment table dialogues first (highest precision).
    if table_lines:
        if len(table_lines) == total_lines:
            cand = table_lines[line_idx]
            c_norm = _norm_cjk(cand)
            if c_norm and c_norm != p_norm:
                sim = SequenceMatcher(None, p_norm, c_norm).ratio()
                if (abs(len(c_norm) - len(p_norm)) <= 1 and sim >= 0.45) or sim >= 0.60:
                    return cand, "shots_table"
            elif c_norm == p_norm:
                return cand, None
        best_t: tuple[float, str] | None = None
        for cand in table_lines:
            c_norm = _norm_cjk(cand)
            if not c_norm:
                continue
            if c_norm == p_norm:
                return cand, None
            sim = SequenceMatcher(None, p_norm, c_norm).ratio()
            if abs(len(c_norm) - len(p_norm)) <= 1 and sim >= 0.60:
                if best_t is None or sim > best_t[0]:
                    best_t = (sim, cand)
        if best_t is not None:
            return best_t[1], "shots_table"

    # 2. Match against canonical 01_script_pack.md screenplay dialogues.
    if len(p_norm) >= 3 and script_pool:
        scored: list[tuple[float, str]] = []
        for cand in script_pool:
            c_norm = _norm_cjk(cand)
            if not c_norm:
                continue
            if c_norm == p_norm:
                return cand, None
            if abs(len(c_norm) - len(p_norm)) > 1:
                continue
            sim = SequenceMatcher(None, p_norm, c_norm).ratio()
            if sim >= 0.65:
                scored.append((sim, cand))
        if scored:
            scored.sort(key=lambda item: -item[0])
            if len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.05:
                return scored[0][1], "script_pack"

    return working, None


def _build_subtitle_cues(
    root: Path,
    act_label: str,
    clip_entries: list[dict[str, Any]],
    manifest: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    script_path = root / "shots" / f"{act_label}.md"
    shots_text = script_path.read_text(encoding="utf-8", errors="replace") if script_path.is_file() else ""
    parsed = parse_video_document(shots_text) if shots_text else {"segments": [], "table": {}}
    seg_by_id = {seg["id"]: seg for seg in (parsed.get("segments") or [])}
    ortho_map = _parse_orthography_map(shots_text, manifest)
    script_pool = _extract_script_canonical_dialogues(root / "01_script_pack.md")

    cues: list[dict[str, Any]] = []
    corrections: list[dict[str, Any]] = []
    seg_analysis: dict[str, dict[str, Any]] = {}
    cursor = 0.0

    for entry in clip_entries:
        seg_id = entry.get("seg_id") or _base_segment_id(entry["stem"])
        raw_dur = max(0.2, float(entry.get("raw_duration_sec") or entry.get("duration_sec") or 4.0))
        eff_dur = max(0.2, float(entry.get("duration_sec") or raw_dur))
        trim_start = float(entry.get("trim_start") or 0.0)
        trim_end = float(entry.get("trim_end") or raw_dur)

        seg_data = seg_by_id.get(seg_id) or seg_by_id.get(entry["stem"])
        windows = _extract_subshot_windows(seg_data["body_no_tail"], raw_dur) if seg_data else [{"start": 0.0, "end": raw_dur, "dialogues": [], "clause": ""}]
        explicit_subs = _extract_explicit_segment_subtitles(seg_data["body"]) if seg_data else []
        table_lines = _extract_table_dialogues((seg_data or {}).get("table"))

        flat_dialogues = [line for w in windows for line in w["dialogues"]]
        total_lines = len(flat_dialogues)
        running_line_idx = 0
        seg_cues: list[dict[str, Any]] = []
        silent_gaps: list[tuple[float, float]] = []

        for w in windows:
            w_start = max(0.0, float(w["start"]))
            w_end = max(w_start + 0.1, float(w["end"]))
            w_dlgs = w["dialogues"]
            if not w_dlgs:
                # Track trimmed silent breathing window in master timeline
                ov_s = max(trim_start, w_start)
                ov_e = min(trim_end, w_end)
                if ov_e - ov_s >= 1.0:
                    silent_gaps.append((round(cursor + (ov_s - trim_start), 2), round(cursor + (ov_e - trim_start), 2)))
                continue

            span = max(0.3, w_end - w_start)
            margin = min(0.20, span * 0.08)
            usable_start = w_start + margin
            usable_span = max(0.3, span - 2 * margin)
            per_line = usable_span / len(w_dlgs)

            for l_i, raw_line in enumerate(w_dlgs):
                canon_line, src = _resolve_canonical_subtitle_line(
                    raw_line,
                    running_line_idx,
                    total_lines,
                    ortho_map=ortho_map,
                    explicit_subs=explicit_subs,
                    table_lines=table_lines,
                    script_pool=script_pool,
                )
                if src:
                    corrections.append({
                        "seg_id": seg_id,
                        "prompt_text": raw_line,
                        "canonical_text": canon_line,
                        "source": src,
                    })
                running_line_idx += 1

                local_t0 = usable_start + l_i * per_line
                local_t1 = min(w_end - 0.06, local_t0 + per_line - 0.06)
                if local_t1 <= local_t0:
                    local_t1 = local_t0 + 0.35

                # Apply lossless trim window: drop lines outside trim bounds and shift by -trim_start
                if local_t1 <= trim_start + 0.05 or local_t0 >= trim_end - 0.05:
                    continue
                clipped_t0 = max(0.0, local_t0 - trim_start)
                clipped_t1 = min(eff_dur, local_t1 - trim_start)
                if clipped_t1 <= clipped_t0 + 0.08:
                    clipped_t1 = min(eff_dur, clipped_t0 + 0.35)
                cue = {
                    "seg_id": seg_id,
                    "start": round(cursor + clipped_t0, 3),
                    "end": round(cursor + clipped_t1, 3),
                    "text": canon_line,
                }
                cues.append(cue)
                seg_cues.append(cue)

        dialogue_chars = sum(len(_norm_cjk(c["text"])) for c in seg_cues)
        seg_analysis[seg_id] = {
            "seg_id": seg_id,
            "stem": entry["stem"],
            "start": round(cursor, 3),
            "end": round(cursor + eff_dur, 3),
            "duration_sec": round(eff_dur, 3),
            "trimmed": bool(entry.get("trimmed")),
            "trim_start": trim_start,
            "trim_end": trim_end,
            "dialogue_count": len(seg_cues),
            "dialogue_chars": dialogue_chars,
            "speech_density": round(dialogue_chars / max(0.5, eff_dur), 2),
            "silent_gaps": silent_gaps,
            "table": (seg_data or {}).get("table") or {},
            "cues": seg_cues,
        }
        cursor += eff_dur

    return cues, corrections, seg_analysis


def generate_srt_from_episode(
    slug: str,
    act: str,
    clip_entries: list[dict[str, Any]],
    *,
    projects_root: Path | None = None,
    manifest: dict[str, Any] | None = None,
    return_details: bool = False,
) -> Path | tuple[Path, list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Build a canonical Chinese SRT aligned to sub-shot timings and trim intervals (G6-02/G6-05)."""
    root = project_dir(slug, projects_root)
    norm_act = normalize_act_id(act) or "01"
    act_label = f"E{norm_act}"
    m = manifest if manifest is not None else load_manifest(slug, projects_root)
    cues, corrections, seg_analysis = _build_subtitle_cues(root, act_label, clip_entries, m)

    srt_blocks: list[str] = []
    for idx, cue in enumerate(cues, start=1):
        srt_blocks.append(f"{idx}\n{_fmt_srt_time(cue['start'])} --> {_fmt_srt_time(cue['end'])}\n{cue['text']}\n")

    out_srt = root / "out" / act_label / f"{slug}_{act_label}.srt"
    atomic_write_text(out_srt, "\n".join(srt_blocks))
    if return_details:
        return out_srt, cues, corrections, seg_analysis
    return out_srt


def _is_climax_segment(seg_id: str, analysis: dict[str, Any], manifest: dict[str, Any]) -> bool:
    tbl = analysis.get("table") or {}
    fn_text = f"{tbl.get('function', '')} {tbl.get('camera_move', '')}"
    if CLIMAX_KEYWORDS_RE.search(fn_text):
        return True
    for uid, u in (manifest.get("units") or {}).items():
        if str(u.get("shot_tier") or "").strip().lower() == "hero":
            if seg_id in uid or str(u.get("video_group") or "") == seg_id:
                return True
    return False


def generate_music_spotting_sheet(
    slug: str,
    act: str,
    clip_entries: list[dict[str, Any]],
    manifest: dict[str, Any],
    *,
    seg_analysis: dict[str, dict[str, Any]] | None = None,
    projects_root: Path | None = None,
) -> Path:
    """Generate a dynamic Jianying VIP free-music spotting card driven by real speech density & climax beats (G6-06)."""
    root = project_dir(slug, projects_root)
    norm_act = normalize_act_id(act) or "01"
    act_label = f"E{norm_act}"
    if seg_analysis is None:
        _, _, seg_analysis = _build_subtitle_cues(root, act_label, clip_entries, manifest)

    proj = manifest.get("project") or {}
    canvas = _resolve_platform_canvas(manifest)
    music = proj.get("jianying_music") or {}
    keywords = music.get("search_keywords_cn") or ["克制电影感 配乐", "情感钢琴 铺底"]
    mood = music.get("mood_cn") or "贴合故事情绪起伏，不抢人声对白"
    instruments = music.get("instruments_cn") or "钢琴 / 大提琴 / 原声吉他"
    spotting = music.get("spotting_rule_cn") or "开场先留实景声定调，密集对白压低至 -20dB，留白与高潮抬至 -12dB。"

    total_dur = sum(float(e["duration_sec"] or 0.0) for e in clip_entries)
    total_chars = sum(int((seg_analysis.get(e.get("seg_id") or e["stem"]) or {}).get("dialogue_chars") or 0) for e in clip_entries)
    silent_segs = [
        e.get("seg_id") or e["stem"]
        for e in clip_entries
        if int((seg_analysis.get(e.get("seg_id") or e["stem"]) or {}).get("dialogue_chars") or 0) == 0
    ]
    climax_segs = [
        e.get("seg_id") or e["stem"]
        for e in clip_entries
        if _is_climax_segment(e.get("seg_id") or e["stem"], seg_analysis.get(e.get("seg_id") or e["stem"]) or {}, manifest)
    ]
    all_breathing_windows: list[tuple[str, float, float]] = []

    lines = [
        f"# 剪映会员免费配乐卡｜《{proj.get('title', slug)}》（{act_label} · {canvas['aspect_mode']}）",
        "",
        "> **零付费音乐约定**：本片成片保留纯净人声与实景音效；打开自动生成的剪映草稿后，直接在剪映音乐库搜索下方会员免费关键词拖入预留的 `bgm` 轨即可。",
        "",
        "## 一、剪映曲库搜索指引（会员免费曲库）",
        f"- **精准搜索词**：`{'` / `'.join(keywords)}`",
        f"- **情绪气质**：{mood}",
        f"- **推荐乐器**：{instruments}",
        f"- **进出轨原则**：{spotting}",
        "",
        "## 二、本集节奏画像与配乐总策略",
        f"- **成片规格与总长**：`{canvas['width']}x{canvas['height']}`（{canvas['aspect_mode']}），共 `{len(clip_entries)}` 段，总长 `{_fmt_mmss(total_dur)}`（`{total_dur:.2f}s`）",
        f"- **全集对白密度**：共 `{total_chars}` 字（均速 `{total_chars / max(1.0, total_dur):.2f}` 字/秒）；纯无对白留白段：`{', '.join(silent_segs) if silent_segs else '无（依赖段内气口呼吸）'}`",
        f"- **识别到的高潮/重点段**：`{', '.join(climax_segs) if climax_segs else (clip_entries[-1].get('seg_id') or clip_entries[-1]['stem'])}`",
        "",
        f"## 三、本集动态时间轴铺乐点位表（总长 {_fmt_mmss(total_dur)}）",
        "| 起止时间 | 片段 | 时长 | 对白密度 | 动态配乐与响度建议 |",
        "| :---: | :---: | :---: | :---: | :--- |",
    ]

    cursor = 0.0
    n_clips = len(clip_entries)
    for idx, entry in enumerate(clip_entries):
        seg_id = entry.get("seg_id") or _base_segment_id(entry["stem"])
        dur = float(entry["duration_sec"] or 0.0)
        info = seg_analysis.get(seg_id) or {}
        chars = int(info.get("dialogue_chars") or 0)
        density = float(info.get("speech_density") or 0.0)
        is_climax = seg_id in climax_segs
        tbl_fn = str((info.get("table") or {}).get("function") or "").strip()
        trim_note = f"（已裁剪 {entry['trim_start']:.2f}s–{entry['trim_end']:.2f}s）" if entry.get("trimmed") else ""

        for gs, ge in info.get("silent_gaps") or []:
            all_breathing_windows.append((seg_id, gs, ge))

        if idx == 0 and chars == 0:
            cue = f"纯实景声开场定调（建议暂不进乐，留足环境呼吸）{trim_note}"
        elif idx == 0:
            cue = f"开场带台词入戏（极轻铺底 -22dB 淡入，避让首句人声）{trim_note}"
        elif idx == n_clips - 1 and is_climax:
            cue = f"高潮落幕段（推高至 -12dB，结尾留 1.5s 余韵淡出）{trim_note}"
        elif idx == n_clips - 1:
            cue = f"尾声收束段（保持 -15dB～-13dB，结尾 1.5s 平滑淡出）{trim_note}"
        elif is_climax and chars == 0:
            cue = f"无对白高潮/反转画面（{tbl_fn or '重点镜'} · 大胆抬至 -11dB 推情绪）{trim_note}"
        elif is_climax:
            cue = f"带台词核心高潮（{tbl_fn or '重点镜'} · 对白处 -16dB 闪避，气口抬至 -12dB）{trim_note}"
        elif chars == 0:
            cue = f"无对白情绪留白段（音乐抬升至 -13dB 填补空间情绪）{trim_note}"
        elif density >= 2.2:
            cue = f"密集对白段（人声主导 · 压低至 -20dB 强闪避防糊字）{trim_note}"
        else:
            cue = f"中速对白推进（常规衬底 -18dB，段内气口微抬至 -15dB）{trim_note}"

        density_label = "纯留白" if chars == 0 else f"{chars}字 / {density:.1f}字·s⁻¹"
        ver_label = f"{seg_id} ({entry['selected_version']})" if entry.get("selected_version") else entry["stem"]
        lines.append(
            f"| `{_fmt_mmss(cursor)} - {_fmt_mmss(cursor + dur)}` | `{ver_label}` | `{dur:.2f}s` | {density_label} | {cue} |"
        )
        cursor += dur

    if all_breathing_windows:
        lines.extend([
            "",
            "## 四、段内无对白呼吸留白窗口（适合乐句抬升点）",
        ])
        for seg_id, gs, ge in all_breathing_windows:
            lines.append(f"- `{_fmt_mmss(gs)} - {_fmt_mmss(ge)}`（`{seg_id}`，时长 `{ge - gs:.1f}s`）：建议将 BGM 从闪避电平回抬至 `-14dB ~ -13dB`。")

    out_md = root / "out" / act_label / "剪映会员配乐卡.md"
    atomic_write_text(out_md, "\n".join(lines) + "\n")
    return out_md


def _find_cjk_font() -> str | None:
    candidates = [
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/msyhbd.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/STHeiti Medium.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return None


def _escape_ffmpeg_filter_path(path_str: str) -> str:
    return path_str.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _escape_drawtext(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
    )


def _ffmpeg_concat_and_mix(
    ffmpeg_bin: str,
    clip_entries: list[dict[str, Any]],
    out_mp4: Path,
    *,
    canvas: dict[str, Any],
    bgm_abs: Path | None = None,
    bgm_volume: float = 0.25,
    ending_card: str = "",
    ending_subtext: str = "",
    ending_dur: float = 2.5,
    srt_path: Path | None = None,
    burn_subtitles: bool = False,
) -> None:
    target_w = int(canvas.get("width") or clip_entries[0]["width"] or 1280)
    target_h = int(canvas.get("height") or clip_entries[0]["height"] or 720)
    aspect_mode = str(canvas.get("aspect_mode") or "16:9")

    inputs: list[str] = []
    filter_parts: list[str] = []
    concat_labels: list[str] = []
    total_dur = 0.0

    for idx, entry in enumerate(clip_entries):
        inputs.extend(["-i", str(entry["path"])])
        dur = max(0.3, float(entry["duration_sec"] or 4.0))
        total_dur += dur
        ts = float(entry.get("trim_start") or 0.0)
        te = float(entry.get("trim_end") or entry.get("raw_duration_sec") or dur)
        is_trimmed = bool(entry.get("trimmed"))
        fade_in_d = min(0.08, dur / 5.0)
        fade_out_d = min(0.10, dur / 5.0)
        fade_out_st = max(0.0, dur - fade_out_d)

        v_prefix = f"trim=start={ts:.3f}:end={te:.3f},setpts=PTS-STARTPTS," if is_trimmed else ""
        filter_parts.append(
            f"[{idx}:v]{v_prefix}scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black,fps=24,setsar=1,format=yuv420p[v{idx}]"
        )
        if entry["has_audio"]:
            a_prefix = f"atrim=start={ts:.3f}:end={te:.3f},asetpts=PTS-STARTPTS," if is_trimmed else ""
            # Per-clip loudness alignment guarantees steady vocal volume across mixed sources (G6-S2).
            filter_parts.append(
                f"[{idx}:a]{a_prefix}aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                f"loudnorm=I=-16:TP=-1.5:LRA=11,"
                f"afade=t=in:st=0:d={fade_in_d:.3f},afade=t=out:st={fade_out_st:.3f}:d={fade_out_d:.3f}[a{idx}]"
            )
        else:
            filter_parts.append(f"anullsrc=channel_layout=stereo:sample_rate=44100:d={dur:.3f}[a{idx}]")
        concat_labels.append(f"[v{idx}][a{idx}]")

    n_segments = len(clip_entries)

    # Optional ending title card appended directly onto master MP4 (G6-03).
    if ending_card.strip():
        card_dur = max(1.0, float(ending_dur))
        total_dur += card_dur
        font_path = _find_cjk_font()
        end_v_chain = f"color=c=black:s={target_w}x{target_h}:r=24:d={card_dur:.3f},format=yuv420p"
        if font_path:
            esc_font = _escape_ffmpeg_filter_path(font_path)
            is_vert = aspect_mode == "9:16"
            main_size = int(target_w * (0.055 if is_vert else 0.042))
            main_x = "(w-text_w)/2-w*0.05" if is_vert else "(w-text_w)/2"
            main_y = "h*0.38" if (is_vert and ending_subtext.strip()) else ("h*0.42" if is_vert else ("h*0.42" if ending_subtext.strip() else "(h-text_h)/2"))
            end_v_chain += (
                f",drawtext=fontfile='{esc_font}':text='{_escape_drawtext(ending_card.strip())}'"
                f":fontcolor=white:fontsize={main_size}:x={main_x}:y={main_y}"
            )
            if ending_subtext.strip():
                sub_size = int(target_w * (0.042 if is_vert else 0.032))
                sub_y = "h*0.50" if is_vert else "h*0.56"
                end_v_chain += (
                    f",drawtext=fontfile='{esc_font}':text='{_escape_drawtext(ending_subtext.strip())}'"
                    f":fontcolor=white@0.88:fontsize={sub_size}:x={main_x}:y={sub_y}"
                )
        filter_parts.append(f"{end_v_chain}[vend]")
        filter_parts.append(f"anullsrc=channel_layout=stereo:sample_rate=44100:d={card_dur:.3f}[aend]")
        concat_labels.append("[vend][aend]")
        n_segments += 1

    filter_parts.append(f"{''.join(concat_labels)}concat=n={n_segments}:v=1:a=1[vcat][acat]")
    video_map = "[vcat]"
    if burn_subtitles and srt_path is not None and srt_path.is_file() and srt_path.read_text(encoding="utf-8", errors="replace").strip():
        esc_srt = _escape_ffmpeg_filter_path(str(srt_path.resolve()))
        if aspect_mode == "9:16":
            force_style = "FontSize=14,MarginV=96,MarginR=54,MarginL=18,Alignment=2,Outline=1"
        else:
            force_style = "FontSize=18,MarginV=32,Alignment=2,Outline=1"
        filter_parts.append(f"[vcat]subtitles='{esc_srt}':force_style='{force_style}'[vsub]")
        video_map = "[vsub]"

    filter_parts.append("[acat]loudnorm=I=-16:TP=-1.5:LRA=11[amain]")

    if bgm_abs is not None:
        bgm_idx = len(clip_entries)
        inputs.extend(["-stream_loop", "-1", "-i", str(bgm_abs)])
        fade_bgm_out = max(0.0, total_dur - 1.5)
        filter_parts.append("[amain]asplit=2[amain_sc][amain_mix]")
        filter_parts.append(
            f"[{bgm_idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
            f"atrim=0:{total_dur:.3f},volume={bgm_volume:.2f},"
            f"afade=t=in:st=0:d=1.0,afade=t=out:st={fade_bgm_out:.3f}:d=1.5[bgm_trimmed]"
        )
        filter_parts.append("[bgm_trimmed][amain_sc]sidechaincompress=threshold=0.03:ratio=4:attack=50:release=400[bgm_ducked]")
        filter_parts.append("[amain_mix][bgm_ducked]amix=inputs=2:duration=first:normalize=0[aout]")
        audio_map = "[aout]"
    else:
        audio_map = "[amain]"

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", video_map,
        "-map", audio_map,
        "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0 or not out_mp4.is_file():
        raise RuntimeError(f"ffmpeg assemble failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[:500]}")


def _parse_jianying_output(stdout_text: str) -> dict[str, Any]:
    for line in reversed((stdout_text or "").splitlines()):
        if line.startswith("DRAFT_RESULT_JSON:"):
            raw = line[len("DRAFT_RESULT_JSON:") :].strip()
            try:
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                pass
    return {}




def _archive_episode_handoff(
    ffmpeg_bin: str,
    root: Path,
    slug: str,
    manifest: dict[str, Any],
    norm_act: str,
    act_label: str,
    clip_entries: list[dict[str, Any]],
    spotting_rel: str,
    jianying_result: dict[str, Any],
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Generate and persist cross-episode handoff archive upon Gate 4 delivery (G6-07)."""
    exports_dir = root / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    tail_frame_rel: str | None = None
    if clip_entries:
        last_clip = clip_entries[-1]
        last_abs = Path(last_clip.get("path") or (root / last_clip["rel"]))
        tail_png = exports_dir / f"handoff_{act_label}_tail.png"
        dur = float(last_clip.get("duration_sec") or 0.0)
        seek_sec = max(0.0, (float(last_clip["trim_end"]) if last_clip.get("trim_end") is not None else dur) - 0.12)
        cmd = [
            ffmpeg_bin, "-y",
            "-ss", f"{seek_sec:.3f}",
            "-i", str(last_abs),
            "-frames:v", "1",
            str(tail_png),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=30,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0 and tail_png.is_file() and tail_png.stat().st_size > 0:
                tail_frame_rel = tail_png.relative_to(root.resolve()).as_posix()
        except Exception:
            tail_frame_rel = None

    entities = manifest.get("entities") or {}
    voice_anchors = {
        aid: {
            "name": info.get("name") or aid,
            "ref_audio_path": (info.get("voice_profile") or {}).get("ref_audio_path") or "",
        }
        for aid, info in (entities.get("actors") or {}).items()
        if isinstance(info, dict)
    }
    prop_states = {
        pid: {"name": info.get("name") or pid, "notes": info.get("continuity_notes") or info.get("description") or ""}
        for pid, info in (entities.get("props") or {}).items()
        if isinstance(info, dict)
    }
    handoff_doc: dict[str, Any] = {
        "act": norm_act,
        "act_label": act_label,
        "created_at": utcnow(),
        "tail_frame": tail_frame_rel,
        "last_clip": clip_entries[-1]["rel"] if clip_entries else None,
        "voice_anchors": voice_anchors,
        "prop_states": prop_states,
        "music_spotting_sheet": spotting_rel,
        "jianying_template_path": jianying_result.get("draft_path") if jianying_result.get("exported") else None,
    }
    handoff_json = exports_dir / f"handoff_{act_label}.json"
    handoff_json.write_text(json.dumps(handoff_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    handoff_doc["handoff_file"] = handoff_json.relative_to(root.resolve()).as_posix()

    with MANIFEST_LOCK:
        fresh = load_manifest(slug, projects_root)
        fresh.setdefault("episode_handoffs", {})[norm_act] = handoff_doc
        save_manifest(slug, fresh, projects_root)
    return handoff_doc


def assemble_episode(
    slug: str,
    act: str = "01",
    *,
    clips: list[str] | None = None,
    bgm_path: str | None = None,
    bgm_volume: float = 0.25,
    ending_card: str = "",
    ending_subtext: str = "",
    burn_subtitles: bool = False,
    export_jianying: bool = True,
    draft_name: str | None = None,
    draft_root: str | None = None,
    allow_overwrite_draft: bool = False,
    allow_draft_preview: bool = False,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Assemble playable master MP4 + canonical SRT + dynamic VIP spotting card + safe Jianying Pro draft."""
    ffmpeg_info = _find_ffmpeg()
    if not ffmpeg_info.get("found") or not ffmpeg_info.get("path"):
        raise RuntimeError("ffmpeg not found; required for episode assembly")
    ffmpeg_bin = str(ffmpeg_info["path"])

    manifest = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    norm_act = normalize_act_id(act) or "01"
    act_label = f"E{norm_act}"
    canvas = _resolve_platform_canvas(manifest)

    existing_delivery = (manifest.get("deliveries") or {}).get(norm_act) or {}
    if not allow_draft_preview and isinstance(existing_delivery, dict) and existing_delivery.get("status") == "delivered":
        raise ManifestError(
            f"第 {norm_act} 集已完成闸 4 封版交付（第 {existing_delivery.get('revision', 1)} 版），"
            "禁止直接覆盖；如需平台审核微调请先开启受控修订（reopen-delivery）。"
        )

    clip_entries = _collect_episode_clips(root, manifest, act_label, explicit_clips=clips)
    if not allow_draft_preview:
        unapproved = [
            f"{e['seg_id']}({e.get('review_status') or 'pending'})"
            for e in clip_entries
            if e.get("review_status") != "approved"
        ]
        if unapproved:
            raise ManifestError(
                f"闸 4 拦截：第 {norm_act} 集仍有未通过创作者亲耳听审的片段（{', '.join(unapproved)}），"
                "请先确认全部非重拍片段均标为「通过」，或使用试剪预览模式（--draft-preview）。"
            )

    srt_res = generate_srt_from_episode(
        slug,
        norm_act,
        clip_entries,
        projects_root=projects_root,
        manifest=manifest,
        return_details=True,
    )
    assert isinstance(srt_res, tuple)
    srt_path, subtitle_cues, ortho_corrections, seg_analysis = srt_res

    spotting_path = generate_music_spotting_sheet(
        slug,
        norm_act,
        clip_entries,
        manifest,
        seg_analysis=seg_analysis,
        projects_root=projects_root,
    )

    bgm_abs: Path | None = None
    if bgm_path:
        raw_bgm = Path(bgm_path)
        bgm_abs = raw_bgm.resolve() if raw_bgm.is_absolute() else sandbox_path(root, str(bgm_path).replace("\\", "/"))
        if not bgm_abs.is_file():
            raise FileNotFoundError(f"BGM file not found: {bgm_abs}")

    if allow_draft_preview:
        master_mp4 = root / "out" / f"{slug}_{act_label}_preview.mp4"
    elif isinstance(existing_delivery, dict) and existing_delivery.get("status") == "revising":
        next_rev = int(existing_delivery.get("revision") or 1) + 1
        master_mp4 = root / "out" / f"{slug}_{act_label}_master_r{next_rev}.mp4"
    else:
        master_mp4 = root / "out" / f"{slug}_{act_label}_master.mp4"

    _ffmpeg_concat_and_mix(
        ffmpeg_bin,
        clip_entries,
        master_mp4,
        canvas=canvas,
        bgm_abs=bgm_abs,
        bgm_volume=bgm_volume,
        ending_card=ending_card,
        ending_subtext=ending_subtext,
        srt_path=srt_path,
        burn_subtitles=burn_subtitles,
    )

    # Optional Jianying Pro editable draft export via uv + pyJianYingDraft template.
    jianying_result: dict[str, Any] = {"exported": False, "reason": "skipped"}
    if export_jianying:
        uv_bin = shutil.which("uv")
        tpl_path = REPO_ROOT / "skills/cli-runners/references/build_jianying_draft_template.py"
        jy_default = Path(draft_root) if draft_root else _default_jianying_draft_root()
        if not uv_bin:
            jianying_result = {"exported": False, "reason": "uv_not_found"}
        elif not jy_default.is_dir():
            jianying_result = {"exported": False, "reason": "jianying_draft_root_missing", "expected_root": str(jy_default)}
        elif not tpl_path.is_file():
            jianying_result = {"exported": False, "reason": "template_missing"}
        else:
            title = str((manifest.get("project") or {}).get("title") or slug)
            d_name = draft_name or f"{title}_{act_label}粗剪"
            cmd = [
                uv_bin, "run", "--with", "pyJianYingDraft", str(tpl_path),
                "--slug", slug,
                "--act", norm_act,
                "--project-dir", str(root),
                "--draft-root", str(jy_default),
                "--draft-name", d_name,
                "--clips", *[e["rel"] for e in clip_entries],
                "--srt-file", str(srt_path),
            ]
            if bgm_abs is not None:
                cmd.extend(["--bgm-file", str(bgm_abs), "--bgm-volume", str(bgm_volume)])
            if ending_card:
                cmd.extend(["--ending-text", ending_card])
            if ending_subtext:
                cmd.extend(["--ending-subtext", ending_subtext])
            if allow_overwrite_draft:
                cmd.append("--allow-overwrite")
            proc = subprocess.run(
                cmd,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            parsed_jy = _parse_jianying_output(proc.stdout or "")
            if proc.returncode == 0:
                actual_name = str(parsed_jy.get("draft_name") or d_name)
                actual_path = str(parsed_jy.get("draft_path") or (jy_default / actual_name))
                jianying_result = {
                    "exported": True,
                    "draft_name": actual_name,
                    "draft_path": actual_path,
                    "incremented_copy": bool(parsed_jy.get("incremented_copy", False)),
                    "canvas": f"{parsed_jy.get('width', canvas['width'])}x{parsed_jy.get('height', canvas['height'])}",
                    "aspect_mode": str(parsed_jy.get("aspect_mode") or canvas["aspect_mode"]),
                    "output": (proc.stdout or proc.stderr or "")[:600],
                }
            else:
                jianying_result = {
                    "exported": False,
                    "reason": "template_failed",
                    "draft_path": None,
                    "error": (proc.stderr or proc.stdout or "")[:600],
                }

    master_rel = master_mp4.relative_to(root.resolve()).as_posix()
    srt_rel = srt_path.relative_to(root.resolve()).as_posix()
    spotting_rel = spotting_path.relative_to(root.resolve()).as_posix()

    selected_clip_summary = [
        {
            "seg_id": e["seg_id"],
            "file": e["rel"],
            "version": e.get("selected_version"),
            "duration_sec": e["duration_sec"],
            "trimmed": bool(e.get("trimmed")),
            "trim_start": e["trim_start"],
            "trim_end": e["trim_end"],
        }
        for e in clip_entries
    ]

    delivery_entry: dict[str, Any] | None = None
    if not allow_draft_preview:
        delivery_entry = record_episode_delivery(
            slug,
            norm_act,
            {
                "clip_count": len(clip_entries),
                "clips": [e["rel"] for e in clip_entries],
                "selected_clips": selected_clip_summary,
                "canvas": f"{canvas['width']}x{canvas['height']}",
                "aspect_mode": canvas["aspect_mode"],
                "master_mp4": master_rel,
                "srt_file": srt_rel,
                "subtitle_count": len(subtitle_cues),
                "orthography_corrections": ortho_corrections,
                "music_spotting_sheet": spotting_rel,
                "jianying_draft": jianying_result,
            },
            projects_root=projects_root,
        )

    out_payload: dict[str, Any] = {
        "status": "preview_assembled" if allow_draft_preview else "assembled",
        "slug": slug,
        "act": norm_act,
        "canvas": canvas,
        "clip_count": len(clip_entries),
        "selected_clips": selected_clip_summary,
        "master_mp4": master_rel,
        "srt_file": srt_rel,
        "subtitle_count": len(subtitle_cues),
        "orthography_corrections": ortho_corrections,
        "music_spotting_sheet": spotting_rel,
        "jianying_draft": jianying_result,
    }
    if delivery_entry is not None:
        out_payload["delivery"] = delivery_entry
        handoff_doc = _archive_episode_handoff(
            ffmpeg_bin,
            root,
            slug,
            manifest,
            norm_act,
            act_label,
            clip_entries,
            spotting_rel,
            jianying_result,
            projects_root=projects_root,
        )
        out_payload["episode_handoff"] = handoff_doc
    return out_payload
