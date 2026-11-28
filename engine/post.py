from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


SRT_TIME_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
)


def _require_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("未检测到 ffmpeg，无法执行本地电影后制命令。")
    return ffmpeg


def _to_seconds(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_srt_midpoints(srt_path: Path) -> list[dict[str, Any]]:
    """Parse an SRT file and return cue start, end, midpoint (sec), and text."""
    text = srt_path.read_text(encoding="utf-8")
    blocks = re.split(r"\r?\n\s*\r?\n", text.strip())
    cues: list[dict[str, Any]] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            continue
        match = None
        time_idx = -1
        for idx, line in enumerate(lines):
            m = SRT_TIME_RE.search(line)
            if m:
                match = m
                time_idx = idx
                break
        if not match:
            continue
        start = _to_seconds(*match.groups()[:4])
        end = _to_seconds(*match.groups()[4:])
        cue_text = " ".join(lines[time_idx + 1 :]).strip()
        cues.append(
            {
                "start": round(start, 3),
                "end": round(end, 3),
                "midpoint": round((start + end) / 2.0, 3),
                "text": cue_text,
            }
        )
    return cues


def render_title_card(
    output_path: Path,
    title: str,
    lines: list[str] | None = None,
    *,
    duration: float = 4.4,
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    font: str = "Noto Serif CJK SC",
    fade_in: float = 0.9,
    fade_out: float = 1.0,
    check_image_path: Path | None = None,
) -> dict[str, Any]:
    """Render a centered cinema black title card MP4 with clean silent stereo AAC audio."""
    ffmpeg = _require_ffmpeg()
    if duration <= 0.4:
        raise ValueError("duration must be > 0.4s")
    clean_lines = [line.strip() for line in (lines or []) if line.strip()]
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        title_file = tmp / "title.txt"
        title_file.write_text(title.strip(), encoding="utf-8")
        font_option = f"font='{font}'"
        if os.name == "nt" and font == "Noto Serif CJK SC":
            # Standalone Windows FFmpeg often has no fontconfig database. Pass a
            # real Chinese typeface without putting a drive letter in the filter.
            fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
            for name in ("NotoSerifCJKsc-Regular.otf", "NotoSerifSC-VF.ttf", "simsun.ttc", "msyh.ttc"):
                source = fonts / name
                if source.is_file():
                    local = tmp / ("face" + source.suffix)
                    shutil.copyfile(source, local)
                    font_option = f"fontfile={local.name}"
                    break

        line_w = max(100, min(220, int(width * 0.11)))
        line_x = (width - line_w) // 2
        title_size = max(36, int(height * 0.089))
        sub_size = max(18, int(height * 0.0375))
        title_y = int(height * 0.33)
        rule_y = int(height * 0.475)
        first_line_y = int(height * 0.525)
        line_gap = int(height * 0.069)

        filters: list[str] = [
            f"drawbox=x={line_x}:y={rule_y}:w={line_w}:h=1:color=0xE8E0D2@0.42:t=fill",
            (
                f"drawtext={font_option}:textfile={title_file.name}:expansion=none:"
                f"fontcolor=0xF5EFE6:fontsize={title_size}:x=(w-text_w)/2:y={title_y}"
            ),
        ]
        for idx, body_line in enumerate(clean_lines):
            lf = tmp / f"line_{idx}.txt"
            lf.write_text(body_line, encoding="utf-8")
            color = "0xE8E2D8" if idx == 0 else "0xD8D0C4"
            y = first_line_y + idx * line_gap
            filters.append(
                f"drawtext={font_option}:textfile={lf.name}:expansion=none:"
                f"fontcolor={color}:fontsize={sub_size}:x=(w-text_w)/2:y={y}"
            )
        fi = min(fade_in, duration * 0.4)
        fo = min(fade_out, duration * 0.4)
        fo_start = max(0.0, duration - fo)
        filters.append(f"fade=t=in:st=0.0:d={fi:.2f},fade=t=out:st={fo_start:.2f}:d={fo:.2f}")

        cmd = [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x060607:s={width}x{height}:r={fps}:d={duration:.2f}",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=48000:cl=stereo:d={duration:.2f}",
            "-vf",
            ",".join(filters),
            "-t",
            f"{duration:.2f}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(output_path.resolve()),
        ]
        proc = subprocess.run(cmd, cwd=tmp, capture_output=True, encoding="utf-8", errors="replace", check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg title-card failed: {proc.stderr[-600:]}")

        check_file: str | None = None
        if check_image_path is not None:
            check_image_path.parent.mkdir(parents=True, exist_ok=True)
            mid = round(duration / 2.0, 2)
            proc2 = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-ss",
                    str(mid),
                    "-i",
                    str(output_path),
                    "-frames:v",
                    "1",
                    "-update",
                    "1",
                    str(check_image_path),
                ],
                capture_output=True,
                encoding="utf-8", errors="replace",
                check=False,
            )
            if proc2.returncode != 0:
                raise RuntimeError(f"ffmpeg title check frame failed: {proc2.stderr[-400:]}")
            check_file = str(check_image_path)

    return {
        "status": "ok",
        "file": str(output_path),
        "check_image": check_file,
        "duration_sec": duration,
        "size": f"{width}x{height}",
        "fps": fps,
        "font": font,
    }


