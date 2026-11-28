"""Prepare bounded, timestamped visual and audio/subtitle evidence from uploaded reference films."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .manifest import ManifestError, atomic_write_json


MAX_FRAMES = 36
MAX_EVIDENCE_FRAMES = 48
MAX_SHOTS = 40
FRAMES_PER_SHEET = 6
MIN_SHOT_SEC = 0.4
LONG_SHOT_SEC = 6.0
MEDIA_INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm"]

_PTS_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")
_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):([\d.]+)")
_VIDEO_STREAM_RE = re.compile(r"Stream #\d+:\d+.*Video:.*?,\s*(\d{2,5})x(\d{2,5})\b")
_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*fps\b")
_AUDIO_STREAM_RE = re.compile(r"Stream #\d+:\d+.*Audio:")
_TEXT_SUB_STREAM_RE = re.compile(r"Stream #\d+:\d+.*Subtitle:\s*(?:subrip|srt|ass|ssa|mov_text|webvtt|text)", re.I)
_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9]+(?:\.[0-9]+)?)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9]+(?:\.[0-9]+)?)\s*\|\s*silence_duration:\s*([0-9]+(?:\.[0-9]+)?)")
_SRT_TIME_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)


def _ffmpeg(binary: str, args: list[str], timeout: int = 30, *, capture_stdout: bool = False) -> tuple[str, str]:
    try:
        result = subprocess.run(
            [binary, "-nostdin", "-hide_banner", *args],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise ManifestError("原片读取超时，请确认视频能在本机正常播放后重试。") from exc
    stderr = result.stderr.decode("utf-8", errors="replace")
    stdout = result.stdout.decode("utf-8", errors="replace") if capture_stdout else ""
    if result.returncode:
        raise ManifestError("无法解码这部原片，请检查视频是否完整，或重新导出为 MP4。")
    return stdout, stderr


def _ffmpeg_stderr(binary: str, args: list[str], timeout: int = 30) -> str:
    _, stderr = _ffmpeg(binary, args, timeout=timeout)
    return stderr


def _sample_times(duration: float) -> list[float]:
    count = min(MAX_FRAMES, max(1, math.ceil(duration / 2)))
    if count == 1:
        return [0.0]
    last = max(0.0, duration - min(0.5, duration / 4))
    return [round(last * i / (count - 1), 3) for i in range(count)]


def _probe_video(ffmpeg: str, source: Path) -> dict[str, Any]:
    # Decode one video frame so an audio-only or damaged file never reaches analysis.
    info = _ffmpeg_stderr(
        ffmpeg,
        [*MEDIA_INPUT, "-i", str(source), "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"],
    )
    match = _DURATION_RE.search(info)
    if not match:
        raise ManifestError("原片没有可读取的时长，请导出带时长的 MP4 后重试。")
    hours, minutes, seconds = map(float, match.groups())
    duration = hours * 3600 + minutes * 60 + seconds
    if not math.isfinite(duration) or duration <= 0:
        raise ManifestError("原片时长无效，请检查视频后重试。")
    res_match = _VIDEO_STREAM_RE.search(info)
    fps_match = _FPS_RE.search(info)
    width = int(res_match.group(1)) if res_match else 0
    height = int(res_match.group(2)) if res_match else 0
    fps = float(fps_match.group(1)) if fps_match else 0.0
    return {
        "duration_sec": round(duration, 3),
        "width": width,
        "height": height,
        "fps": round(fps, 3) if fps else None,
        "has_audio": bool(_AUDIO_STREAM_RE.search(info)),
        "has_text_subtitle": bool(_TEXT_SUB_STREAM_RE.search(info)),
    }


def _detect_scene_cuts(ffmpeg: str, source: Path, threshold: float, timeout: int = 60) -> list[float]:
    try:
        stderr = _ffmpeg_stderr(
            ffmpeg,
            [
                "-loglevel", "info", *MEDIA_INPUT, "-i", str(source),
                "-map", "0:v:0", "-vf", f"select='eq(n,0)+gt(scene,{threshold:.2f})',showinfo",
                "-f", "null", "-",
            ],
            timeout=timeout,
        )
    except ManifestError:
        return []
    raw = [round(float(val), 3) for val in _PTS_RE.findall(stderr)]
    cleaned: list[float] = []
    for ts in sorted(raw):
        if ts < 0:
            continue
        if not cleaned or ts - cleaned[-1] >= MIN_SHOT_SEC:
            cleaned.append(ts)
    return cleaned


def _build_shot_boundaries(ffmpeg: str, source: Path, duration: float) -> tuple[str, list[tuple[float, float]]]:
    mode = "scene-cut"
    cuts = _detect_scene_cuts(ffmpeg, source, 0.32)
    if duration > 8.0 and len(cuts) < 3:
        softer = _detect_scene_cuts(ffmpeg, source, 0.18)
        if len(softer) > len(cuts):
            cuts = softer
            mode = "scene-cut-sensitive"
    if len(cuts) < 2 and duration > 3.0:
        step = max(2.5, duration / min(MAX_SHOTS, max(2, math.ceil(duration / 2.5))))
        count = max(2, min(MAX_SHOTS, math.ceil(duration / step)))
        cuts = [round(duration * i / count, 3) for i in range(count)]
        mode = "uniform-segment"
    if not cuts:
        cuts = [0.0]
        mode = "single-shot"
    elif cuts[0] > MIN_SHOT_SEC:
        cuts.insert(0, 0.0)
    else:
        cuts[0] = 0.0

    # Collapse overly dense cut lists into bounded, evenly distributed shots.
    if len(cuts) > MAX_SHOTS:
        indices = sorted({round(i * (len(cuts) - 1) / (MAX_SHOTS - 1)) for i in range(MAX_SHOTS)})
        cuts = [cuts[i] for i in indices]
        mode += "-bounded"

    boundaries: list[tuple[float, float]] = []
    for idx, start in enumerate(cuts):
        end = cuts[idx + 1] if idx + 1 < len(cuts) else duration
        end = max(start, min(duration, end))
        if boundaries and end - start < 0.15:
            prev_start, _ = boundaries[-1]
            boundaries[-1] = (prev_start, end)
        else:
            boundaries.append((round(start, 3), round(end, 3)))
    if not boundaries:
        boundaries = [(0.0, round(duration, 3))]
    return mode, boundaries


def parse_srt_text(raw: str) -> list[dict[str, Any]]:
    """Parse SRT/VTT cue blocks into timestamped records."""
    if not raw or not raw.strip():
        return []
    blocks = re.split(r"\r?\n\s*\r?\n", raw.strip().lstrip("\ufeff"))
    cues: list[dict[str, Any]] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        time_idx = next((i for i, line in enumerate(lines) if _SRT_TIME_RE.search(line)), -1)
        if time_idx < 0:
            continue
        match = _SRT_TIME_RE.search(lines[time_idx])
        if not match:
            continue
        h1, m1, s1, ms1, h2, m2, s2, ms2 = match.groups()
        start = int(h1) * 3600 + int(m1) * 60 + int(s1) + int(ms1.ljust(3, "0")) / 1000.0
        end = int(h2) * 3600 + int(m2) * 60 + int(s2) + int(ms2.ljust(3, "0")) / 1000.0
        text = " ".join(re.sub(r"<[^>]+>", "", line) for line in lines[time_idx + 1:]).strip()
        if text:
            cues.append({"start_sec": round(start, 3), "end_sec": round(max(start, end), 3), "text": text})
    return cues


def _extract_embedded_subtitles(ffmpeg: str, source: Path) -> list[dict[str, Any]]:
    try:
        stdout, _ = _ffmpeg(
            ffmpeg,
            ["-loglevel", "error", *MEDIA_INPUT, "-i", str(source), "-map", "0:s:0", "-f", "srt", "-"],
            timeout=25,
            capture_stdout=True,
        )
    except ManifestError:
        return []
    return parse_srt_text(stdout)


def _detect_audio_rhythm(ffmpeg: str, source: Path, duration: float) -> dict[str, Any]:
    try:
        stderr = _ffmpeg_stderr(
            ffmpeg,
            [
                "-loglevel", "info", *MEDIA_INPUT, "-i", str(source),
                "-map", "0:a:0", "-af", "silencedetect=n=-32dB:d=0.45", "-f", "null", "-",
            ],
            timeout=40,
        )
    except ManifestError:
        return {"has_audio": False, "silence_gaps": [], "active_segments": []}

    silences: list[dict[str, float]] = []
    open_start: float | None = None
    for line in stderr.splitlines():
        m_start = _SILENCE_START_RE.search(line)
        if m_start:
            open_start = float(m_start.group(1))
            continue
        m_end = _SILENCE_END_RE.search(line)
        if m_end:
            end_ts = float(m_end.group(1))
            dur = float(m_end.group(2))
            start_ts = open_start if open_start is not None else max(0.0, end_ts - dur)
            silences.append({
                "start_sec": round(start_ts, 2),
                "end_sec": round(min(duration, end_ts), 2),
                "duration_sec": round(dur, 2),
            })
            open_start = None
    if open_start is not None and open_start < duration:
        silences.append({
            "start_sec": round(open_start, 2),
            "end_sec": round(duration, 2),
            "duration_sec": round(max(0.0, duration - open_start), 2),
        })

    active: list[dict[str, float]] = []
    cursor = 0.0
    for gap in silences:
        if gap["start_sec"] - cursor >= 0.2:
            active.append({"start_sec": round(cursor, 2), "end_sec": round(gap["start_sec"], 2)})
        cursor = max(cursor, gap["end_sec"])
    if duration - cursor >= 0.2:
        active.append({"start_sec": round(cursor, 2), "end_sec": round(duration, 2)})

    return {
        "has_audio": True,
        "silence_gaps": silences[:30],
        "active_segments": active[:30],
    }


def _try_local_asr(ffmpeg: str, source: Path) -> tuple[str, list[dict[str, Any]]]:
    """Optional zero-config detection for local Whisper CLI. Never blocks or raises."""
    whisper_bin = shutil.which("whisper") or shutil.which("whisper-cli")
    if not whisper_bin:
        return "none", []
    exe_name = Path(whisper_bin).name.lower()
    with tempfile.TemporaryDirectory(prefix="nb-asr-") as tmp:
        tmp_dir = Path(tmp)
        wav = tmp_dir / "audio.wav"
        try:
            _ffmpeg(
                ffmpeg,
                ["-loglevel", "error", *MEDIA_INPUT, "-i", str(source), "-map", "0:a:0",
                 "-ac", "1", "-ar", "16000", "-f", "wav", str(wav)],
                timeout=30,
            )
            if not wav.is_file() or not wav.stat().st_size:
                return "none", []
            if "whisper-cli" in exe_name:
                # whisper.cpp CLI requires an explicit model path; skip unless configured via env.
                model_path = os.environ.get("WHISPER_MODEL_PATH", "").strip()
                if not model_path or not Path(model_path).is_file():
                    return "none", []
                out_prefix = tmp_dir / "out"
                proc = subprocess.run(
                    [whisper_bin, "-m", model_path, "-f", str(wav), "-osrt", "-of", str(out_prefix)],
                    capture_output=True, stdin=subprocess.DEVNULL, timeout=90,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                srt_file = tmp_dir / "out.srt"
            else:
                proc = subprocess.run(
                    [whisper_bin, str(wav), "--output_format", "srt", "--output_dir", str(tmp_dir), "--fp16", "False"],
                    capture_output=True, stdin=subprocess.DEVNULL, timeout=90,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                srt_file = tmp_dir / "audio.srt"
            if proc.returncode == 0 and srt_file.is_file():
                cues = parse_srt_text(srt_file.read_text(encoding="utf-8", errors="replace"))
                if cues:
                    return "local_asr", cues
        except (OSError, subprocess.SubprocessError, ManifestError):
            return "none", []
    return "none", []


def _format_ts(sec: float) -> str:
    total = max(0.0, float(sec))
    minutes = int(total // 60)
    rem = total - minutes * 60
    return f"{minutes:02d}:{rem:05.2f}"


def _extract_single_frame(ffmpeg: str, source: Path, moment: float, dest: Path, *, max_side: int = 768) -> bool:
    vf = f"scale='if(gte(iw,ih),min({max_side},iw),-2)':'if(gte(iw,ih),-2,min({max_side},ih))',setsar=1"
    _ffmpeg(
        ffmpeg,
        [
            "-loglevel", "error", "-ss", f"{max(0.0, moment):.3f}", *MEDIA_INPUT,
            "-i", str(source), "-map", "0:v:0", "-frames:v", "1",
            "-vf", vf, "-q:v", "3", "-update", "1", str(dest),
        ],
    )
    return dest.is_file() and dest.stat().st_size > 0


def _tile_frames(ffmpeg: str, frame_paths: list[Path], sheets_dir: Path) -> list[Path]:
    sheets_dir.mkdir(parents=True, exist_ok=True)
    for old in sheets_dir.glob("sheet_*.jpg"):
        old.unlink()
    if not frame_paths:
        return []
    with tempfile.TemporaryDirectory(prefix="sheet-stage-", dir=sheets_dir) as stage:
        stage_dir = Path(stage)
        for idx, src in enumerate(frame_paths):
            norm = stage_dir / f"tile_{idx:03d}.jpg"
            _ffmpeg(
                ffmpeg,
                [
                    "-loglevel", "error", "-y", "-i", str(src),
                    "-vf", "scale=512:384:force_original_aspect_ratio=decrease,"
                           "pad=512:384:(ow-iw)/2:(oh-ih)/2,setsar=1",
                    "-q:v", "3", "-frames:v", "1", str(norm),
                ],
            )
        _ffmpeg(
            ffmpeg,
            [
                "-loglevel", "error", "-y", "-framerate", "1", "-start_number", "0",
                "-i", str(stage_dir / "tile_%03d.jpg"),
                "-vf", "tile=2x3:padding=6", "-q:v", "3", "-start_number", "1",
                str(sheets_dir / "sheet_%02d.jpg"),
            ],
        )
    sheets = [sheets_dir / f"sheet_{i + 1:02d}.jpg" for i in range(math.ceil(len(frame_paths) / FRAMES_PER_SHEET))]
    if any(not p.is_file() or not p.stat().st_size for p in sheets):
        raise ManifestError("原片画面未能完整拼接，请重试。")
    return sheets


def _cues_for_range(cues: list[dict[str, Any]], start: float, end: float) -> str:
    hits = [cue["text"] for cue in cues if cue["end_sec"] >= start and cue["start_sec"] <= end]
    return " / ".join(hits)


def prepare_reference_evidence(
    source: Path,
    output_dir: Path,
    *,
    project_root: Path | None = None,
    transcript_text: str = "",
    srt_text: str = "",
    focus_note: str = "",
    enable_local_asr: bool = True,
) -> dict[str, Any]:
    """Extract scene-cut shots, high-res frames, contact sheets, and layered audio/subtitle cues."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ManifestError("暗房缺少抽取原片画面的 FFmpeg，请让 Agent 安装后重试。")
    source = source.resolve(strict=True)
    probe = _probe_video(ffmpeg, source)
    duration = probe["duration_sec"]

    cut_mode, boundaries = _build_shot_boundaries(ffmpeg, source, duration)
    output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = output_dir / "frames"
    sheets_dir = output_dir / "sheets"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old in frames_dir.glob("S*.jpg"):
        old.unlink()

    # Layered audio / subtitle evidence.
    audio_rhythm = _detect_audio_rhythm(ffmpeg, source, duration) if probe["has_audio"] else {
        "has_audio": False, "silence_gaps": [], "active_segments": []
    }
    cues: list[dict[str, Any]] = []
    transcript_source = "none"
    raw_transcript = transcript_text.strip()
    if srt_text.strip():
        parsed = parse_srt_text(srt_text)
        if parsed:
            cues = parsed
            transcript_source = "user_srt"
        else:
            raw_transcript = (srt_text.strip() + ("\n" + raw_transcript if raw_transcript else "")).strip()
    if not cues and raw_transcript:
        parsed_inline = parse_srt_text(raw_transcript)
        if parsed_inline:
            cues = parsed_inline
            transcript_source = "user_srt"
        else:
            transcript_source = "user_transcript"
    if not cues and transcript_source == "none" and probe["has_text_subtitle"]:
        embedded = _extract_embedded_subtitles(ffmpeg, source)
        if embedded:
            cues = embedded
            transcript_source = "embedded_subtitle"
    if not cues and transcript_source == "none" and probe["has_audio"] and enable_local_asr:
        asr_source, asr_cues = _try_local_asr(ffmpeg, source)
        if asr_cues:
            cues = asr_cues
            transcript_source = asr_source

    def _rel(path: Path) -> str:
        if project_root is not None:
            try:
                return path.resolve().relative_to(project_root.resolve()).as_posix()
            except ValueError:
                pass
        return path.relative_to(output_dir).as_posix()

    # Budget extra mid/end frames for long shots while respecting MAX_EVIDENCE_FRAMES.
    extra_budget = max(0, MAX_EVIDENCE_FRAMES - len(boundaries))
    shots: list[dict[str, Any]] = []
    tile_entries: list[tuple[Path, str]] = []

    for idx, (start, end) in enumerate(boundaries, start=1):
        shot_id = f"S{idx:02d}"
        seg_dur = round(max(0.0, end - start), 2)
        rep_time = min(max(0.0, duration - 0.05), start + min(0.8, seg_dur * 0.25))
        rep_path = frames_dir / f"{shot_id}.jpg"
        if not _extract_single_frame(ffmpeg, source, rep_time, rep_path):
            continue
        extra_frames: list[dict[str, Any]] = []
        tile_entries.append((rep_path, f"{shot_id} 主帧({_format_ts(rep_time)})"))

        if seg_dur >= LONG_SHOT_SEC and extra_budget > 0:
            mid_time = round(start + seg_dur * 0.55, 3)
            mid_path = frames_dir / f"{shot_id}_mid.jpg"
            if _extract_single_frame(ffmpeg, source, mid_time, mid_path):
                extra_frames.append({"slot": "mid", "timestamp_sec": mid_time, "file": _rel(mid_path)})
                tile_entries.append((mid_path, f"{shot_id} 中帧({_format_ts(mid_time)})"))
                extra_budget -= 1
        if seg_dur >= LONG_SHOT_SEC * 1.4 and extra_budget > 0:
            end_time = min(max(0.0, duration - 0.05), round(end - min(0.6, seg_dur * 0.12), 3))
            end_path = frames_dir / f"{shot_id}_end.jpg"
            if _extract_single_frame(ffmpeg, source, end_time, end_path):
                extra_frames.append({"slot": "end", "timestamp_sec": end_time, "file": _rel(end_path)})
                tile_entries.append((end_path, f"{shot_id} 尾帧({_format_ts(end_time)})"))
                extra_budget -= 1

        shots.append({
            "shot_id": shot_id,
            "start_sec": round(start, 2),
            "end_sec": round(end, 2),
            "duration_sec": seg_dur,
            "rep_timestamp_sec": round(rep_time, 2),
            "frame_file": _rel(rep_path),
            "extra_frames": extra_frames,
            "cue_text": _cues_for_range(cues, start, end),
        })

    if not shots:
        raise ManifestError("没有从原片读到有效画面，请重新上传视频。")

    sheet_paths = _tile_frames(ffmpeg, [entry[0] for entry in tile_entries], sheets_dir)
    durations = [shot["duration_sec"] for shot in shots if shot["duration_sec"] > 0]
    first_10s = sum(1 for shot in shots if shot["start_sec"] < 10.0)
    editing_stats = {
        "shot_count": len(shots),
        "duration_sec": round(duration, 2),
        "avg_shot_sec": round(sum(durations) / len(durations), 2) if durations else round(duration, 2),
        "fastest_shot_sec": round(min(durations), 2) if durations else round(duration, 2),
        "longest_shot_sec": round(max(durations), 2) if durations else round(duration, 2),
        "first_10s_shot_count": first_10s,
    }

    sheet_notes: list[str] = [
        f"原片时长约 {duration:.2f} 秒，分辨率 {probe['width']}x{probe['height']}，检测模式：{cut_mode}，共划分 {len(shots)} 个镜头（S01–S{len(shots):02d}）。",
        "以下接触表每页 2 列 × 3 行（按行从左至右、从上到下排列），末页空白格忽略：",
    ]
    for page in range(len(sheet_paths)):
        chunk = tile_entries[page * FRAMES_PER_SHEET:(page + 1) * FRAMES_PER_SHEET]
        sheet_notes.append(f"- 第 {page + 1} 张接触表：" + "、".join(label for _, label in chunk))

    source_labels = {
        "user_srt": "已提供创作者上传/粘贴的带时间码 SRT 字幕（可直接作为对白证据）。",
        "user_transcript": "已提供创作者补充的原片逐字稿（无精确秒位，请结合画面匹配）。",
        "embedded_subtitle": "已自动提取视频内嵌文本字幕轨（可直接作为对白证据）。",
        "local_asr": "已通过本机语音转写提取带时间码逐字稿（允许少量同音误差，请结合画面校验）。",
        "none": "未获取到语音逐字稿；仅可将画面中清晰可读的硬字幕作为文字证据，严禁编造未听见的对白、声线、音效或配乐。",
    }
    sheet_notes.append("声音与字幕证据边界：" + source_labels[transcript_source])
    if audio_rhythm["has_audio"]:
        sheet_notes.append(
            f"音轨节拍检测：含音轨，检出 {len(audio_rhythm['active_segments'])} 段有声区间、"
            f"{len(audio_rhythm['silence_gaps'])} 处静音停顿（>=0.45s）。"
        )
    else:
        sheet_notes.append("音轨节拍检测：原片无音轨或未检出有效音频流。")
    if raw_transcript and transcript_source == "user_transcript":
        sheet_notes.append("创作者补充原片逐字稿：\n" + raw_transcript[:4000])
    if focus_note.strip():
        sheet_notes.append("创作者指定拆解侧重点：" + focus_note.strip()[:1000])

    evidence = {
        "schema_version": "2.0",
        "source_file": _rel(source) if project_root else source.name,
        "probe": probe,
        "cut_mode": cut_mode,
        "editing_stats": editing_stats,
        "transcript_source": transcript_source,
        "transcript_text": raw_transcript[:8000] if raw_transcript else "",
        "subtitle_cues": cues[:200],
        "audio_rhythm": audio_rhythm,
        "focus_note": focus_note.strip()[:1000],
        "shots": shots,
        "contact_sheets": [_rel(p) for p in sheet_paths],
        "evidence_prompt": "\n".join(sheet_notes),
    }
    atomic_write_json(output_dir / "evidence.json", evidence)
    return {
        "evidence": evidence,
        "sheet_paths": sheet_paths,
        "evidence_file": _rel(output_dir / "evidence.json"),
    }


def prepare_analysis_material(source: Path, task_dir: Path) -> tuple[list[Path], str]:
    """Legacy compatibility helper returning bounded timestamped contact sheets and prompt text."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ManifestError("暗房缺少抽取原片画面的 FFmpeg，请让 Agent 安装后重试。")
    source = source.resolve(strict=True)
    probe = _probe_video(ffmpeg, source)
    duration = probe["duration_sec"]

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
