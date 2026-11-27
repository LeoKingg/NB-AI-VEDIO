from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .manifest import ManifestError, project_dir


PTS_TIME_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def _clear_old_outputs(output: Path, frames: Path) -> None:
    if frames.exists():
        for old in frames.glob("frame_*.jpg"):
            old.unlink()
    if output.exists():
        for old in output.glob("contact_sheet*.jpg"):
            old.unlink()


def _extract_frames(
    ffmpeg: str,
    video_path: Path,
    frames: Path,
    threshold: float,
    interval: float,
) -> tuple[str, list[float]]:
    frame_pattern = frames / "frame_%04d.jpg"
    timestamps: list[float] = []
    mode = "interval"

    if threshold > 0:
        scene_filter = f"select='eq(n,0)+gt(scene,{threshold:.3f})',showinfo"
        proc = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "info",
                "-y",
                "-i",
                str(video_path),
                "-vf",
                scene_filter,
                "-vsync",
                "vfr",
                str(frame_pattern),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        extracted = sorted(frames.glob("frame_*.jpg"))
        if proc.returncode == 0 and len(extracted) >= 3:
            mode = "scene-cut"
            timestamps = [round(float(m), 2) for m in PTS_TIME_RE.findall(proc.stderr)]
            return mode, timestamps
        # Clean partial frames before falling back to deterministic interval sampling.
        for old in extracted:
            old.unlink()

    step = max(float(interval), 0.1)
    proc = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "info",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            f"fps=1/{step},showinfo",
            str(frame_pattern),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    timestamps = [round(float(m), 2) for m in PTS_TIME_RE.findall(proc.stderr)]
    return mode, timestamps


def _build_contact_sheets(ffmpeg: str, frames: Path, output: Path, count: int) -> list[Path]:
    cols = 4
    per_sheet = 16
    sheets: list[Path] = []
    if count <= per_sheet:
        rows = max(1, math.ceil(count / cols))
        target = output / "contact_sheet.jpg"
        subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(frames / "frame_%04d.jpg"),
                "-vf",
                f"scale=320:-2,tile={cols}x{rows}:padding=6:margin=6",
                "-frames:v",
                "1",
                str(target),
            ],
            check=True,
        )
        return [target]

    total_sheets = math.ceil(count / per_sheet)
    for page in range(total_sheets):
        start_num = page * per_sheet + 1
        remaining = min(per_sheet, count - page * per_sheet)
        rows = max(1, math.ceil(remaining / cols))
        target = output / ("contact_sheet.jpg" if page == 0 else f"contact_sheet_{page + 1}.jpg")
        subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-start_number",
                str(start_num),
                "-i",
                str(frames / "frame_%04d.jpg"),
                "-vf",
                f"scale=320:-2,tile={cols}x{rows}:padding=6:margin=6",
                "-frames:v",
                "1",
                str(target),
            ],
            check=True,
        )
        sheets.append(target)
    return sheets


def intake_reference(
    slug: str,
    video_path: Path,
    threshold: float = 0.35,
    interval: float = 2.0,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {
            "status": "unavailable",
            "message": "ffmpeg is optional and was not found; you can paste a transcript or drop manual screenshots into reference/",
        }
    if not video_path.is_file():
        raise ManifestError(f"Reference video not found: {video_path}")
    root = project_dir(slug, projects_root)
    output = root / "reference" / "contact"
    frames = output / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    _clear_old_outputs(output, frames)

    mode, timestamps = _extract_frames(ffmpeg, video_path, frames, threshold, interval)
    extracted = sorted(frames.glob("frame_*.jpg"))
    if not extracted:
        raise ManifestError("ffmpeg did not extract any frames")

    sheets = _build_contact_sheets(ffmpeg, frames, output, len(extracted))
    step = max(float(interval), 0.1)
    frame_records = []
    for idx, frame in enumerate(extracted):
        sec = timestamps[idx] if idx < len(timestamps) else round(idx * step, 2)
        frame_records.append(
            {
                "index": idx + 1,
                "file": frame.relative_to(root).as_posix(),
                "timestamp_sec": sec,
            }
        )
    meta = {
        "source_video": video_path.name,
        "mode": mode,
        "threshold": threshold,
        "interval": interval,
        "frame_count": len(extracted),
        "contact_sheets": [sheet.relative_to(root).as_posix() for sheet in sheets],
        "frames": frame_records,
    }
    meta_path = output / "frames_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "status": "ok",
        "mode": mode,
        "frames": len(extracted),
        "contact_sheet": sheets[0].relative_to(root).as_posix(),
        "contact_sheets": meta["contact_sheets"],
        "meta_file": meta_path.relative_to(root).as_posix(),
    }
