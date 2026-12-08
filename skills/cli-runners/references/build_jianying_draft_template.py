"""Reusable Jianying Pro rough-cut draft builder for NB-AI-VEDIO.

Run via `uv run --with pyJianYingDraft` to keep the main repo strictly stdlib-only:
    uv run --with pyJianYingDraft skills/cli-runners/references/build_jianying_draft_template.py ^
        --slug old_table_life --act 01 --draft-name "一张老餐桌的一生_E01粗剪" ^
        --hook-clip S10 --hook-start 8.017 --hook-dur 4.0 --ending-text "别让等待，成为遗憾…"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any


CLIP_NUM_RE = re.compile(r"(\d+)")
VERSION_SUFFIX_RE = re.compile(r"_v(\d+)$", re.IGNORECASE)
REVISION_SUFFIX_RE = re.compile(r"_修订(\d+)$")
SRT_TIME_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
)


def default_draft_root(platform_name: str | None = None) -> Path:
    """Return canonical Jianying Pro draft folder for Windows or macOS (G6-03)."""
    plat = (platform_name or sys.platform).lower()
    if plat == "darwin":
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


def fmt_sec(us: int) -> str:
    return f"{us / 1_000_000:.3f}s"


def _base_segment_id(stem: str) -> str:
    return VERSION_SUFFIX_RE.sub("", str(stem or "").strip())


def _clip_version_num(stem: str) -> int:
    m = VERSION_SUFFIX_RE.search(str(stem or "").strip())
    return int(m.group(1)) if m else 0


def _clip_sort_key(path_or_id: Path | str) -> tuple[int, str]:
    raw = path_or_id.stem if isinstance(path_or_id, Path) else str(path_or_id)
    base = _base_segment_id(raw)
    match = CLIP_NUM_RE.search(base)
    return (int(match.group(1)) if match else 999999, base)


def _lookup_review(seg_id: str, clip_stem: str, act_label: str, reviews: dict[str, Any]) -> dict[str, Any]:
    for key in (f"{act_label}/{clip_stem}", f"{act_label}/{seg_id}", clip_stem, seg_id):
        entry = reviews.get(key)
        if isinstance(entry, dict):
            return entry
    return {}


def _is_skipped_by_review(seg_id: str, clip_stem: str, act_label: str, reviews: dict[str, Any]) -> bool:
    return str(_lookup_review(seg_id, clip_stem, act_label, reviews).get("status") or "") == "reshoot"


def resolve_canvas_spec(
    manifest: dict[str, Any],
    *,
    repo_root: Path | None = None,
    override_width: int | None = None,
    override_height: int | None = None,
) -> dict[str, Any]:
    """Auto-resolve real project canvas width/height and aspect mode (9:16, 16:9, 2.39:1) (G6-03)."""
    proj = manifest.get("project") or {}
    platform = str(proj.get("platform") or "cinema-16x9").strip()
    low = platform.lower()
    width, height = 1920, 1080
    aspect_mode = "16:9"

    reg_base = (repo_root or Path(__file__).resolve().parents[3]) / "registry" / "platforms"
    plat_file = reg_base / f"{platform}.json"
    if plat_file.is_file():
        try:
            pdata = json.loads(plat_file.read_text(encoding="utf-8"))
            rec_res = str(pdata.get("recommended_resolution") or "")
            m = re.fullmatch(r"(\d+)x(\d+)", rec_res.strip(), re.IGNORECASE)
            if m:
                width, height = int(m.group(1)), int(m.group(2))
        except (OSError, ValueError, TypeError):
            pass

    if "9x16" in low or "9:16" in low:
        width, height = (width, height) if height > width else (1080, 1920)
        aspect_mode = "9:16"
    elif "239" in low or "2.39" in low or "21x9" in low or "21:9" in low:
        width, height = (width, height) if (width / max(1, height)) > 2.1 else (2560, 1080)
        aspect_mode = "2.39:1"
    else:
        aspect_mode = "16:9"

    if override_width is not None and override_height is not None:
        width, height = int(override_width), int(override_height)
        ratio = width / max(1, height)
        if ratio < 0.8:
            aspect_mode = "9:16"
        elif ratio > 2.1:
            aspect_mode = "2.39:1"
        else:
            aspect_mode = "16:9"
    elif override_width is not None:
        width = int(override_width)
    elif override_height is not None:
        height = int(override_height)

    return {
        "platform": platform,
        "width": width,
        "height": height,
        "aspect_mode": aspect_mode,
    }


def resolve_safe_zone_layout(aspect_mode: str, *, has_ending_subtext: bool = False) -> dict[str, Any]:
    """Compute subtitle & ending-card geometry respecting 9:16 3-way safe zones (bottom 28%, right 16%, top 13%) (G6-03/G6-S3)."""
    if aspect_mode == "9:16":
        # Jianying normalized coordinates: y in [-1.0 (bottom), +1.0 (top)], x in [-1.0 (left), +1.0 (right)].
        # Bottom 28% dead zone ends at y = -0.44; top 13% dead zone starts at y = +0.74;
        # Right 16% button column starts at x = +0.68, left 5% margin ends at x = -0.90 -> center x = -0.11, span = 0.79.
        return {
            "mode": "vertical_9x16_3way_safe",
            "subtitle_transform_x": -0.11,
            "subtitle_transform_y": -0.34,
            "subtitle_size": 6.5,
            "subtitle_max_line_width": 0.72,
            "ending_transform_x": -0.11,
            "ending_main_y": 0.18 if has_ending_subtext else 0.08,
            "ending_sub_y": -0.08,
            "ending_max_line_width": 0.72,
            "ending_main_size_cap": 8.0,
            "ending_sub_size_cap": 10.5,
            "safe_margins_pct": {"top": 13, "right": 16, "bottom": 28, "left": 5},
        }
    if aspect_mode == "2.39:1":
        return {
            "mode": "cinema_239x1_safe",
            "subtitle_transform_x": 0.0,
            "subtitle_transform_y": -0.70,
            "subtitle_size": 7.0,
            "subtitle_max_line_width": 0.80,
            "ending_transform_x": 0.0,
            "ending_main_y": 0.14 if has_ending_subtext else 0.0,
            "ending_sub_y": -0.16,
            "ending_max_line_width": 0.80,
            "ending_main_size_cap": 10.0,
            "ending_sub_size_cap": 14.0,
            "safe_margins_pct": {"top": 6, "right": 6, "bottom": 14, "left": 6},
        }
    return {
        "mode": "landscape_16x9_safe",
        "subtitle_transform_x": 0.0,
        "subtitle_transform_y": -0.72,
        "subtitle_size": 7.0,
        "subtitle_max_line_width": 0.82,
        "ending_transform_x": 0.0,
        "ending_main_y": 0.14 if has_ending_subtext else 0.0,
        "ending_sub_y": -0.16,
        "ending_max_line_width": 0.82,
        "ending_main_size_cap": 10.0,
        "ending_sub_size_cap": 14.0,
        "safe_margins_pct": {"top": 5, "right": 5, "bottom": 14, "left": 5},
    }


def resolve_unique_draft_name(
    draft_root: Path,
    base_name: str,
    *,
    allow_overwrite: bool = False,
) -> tuple[str, bool]:
    """Never overwrite an existing edited Jianying draft; auto-increment `_修订2`, `_修订3`, ... (G6-S1)."""
    clean_base = str(base_name or "").strip()
    if allow_overwrite or not (draft_root / clean_base).exists():
        return clean_base, False
    stem = REVISION_SUFFIX_RE.sub("", clean_base)
    idx = 2
    while (draft_root / f"{stem}_修订{idx}").exists():
        idx += 1
    return f"{stem}_修订{idx}", True


def parse_srt_intervals(srt_path: Path, *, merge_gap_us: int = 400_000) -> list[tuple[int, int]]:
    """Parse SRT timestamps into merged speech intervals in microseconds for BGM vocal ducking."""
    if not srt_path.is_file():
        return []
    text = srt_path.read_text(encoding="utf-8-sig", errors="replace")
    raw: list[tuple[int, int]] = []
    for m in SRT_TIME_RE.finditer(text):
        h1, m1, s1, ms1, h2, m2, s2, ms2 = (int(g) for g in m.groups())
        t0 = ((h1 * 3600 + m1 * 60 + s1) * 1000 + ms1) * 1000
        t1 = ((h2 * 3600 + m2 * 60 + s2) * 1000 + ms2) * 1000
        if t1 > t0:
            raw.append((t0, t1))
    if not raw:
        return []
    raw.sort()
    merged: list[tuple[int, int]] = [raw[0]]
    for st, en in raw[1:]:
        prev_st, prev_en = merged[-1]
        if st <= prev_en + merge_gap_us:
            merged[-1] = (prev_st, max(prev_en, en))
        else:
            merged.append((st, en))
    return merged


def collect_body_clips(
    out_dir: Path,
    manifest: dict[str, Any],
    act_label: str,
    include_clips: list[str] | None,
    *,
    project_dir: Path | None = None,
) -> list[Path]:
    """Collect ordered unique selected clip files, isolating unselected multi-version takes (G6-02)."""
    reviews = manifest.get("video_reviews") or {}
    video_clips = manifest.get("video_clips") or {}
    root = project_dir or out_dir.parent.parent

    if include_clips:
        clips: list[Path] = []
        for c in include_clips:
            raw = Path(c)
            if raw.is_absolute() or "/" in c or "\\" in c:
                cand = raw if raw.is_absolute() else (root / raw)
                if not cand.is_file():
                    cand = out_dir / c
            else:
                cand = out_dir / (c if c.endswith(".mp4") else f"{c}.mp4")
                if not cand.is_file():
                    seg_id = _base_segment_id(Path(c).stem)
                    rec = video_clips.get(f"{act_label}/{seg_id}") or video_clips.get(seg_id)
                    if isinstance(rec, dict):
                        sel_ver = str(rec.get("selected_version") or "")
                        match = next((v for v in (rec.get("versions") or []) if str(v.get("version") or "") == sel_ver), None)
                        if match and match.get("file"):
                            cand = root / str(match["file"])
            clips.append(cand.resolve())
        missing = [str(p) for p in clips if not p.is_file()]
        if missing:
            raise FileNotFoundError(f"Missing requested MP4 clips: {missing}")
        return clips

    by_seg: dict[str, list[Path]] = {}
    for p in out_dir.iterdir():
        if p.is_file() and p.suffix.lower() == ".mp4" and not p.name.startswith(("_", ".")):
            by_seg.setdefault(_base_segment_id(p.stem), []).append(p)

    selected: list[Path] = []
    for seg_id in sorted(by_seg.keys(), key=_clip_sort_key):
        chosen: Path | None = None
        rec = video_clips.get(f"{act_label}/{seg_id}") or video_clips.get(seg_id)
        if isinstance(rec, dict):
            sel_ver = str(rec.get("selected_version") or "")
            match = next((v for v in (rec.get("versions") or []) if str(v.get("version") or "") == sel_ver), None)
            if match and match.get("file"):
                cand = (root / str(match["file"])).resolve()
                if cand.is_file():
                    chosen = cand
        if chosen is None and by_seg[seg_id]:
            chosen = sorted(by_seg[seg_id], key=lambda p: (_clip_version_num(p.stem), p.stem))[-1].resolve()
        if chosen is None:
            continue
        if _is_skipped_by_review(seg_id, chosen.stem, act_label, reviews):
            continue
        selected.append(chosen)

    if not selected:
        raise FileNotFoundError(f"No eligible MP4 clips found in {out_dir}")
    return selected


def _resolve_clip_trim_us(
    clip_path: Path,
    mat_duration_us: int,
    act_label: str,
    reviews: dict[str, Any],
) -> tuple[int, int]:
    """Read lossless trim_start / trim_end from manifest.video_reviews in microseconds (G6-05)."""
    seg_id = _base_segment_id(clip_path.stem)
    rev = _lookup_review(seg_id, clip_path.stem, act_label, reviews)
    ts = rev.get("trim_start")
    te = rev.get("trim_end")
    start_us = max(0, int(round(float(ts) * 1_000_000))) if ts is not None else 0
    end_us = min(mat_duration_us, int(round(float(te) * 1_000_000))) if te is not None else mat_duration_us
    if start_us >= mat_duration_us:
        start_us = 0
    dur_us = max(100_000, end_us - start_us) if end_us > start_us else mat_duration_us
    dur_us = min(dur_us, max(100_000, mat_duration_us - start_us))
    return start_us, dur_us


def _apply_bgm_ducking_keyframes(
    bgm_seg: Any,
    chunk_start_us: int,
    chunk_dur_us: int,
    speech_intervals: list[tuple[int, int]],
    *,
    normal_vol: float,
    duck_ratio: float = 0.42,
) -> int:
    """Write smooth volume ducking keyframes onto a BGM AudioSegment wherever speech occurs (G6-03)."""
    if not speech_intervals or chunk_dur_us <= 0:
        return 0
    chunk_end_us = chunk_start_us + chunk_dur_us
    duck_vol = round(max(0.04, normal_vol * duck_ratio), 3)
    ramp_in_us = 150_000
    ramp_out_us = 300_000

    points: dict[int, float] = {}

    def _put(offset_us: int, vol: float) -> None:
        clamped = max(0, min(chunk_dur_us, int(offset_us)))
        if clamped not in points or vol < points[clamped]:
            points[clamped] = vol

    overlapped = False
    for sp_start, sp_end in speech_intervals:
        if sp_end <= chunk_start_us or sp_start >= chunk_end_us:
            continue
        overlapped = True
        pre_off = sp_start - ramp_in_us - chunk_start_us
        in_off = sp_start - chunk_start_us
        out_off = sp_end - chunk_start_us
        post_off = sp_end + ramp_out_us - chunk_start_us

        if pre_off >= 0:
            _put(pre_off, normal_vol)
        _put(in_off, duck_vol)
        _put(out_off, duck_vol)
        if post_off <= chunk_dur_us:
            _put(post_off, normal_vol)

    if not overlapped:
        return 0

    for off in sorted(points.keys()):
        bgm_seg.add_keyframe(off, points[off])
    return len(points)


def build_draft(args: argparse.Namespace) -> dict[str, Any]:
    from pyJianYingDraft import (
        AudioMaterial,
        AudioSegment,
        ClipSettings,
        DraftFolder,
        KeyframeProperty,
        TextSegment,
        TextStyle,
        Timerange,
        TrackSpec,
        TrackType,
        VideoMaterial,
        VideoSegment,
    )

    repo_root = Path(__file__).resolve().parents[3]
    project_dir = Path(args.project_dir) if args.project_dir else (repo_root / "projects" / args.slug)
    manifest_path = project_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest.json not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    reviews = manifest.get("video_reviews") or {}

    act_num = int(re.sub(r"[^0-9]", "", args.act) or "1")
    act_label = f"E{act_num:02d}"
    out_dir = project_dir / "out" / act_label
    if not out_dir.is_dir():
        raise FileNotFoundError(f"Episode output directory not found: {out_dir}")

    draft_root = Path(args.draft_root) if args.draft_root else default_draft_root()
    if not draft_root.is_dir():
        raise FileNotFoundError(f"Jianying draft root does not exist: {draft_root}")

    canvas = resolve_canvas_spec(
        manifest,
        repo_root=repo_root,
        override_width=args.width,
        override_height=args.height,
    )
    width = canvas["width"]
    height = canvas["height"]
    aspect_mode = canvas["aspect_mode"]
    layout = resolve_safe_zone_layout(aspect_mode, has_ending_subtext=bool(args.ending_subtext))

    body_clips = collect_body_clips(out_dir, manifest, act_label, args.clips, project_dir=project_dir)
    title = str((manifest.get("project") or {}).get("title") or args.slug)
    requested_name = args.draft_name or f"{title}_{act_label}粗剪"
    draft_name, was_incremented = resolve_unique_draft_name(
        draft_root,
        requested_name,
        allow_overwrite=bool(args.allow_overwrite),
    )

    draft_folder = DraftFolder(str(draft_root))
    script = draft_folder.create_draft(
        draft_name,
        width=width,
        height=height,
        fps=args.fps,
        maintrack_adsorb=False,
        allow_replace=bool(args.allow_overwrite),
    )
    tracks = [
        TrackSpec(TrackType.audio, "bgm"),
        TrackSpec(TrackType.video, "main_video"),
        TrackSpec(TrackType.text, "ending_card"),
    ]
    if args.ending_subtext:
        tracks.append(TrackSpec(TrackType.text, "ending_card_sub"))
    script.append_tracks(tracks)

    timeline_rows: list[tuple[str, str, str, str, str]] = []
    cursor = 0

    if args.hook_clip:
        hook_file = out_dir / (args.hook_clip if args.hook_clip.endswith(".mp4") else f"{args.hook_clip}.mp4")
        if not hook_file.is_file():
            raise FileNotFoundError(f"Hook clip not found: {hook_file}")
        hook_mat = VideoMaterial(str(hook_file.resolve()))
        if hook_mat.duration <= 0:
            raise ValueError(f"Invalid hook clip duration: {hook_mat.duration}")
        hook_dur_us = int(round(args.hook_dur * 1_000_000))
        if args.hook_start is not None:
            hook_start_us = max(0, int(round(args.hook_start * 1_000_000)))
        else:
            hook_start_us = max(0, hook_mat.duration - hook_dur_us)
        actual_hook_dur = min(hook_dur_us, max(0, hook_mat.duration - hook_start_us))
        if actual_hook_dur <= 0:
            raise ValueError("Computed hook duration <= 0; check --hook-start and --hook-dur")
        hook_seg = VideoSegment(
            hook_mat,
            target_timerange=Timerange(cursor, actual_hook_dur),
            source_timerange=Timerange(hook_start_us, actual_hook_dur),
            volume=1.0,
        )
        hook_seg.add_fade(min(80_000, actual_hook_dur // 5), min(100_000, actual_hook_dur // 5))
        script.add_segment(hook_seg, "main_video")
        timeline_rows.append(
            (
                f"HOOK({hook_file.stem})",
                hook_file.name,
                f"{fmt_sec(hook_start_us)} -> {fmt_sec(hook_start_us + actual_hook_dur)}",
                f"{fmt_sec(cursor)} -> {fmt_sec(cursor + actual_hook_dur)}",
                fmt_sec(actual_hook_dur),
            )
        )
        cursor += actual_hook_dur
        open_gap_us = int(round(args.open_gap * 1_000_000))
        if open_gap_us > 0:
            timeline_rows.append(("BLACK_GAP_OPEN", "(black)", "-", f"{fmt_sec(cursor)} -> {fmt_sec(cursor + open_gap_us)}", fmt_sec(open_gap_us)))
            cursor += open_gap_us

    n_body = len(body_clips)
    for idx, clip_path in enumerate(body_clips):
        mat = VideoMaterial(str(clip_path.resolve()))
        if mat.duration <= 0:
            raise ValueError(f"Invalid clip duration for {clip_path.name}: {mat.duration}")
        src_start_us, actual_dur_us = _resolve_clip_trim_us(clip_path, mat.duration, act_label, reviews)
        seg = VideoSegment(
            mat,
            target_timerange=Timerange(cursor, actual_dur_us),
            source_timerange=Timerange(src_start_us, actual_dur_us),
            volume=1.0,
        )
        # Seam micro audio fade-in/out on every clip to prevent edit pops/clicks (G6-03).
        fade_in_us = min(80_000, actual_dur_us // 5)
        fade_out_us = min(100_000, actual_dur_us // 5)
        seg.add_fade(fade_in_us, fade_out_us)
        # Subtle visual fade-in on opening clip and fade-out on final clip for clean bookends.
        if idx == 0 and not args.hook_clip and actual_dur_us >= 400_000:
            seg.add_keyframe(KeyframeProperty.alpha, 0, 0.0)
            seg.add_keyframe(KeyframeProperty.alpha, min(200_000, actual_dur_us // 4), 1.0)
        if idx == n_body - 1 and actual_dur_us >= 400_000:
            v_fade_out = min(250_000, actual_dur_us // 4)
            seg.add_keyframe(KeyframeProperty.alpha, actual_dur_us - v_fade_out, 1.0)
            seg.add_keyframe(KeyframeProperty.alpha, actual_dur_us, 0.0)

        script.add_segment(seg, "main_video")
        timeline_rows.append(
            (
                clip_path.stem,
                clip_path.name,
                f"{fmt_sec(src_start_us)} -> {fmt_sec(src_start_us + actual_dur_us)}",
                f"{fmt_sec(cursor)} -> {fmt_sec(cursor + actual_dur_us)}",
                fmt_sec(actual_dur_us),
            )
        )
        cursor += actual_dur_us

    if args.ending_text:
        end_gap_us = int(round(args.end_gap * 1_000_000))
        if end_gap_us > 0:
            timeline_rows.append(("BLACK_GAP_END", "(black)", "-", f"{fmt_sec(cursor)} -> {fmt_sec(cursor + end_gap_us)}", fmt_sec(end_gap_us)))
            cursor += end_gap_us
        end_dur_us = int(round(args.ending_dur * 1_000_000))
        color_map = {"white": (1.0, 1.0, 1.0), "red": (0.92, 0.16, 0.16)}
        main_color = color_map.get(args.ending_color.lower(), (1.0, 1.0, 1.0))
        main_size = min(float(args.ending_size), float(layout["ending_main_size_cap"]))
        ending_seg = TextSegment(
            args.ending_text,
            Timerange(cursor, end_dur_us),
            style=TextStyle(
                size=main_size,
                color=main_color,
                align=1,
                letter_spacing=4,
                auto_wrapping=True,
                max_line_width=float(layout["ending_max_line_width"]),
            ),
            clip_settings=ClipSettings(
                transform_x=float(layout["ending_transform_x"]),
                transform_y=float(layout["ending_main_y"]),
            ),
        )
        script.add_segment(ending_seg, "ending_card")
        timeline_rows.append(("ENDING_CARD", f"Text({args.ending_color}): {args.ending_text}", "-", f"{fmt_sec(cursor)} -> {fmt_sec(cursor + end_dur_us)}", fmt_sec(end_dur_us)))

        if args.ending_subtext:
            sub_delay_us = int(round(args.ending_sub_delay * 1_000_000))
            sub_start = cursor + sub_delay_us
            sub_dur_us = max(500_000, end_dur_us - sub_delay_us)
            sub_size = min(float(args.ending_sub_size), float(layout["ending_sub_size_cap"]))
            sub_seg = TextSegment(
                args.ending_subtext,
                Timerange(sub_start, sub_dur_us),
                style=TextStyle(
                    size=sub_size,
                    color=(1.0, 1.0, 1.0),
                    align=1,
                    letter_spacing=6,
                    auto_wrapping=True,
                    max_line_width=float(layout["ending_max_line_width"]),
                ),
                clip_settings=ClipSettings(
                    transform_x=float(layout["ending_transform_x"]),
                    transform_y=float(layout["ending_sub_y"]),
                ),
            )
            script.add_segment(sub_seg, "ending_card_sub")
            timeline_rows.append(("ENDING_CARD_SUB", f"Text(white): {args.ending_subtext}", "-", f"{fmt_sec(sub_start)} -> {fmt_sec(sub_start + sub_dur_us)}", fmt_sec(sub_dur_us)))
        cursor += end_dur_us

    srt_path: Path | None = None
    speech_intervals: list[tuple[int, int]] = []
    if args.srt_file:
        cand_srt = Path(args.srt_file)
        if not cand_srt.is_absolute():
            cand_srt = (project_dir / cand_srt).resolve()
        if cand_srt.is_file() and cand_srt.read_text(encoding="utf-8-sig", errors="replace").strip():
            srt_path = cand_srt
            speech_intervals = parse_srt_intervals(srt_path)

    bgm_loops = 0
    ducking_kf_total = 0
    if args.bgm_file and cursor > 0:
        bgm_path = Path(args.bgm_file)
        if not bgm_path.is_absolute():
            bgm_path = (project_dir / bgm_path).resolve()
        if not bgm_path.is_file():
            raise FileNotFoundError(f"BGM file not found: {bgm_path}")
        bgm_mat = AudioMaterial(str(bgm_path))
        mat_dur = max(1, int(bgm_mat.duration))
        bgm_cursor = 0
        normal_vol = float(args.bgm_volume)
        # Loop BGM seamlessly across the entire timeline with fade-in/out & vocal ducking keyframes (G6-03).
        while bgm_cursor < cursor:
            chunk_dur = min(mat_dur, cursor - bgm_cursor)
            if chunk_dur <= 0:
                break
            is_first = bgm_cursor == 0
            is_last = (bgm_cursor + chunk_dur) >= cursor
            bgm_seg = AudioSegment(
                bgm_mat,
                target_timerange=Timerange(bgm_cursor, chunk_dur),
                source_timerange=Timerange(0, chunk_dur),
                volume=normal_vol,
            )
            in_fade = min(1_000_000, chunk_dur // 3) if is_first else min(150_000, chunk_dur // 5)
            out_fade = min(1_500_000, chunk_dur // 2) if is_last else min(150_000, chunk_dur // 5)
            bgm_seg.add_fade(in_fade, out_fade)
            ducking_kf_total += _apply_bgm_ducking_keyframes(
                bgm_seg,
                bgm_cursor,
                chunk_dur,
                speech_intervals,
                normal_vol=normal_vol,
            )
            script.add_segment(bgm_seg, "bgm")
            bgm_loops += 1
            timeline_rows.append((
                f"BGM#{bgm_loops}",
                bgm_path.name,
                f"0.000s -> {fmt_sec(chunk_dur)}",
                f"{fmt_sec(bgm_cursor)} -> {fmt_sec(bgm_cursor + chunk_dur)}",
                fmt_sec(chunk_dur),
            ))
            bgm_cursor += chunk_dur

    if srt_path is not None:
        script.import_srt(
            str(srt_path),
            "subtitles",
            text_style=TextStyle(
                size=float(layout["subtitle_size"]),
                color=(1.0, 1.0, 1.0),
                align=1,
                auto_wrapping=True,
                max_line_width=float(layout["subtitle_max_line_width"]),
            ),
            clip_settings=ClipSettings(
                transform_x=float(layout["subtitle_transform_x"]),
                transform_y=float(layout["subtitle_transform_y"]),
            ),
        )
        timeline_rows.append(("SUBTITLES", srt_path.name, "-", f"0.000s -> {fmt_sec(cursor)}", "-"))

    script.save()
    final_path = draft_root / draft_name
    result_summary = {
        "draft_name": draft_name,
        "requested_name": requested_name,
        "draft_path": str(final_path),
        "incremented_copy": was_incremented,
        "width": width,
        "height": height,
        "fps": args.fps,
        "aspect_mode": aspect_mode,
        "safe_zone": layout,
        "clip_count": len(body_clips),
        "total_duration_sec": round(cursor / 1_000_000, 3),
        "bgm_loops": bgm_loops,
        "ducking_keyframes": ducking_kf_total,
    }
    print(f"Draft saved to: {final_path}")
    if was_incremented:
        print(f"Anti-overwrite active: preserved '{requested_name}', created '{draft_name}'")
    print(f"Canvas: {width}x{height} ({aspect_mode}, {layout['mode']}) @ {args.fps}fps | Total duration: {fmt_sec(cursor)}")
    for row in timeline_rows:
        print(f"  {row[0]:<18} {row[1]:<22} {row[2]:<22} {row[3]:<22} {row[4]}")
    print(f"DRAFT_RESULT_JSON: {json.dumps(result_summary, ensure_ascii=False)}")
    return result_summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build editable Jianying Pro rough-cut draft from manifest + out/EXX")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--act", default="01")
    parser.add_argument("--project-dir", default=None)
    parser.add_argument("--draft-root", default=None)
    parser.add_argument("--draft-name", default=None)
    parser.add_argument("--clips", nargs="+", default=None, help="explicit clip IDs or project-relative paths in order; default scans out/EXX skipping reshoot and unselected versions")
    parser.add_argument("--bgm-file", default=None, help="optional local free audio file for looped + ducked bgm track")
    parser.add_argument("--bgm-volume", type=float, default=0.25, help="initial BGM volume (0.0-1.0)")
    parser.add_argument("--srt-file", default=None, help="optional .srt subtitle file to import")
    parser.add_argument("--hook-clip", default=None, help="optional clip ID whose tail/slice serves as opening hook")
    parser.add_argument("--hook-start", type=float, default=None, help="optional start seconds inside --hook-clip")
    parser.add_argument("--hook-dur", type=float, default=4.0, help="opening hook duration in seconds")
    parser.add_argument("--open-gap", type=float, default=0.5, help="black gap after opening hook in seconds")
    parser.add_argument("--end-gap", type=float, default=1.0, help="black gap before ending title card in seconds")
    parser.add_argument("--ending-text", default="", help="optional ending title card text")
    parser.add_argument("--ending-color", default="white", choices=["white", "red"], help="ending main text color")
    parser.add_argument("--ending-size", type=float, default=9.0, help="ending main text font size")
    parser.add_argument("--ending-dur", type=float, default=3.0, help="ending title card duration in seconds")
    parser.add_argument("--ending-subtext", default="", help="optional second-beat ending punchline text (white)")
    parser.add_argument("--ending-sub-delay", type=float, default=1.0, help="delay in seconds before second-beat text appears")
    parser.add_argument("--ending-sub-size", type=float, default=14.0, help="second-beat text font size")
    parser.add_argument("--width", type=int, default=None, help="optional canvas width override (defaults to project platform spec)")
    parser.add_argument("--height", type=int, default=None, help="optional canvas height override (defaults to project platform spec)")
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--allow-overwrite", action="store_true", help="explicitly allow replacing an existing draft with the same name (disabled by default)")
    return parser.parse_args()


if __name__ == "__main__":
    build_draft(parse_args())
