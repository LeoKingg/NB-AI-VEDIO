"""Prepare bounded, timestamped visual evidence from the exact uploaded movie."""
from __future__ import annotations

import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .manifest import ManifestError


MAX_FRAMES = 36
FRAMES_PER_SHEET = 6
MEDIA_INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm"]


def _ffmpeg(binary: str, args: list[str], timeout: int = 30) -> str:
    try:
        result = subprocess.run(
            [binary, "-nostdin", "-hide_banner", *args],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise ManifestError("原片读取超时，请确认视频能在本机正常播放后重试。") from exc
    if result.returncode:
        raise ManifestError("无法解码这部原片，请检查视频是否完整，或重新导出为 MP4。")
    return result.stderr.decode("utf-8", errors="replace")


def _sample_times(duration: float) -> list[float]:
    count = min(MAX_FRAMES, max(1, math.ceil(duration / 2)))
    if count == 1:
        return [0.0]
    last = max(0.0, duration - min(0.5, duration / 4))
    return [round(last * i / (count - 1), 3) for i in range(count)]


def prepare_analysis_material(source: Path, task_dir: Path) -> tuple[list[Path], str]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ManifestError("暗房缺少抽取原片画面的 FFmpeg，请让 Agent 安装后重试。")
    source = source.resolve(strict=True)
    # The header gives a duration without decoding the entire upload. Decode one
    # video frame as well so an audio-only or damaged file never reaches the model.
    info = _ffmpeg(ffmpeg, [*MEDIA_INPUT, "-i", str(source), "-map", "0:v:0",
                            "-frames:v", "1", "-f", "null", "-"])
    match = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", info)
    if not match:
        raise ManifestError("原片没有可读取的时长，请导出带时长的 MP4 后重试。")
    hours, minutes, seconds = map(float, match.groups())
    duration = hours * 3600 + minutes * 60 + seconds
    if not math.isfinite(duration) or duration <= 0:
        raise ManifestError("原片时长无效，请检查视频后重试。")

    timestamps = []
    with tempfile.TemporaryDirectory(prefix="frames-", dir=task_dir) as temporary:
        frames = Path(temporary)
        for moment in _sample_times(duration):
            frame = frames / f"frame_{len(timestamps):03d}.jpg"
            _ffmpeg(ffmpeg, ["-loglevel", "error", "-ss", f"{moment:.3f}", *MEDIA_INPUT,
                             "-i", str(source), "-map", "0:v:0", "-frames:v", "1",
                             "-vf", "scale=512:384:force_original_aspect_ratio=decrease,"
                                    "pad=512:384:(ow-iw)/2:(oh-ih)/2,setsar=1",
                             "-q:v", "3", "-update", "1", str(frame)])
            if frame.is_file() and frame.stat().st_size:
                timestamps.append(moment)
        if not timestamps:
            raise ManifestError("没有从原片读到有效画面，请重新上传视频。")
        # Tile the numbered sequence in one pass. ffmpeg pads the last sheet.
        _ffmpeg(ffmpeg, ["-loglevel", "error", "-y", "-framerate", "1", "-start_number", "0",
                         "-i", str(frames / "frame_%03d.jpg"), "-vf", "tile=2x3:padding=4",
                         "-q:v", "3", "-start_number", "1", str(task_dir / "sheet_%02d.jpg")])
    sheets = [task_dir / f"sheet_{i + 1:02d}.jpg"
              for i in range(math.ceil(len(timestamps) / FRAMES_PER_SHEET))]
    if any(not p.is_file() or not p.stat().st_size for p in sheets):
        raise ManifestError("原片画面未能完整拼接，请重试。")
    evidence = [f"原片时长约 {duration:.2f} 秒。以下画面按行从左至右、从上到下排列，时间为从片头起算的采样秒数。"]
    for index in range(len(sheets)):
        times = timestamps[index * FRAMES_PER_SHEET:(index + 1) * FRAMES_PER_SHEET]
        evidence.append(f"第 {index + 1} 张接触表：" + "、".join(f"{t:.2f}" for t in times) + " 秒。")
    evidence.append("末页空格忽略。仅收到画面，读得清的字幕可作为文字证据；无法据此听辨对白、声线、音效或配乐。")
    return sheets, "\n".join(evidence)
