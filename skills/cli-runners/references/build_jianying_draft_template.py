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
from pathlib import Path

from pyJianYingDraft import (
    AudioMaterial,
    AudioSegment,
    ClipSettings,
    DraftFolder,
    TextSegment,
    TextStyle,
    Timerange,
    TrackSpec,
    TrackType,
    VideoMaterial,
    VideoSegment,
)


CLIP_NUM_RE = re.compile(r"(\d+)")


def default_draft_root() -> Path:
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft"


def fmt_sec(us: int) -> str:
    return f"{us / 1_000_000:.3f}s"


def _clip_sort_key(path: Path) -> tuple[int, str]:
    match = CLIP_NUM_RE.search(path.stem)
    return (int(match.group(1)) if match else 999999, path.stem)


def _is_skipped_by_review(clip_id: str, act_label: str, reviews: dict) -> bool:
    for key in (clip_id, f"{act_label}/{clip_id}"):
        entry = reviews.get(key)
        if isinstance(entry, dict) and entry.get("status") == "reshoot":
            return True
    return False


def collect_body_clips(out_dir: Path, manifest: dict, act_label: str, include_clips: list[str] | None) -> list[Path]:
    reviews = manifest.get("video_reviews") or {}
    if include_clips:
        clips: list[Path] = []
        for c in include_clips:
            raw = Path(c)
            if raw.is_absolute() or "/" in c or "\\" in c:
                cand = raw if raw.is_absolute() else (out_dir.parent.parent / raw)
                if not cand.is_file():
                    cand = out_dir / c
            else:
                cand = out_dir / (c if c.endswith(".mp4") else f"{c}.mp4")
            clips.append(cand.resolve())
        missing = [str(p) for p in clips if not p.is_file()]
        if missing:
            raise FileNotFoundError(f"Missing requested MP4 clips: {missing}")
        return clips

    candidates = [
        p
        for p in out_dir.iterdir()
        if p.is_file()
        and p.suffix.lower() == ".mp4"
        and not p.name.startswith(("_", "."))
        and not _is_skipped_by_review(p.stem, act_label, reviews)
    ]
    candidates.sort(key=_clip_sort_key)
    if not candidates:
        raise FileNotFoundError(f"No eligible MP4 clips found in {out_dir}")
    return candidates