def render_subs_check_sheet(
    video_path: Path,
    output_path: Path,
    *,
    srt_path: Path | None = None,
    timestamps: list[float] | None = None,
    cols: int = 3,
    tile_width: int = 426,
    tile_height: int = 240,
    max_tiles: int = 24,
) -> dict[str, Any]:
    """Extract subtitle-midpoint frames from a composed video and tile them into a QA contact sheet."""
    ffmpeg = _require_ffmpeg()
    if not video_path.is_file():
        raise FileNotFoundError(f"Video not found: {video_path}")

    sampled: list[float] = []
    if srt_path is not None:
        cues = parse_srt_midpoints(srt_path)
        sampled.extend(c["midpoint"] for c in cues)
    if timestamps:
        sampled.extend(float(t) for t in timestamps)
    sampled = sorted({round(t, 2) for t in sampled if t >= 0})[:max_tiles]
    if not sampled:
        raise ValueError("No valid timestamps or SRT cues found for subtitle check sheet")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cols = max(1, min(cols, len(sampled)))
    rows = math.ceil(len(sampled) / cols)
    total_slots = rows * cols

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        tile_paths: list[Path] = []
        for idx, ts in enumerate(sampled):
            tile = tmp / f"tile_{idx:03d}.png"
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-ss",
                    f"{ts:.3f}",
                    "-i",
                    str(video_path),
                    "-frames:v",
                    "1",
                    "-update",
                    "1",
                    "-vf",
                    f"scale={tile_width}:{tile_height}:force_original_aspect_ratio=decrease,"
                    f"pad={tile_width}:{tile_height}:(ow-iw)/2:(oh-ih)/2:color=0x0b0c10",
                    str(tile),
                ],
                capture_output=True,
                encoding="utf-8", errors="replace",
                check=False,
            )
            if proc.returncode != 0 or not tile.is_file():
                raise RuntimeError(f"ffmpeg frame extract failed at {ts}s: {proc.stderr[-400:]}")
            tile_paths.append(tile)

        if total_slots == 1:
            shutil.copyfile(tile_paths[0], output_path)
        else:
            inputs: list[str] = []
            for p in tile_paths:
                inputs.extend(["-i", str(p)])
            pad_count = total_slots - len(tile_paths)
            for _ in range(pad_count):
                inputs.extend(["-f", "lavfi", "-i", f"color=c=0x0b0c10:s={tile_width}x{tile_height}:d=0.1"])

            layouts = [f"{(i % cols) * tile_width}_{(i // cols) * tile_height}" for i in range(total_slots)]
            stream_refs = "".join(f"[{i}:v]" for i in range(total_slots))
            fc = f"{stream_refs}xstack=inputs={total_slots}:layout={'|'.join(layouts)}[out]"
            proc = subprocess.run(
                [ffmpeg, "-y", *inputs, "-filter_complex", fc, "-map", "[out]", "-frames:v", "1", "-update", "1", str(output_path)],
                capture_output=True,
                encoding="utf-8", errors="replace",
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"ffmpeg xstack failed: {proc.stderr[-500:]}")

    return {
        "status": "ok",
        "file": str(output_path),
        "frames": len(sampled),
        "grid": f"{cols}x{rows}",
        "timestamps": sampled,
    }