def build_draft(args: argparse.Namespace) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    project_dir = Path(args.project_dir) if args.project_dir else (repo_root / "projects" / args.slug)
    manifest_path = project_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest.json not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    act_num = int(re.sub(r"[^0-9]", "", args.act) or "1")
    act_label = f"E{act_num:02d}"
    out_dir = project_dir / "out" / act_label
    if not out_dir.is_dir():
        raise FileNotFoundError(f"Episode output directory not found: {out_dir}")

    draft_root = Path(args.draft_root) if args.draft_root else default_draft_root()
    if not draft_root.is_dir():
        raise FileNotFoundError(f"Jianying draft root does not exist: {draft_root}")

    body_clips = collect_body_clips(out_dir, manifest, act_label, args.clips)
    title = str((manifest.get("project") or {}).get("title") or args.slug)
    draft_name = args.draft_name or f"{title}_{act_label}粗剪"

    draft_folder = DraftFolder(str(draft_root))
    script = draft_folder.create_draft(
        draft_name,
        width=args.width,
        height=args.height,
        fps=args.fps,
        maintrack_adsorb=False,
        allow_replace=True,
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

    for clip_path in body_clips:
        mat = VideoMaterial(str(clip_path.resolve()))
        if mat.duration <= 0:
            raise ValueError(f"Invalid clip duration for {clip_path.name}: {mat.duration}")
        seg = VideoSegment(mat, target_timerange=Timerange(cursor, mat.duration), volume=1.0)
        script.add_segment(seg, "main_video")
        timeline_rows.append(
            (
                clip_path.stem,
                clip_path.name,
                f"0.000s -> {fmt_sec(mat.duration)}",
                f"{fmt_sec(cursor)} -> {fmt_sec(cursor + mat.duration)}",
                fmt_sec(mat.duration),
            )
        )
        cursor += mat.duration

    if args.ending_text:
        end_gap_us = int(round(args.end_gap * 1_000_000))
        if end_gap_us > 0:
            timeline_rows.append(("BLACK_GAP_END", "(black)", "-", f"{fmt_sec(cursor)} -> {fmt_sec(cursor + end_gap_us)}", fmt_sec(end_gap_us)))
            cursor += end_gap_us
        end_dur_us = int(round(args.ending_dur * 1_000_000))
        color_map = {"white": (1.0, 1.0, 1.0), "red": (0.92, 0.16, 0.16)}
        main_color = color_map.get(args.ending_color.lower(), (1.0, 1.0, 1.0))
        main_y = 0.14 if args.ending_subtext else 0.0
        ending_seg = TextSegment(
            args.ending_text,
            Timerange(cursor, end_dur_us),
            style=TextStyle(size=args.ending_size, color=main_color, align=1, letter_spacing=4),
            clip_settings=ClipSettings(transform_y=main_y),
        )
        script.add_segment(ending_seg, "ending_card")
        timeline_rows.append(("ENDING_CARD", f"Text({args.ending_color}): {args.ending_text}", "-", f"{fmt_sec(cursor)} -> {fmt_sec(cursor + end_dur_us)}", fmt_sec(end_dur_us)))

        if args.ending_subtext:
            sub_delay_us = int(round(args.ending_sub_delay * 1_000_000))
            sub_start = cursor + sub_delay_us
            sub_dur_us = max(500_000, end_dur_us - sub_delay_us)
            sub_seg = TextSegment(
                args.ending_subtext,
                Timerange(sub_start, sub_dur_us),
                style=TextStyle(size=args.ending_sub_size, color=(1.0, 1.0, 1.0), align=1, letter_spacing=6),
                clip_settings=ClipSettings(transform_y=-0.16),
            )
            script.add_segment(sub_seg, "ending_card_sub")
            timeline_rows.append(("ENDING_CARD_SUB", f"Text(white): {args.ending_subtext}", "-", f"{fmt_sec(sub_start)} -> {fmt_sec(sub_start + sub_dur_us)}", fmt_sec(sub_dur_us)))
        cursor += end_dur_us

    if args.bgm_file:
        bgm_path = Path(args.bgm_file)
        if not bgm_path.is_absolute():
            bgm_path = (project_dir / bgm_path).resolve()
        if not bgm_path.is_file():
            raise FileNotFoundError(f"BGM file not found: {bgm_path}")
        bgm_mat = AudioMaterial(str(bgm_path))
        bgm_dur = min(cursor, max(1, int(bgm_mat.duration)))
        if bgm_dur > 0:
            bgm_seg = AudioSegment(bgm_mat, target_timerange=Timerange(0, bgm_dur), volume=float(args.bgm_volume))
            script.add_segment(bgm_seg, "bgm")
            timeline_rows.append(("BGM", bgm_path.name, f"0.000s -> {fmt_sec(bgm_dur)}", f"0.000s -> {fmt_sec(bgm_dur)}", fmt_sec(bgm_dur)))

    if args.srt_file:
        srt_path = Path(args.srt_file)
        if not srt_path.is_absolute():
            srt_path = (project_dir / srt_path).resolve()
        if srt_path.is_file() and srt_path.read_text(encoding="utf-8", errors="replace").strip():
            script.import_srt(
                str(srt_path),
                "subtitles",
                text_style=TextStyle(size=7.0, color=(1.0, 1.0, 1.0), align=1),
                clip_settings=ClipSettings(transform_y=-0.78),
            )
            timeline_rows.append(("SUBTITLES", srt_path.name, "-", f"0.000s -> {fmt_sec(cursor)}", "-"))

    script.save()
    print(f"Draft saved to: {draft_root / draft_name}")
    print(f"Canvas: {args.width}x{args.height} @ {args.fps}fps | Total duration: {fmt_sec(cursor)}")
    for row in timeline_rows:
        print(f"  {row[0]:<18} {row[1]:<22} {row[2]:<22} {row[3]:<22} {row[4]}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build editable Jianying Pro rough-cut draft from manifest + out/EXX")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--act", default="01")
    parser.add_argument("--project-dir", default=None)
    parser.add_argument("--draft-root", default=None)
    parser.add_argument("--draft-name", default=None)
    parser.add_argument("--clips", nargs="+", default=None, help="explicit clip IDs or project-relative paths in order; default scans out/EXX skipping reshoot")
    parser.add_argument("--bgm-file", default=None, help="optional local free audio file for bgm track")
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
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fps", type=int, default=24)
    return parser.parse_args()


if __name__ == "__main__":
    build_draft(parse_args())
