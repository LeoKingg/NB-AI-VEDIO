"""Zero-dependency visual & video QA helpers: cross-platform ffmpeg contact/overlay sheets and hard defect detection."""
from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .doctor import _find_ffmpeg


_PS_QA_SCRIPT = r"""
param([string]$SpecJsonPath)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

$spec = Get-Content -Raw -Encoding UTF8 $SpecJsonPath | ConvertFrom-Json
$cols = [int]$spec.cols
$rows = [int]$spec.rows
$tileW = [int]$spec.tile_w
$tileH = [int]$spec.tile_h
$gridOverlay = [bool]$spec.grid_overlay
$headerH = 54
$pad = 16
$titleBarH = $(if ($spec.title) { 60 } else { 12 })

$canvasW = $pad + $cols * ($tileW + $pad)
$canvasH = $titleBarH + $pad + $rows * ($tileH + $headerH + $pad)

function Get-FitRect([int]$srcW, [int]$srcH, [int]$boxX, [int]$boxY, [int]$boxW, [int]$boxH) {
    if ($srcW -le 0 -or $srcH -le 0) {
        return New-Object System.Drawing.Rectangle($boxX, $boxY, $boxW, $boxH)
    }
    $scale = [math]::Min($boxW / [double]$srcW, $boxH / [double]$srcH)
    $dw = [int][math]::Max(1, [math]::Round($srcW * $scale))
    $dh = [int][math]::Max(1, [math]::Round($srcH * $scale))
    $dx = $boxX + [int][math]::Floor(($boxW - $dw) / 2.0)
    $dy = $boxY + [int][math]::Floor(($boxH - $dh) / 2.0)
    return New-Object System.Drawing.Rectangle($dx, $dy, $dw, $dh)
}

$bmp = New-Object System.Drawing.Bitmap($canvasW, $canvasH)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.Clear([System.Drawing.Color]::FromArgb(18, 20, 24))

$titleFont = New-Object System.Drawing.Font("Microsoft YaHei UI", 16, [System.Drawing.FontStyle]::Bold)
$labelFont = New-Object System.Drawing.Font("Microsoft YaHei UI", 11, [System.Drawing.FontStyle]::Bold)
$subFont = New-Object System.Drawing.Font("Microsoft YaHei UI", 9, [System.Drawing.FontStyle]::Regular)
$whiteBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::White)
$subBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(200, 212, 226))
$headerBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(34, 38, 46))
$tileBgBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(12, 14, 18))
$borderPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(84, 96, 112), 2)
$gridPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(135, 0, 235, 255), 1)

if ($spec.title) {
    $g.DrawString([string]$spec.title, $titleFont, $whiteBrush, [float]$pad, [float]16)
}

for ($i = 0; $i -lt $spec.tiles.Count; $i++) {
    $t = $spec.tiles[$i]
    $c = $i % $cols
    $r = [math]::Floor($i / $cols)
    $x = $pad + $c * ($tileW + $pad)
    $y = $titleBarH + $pad + $r * ($tileH + $headerH + $pad)
    $imgY = $y + $headerH

    $g.FillRectangle($headerBrush, $x, $y, $tileW, $headerH)
    $g.FillRectangle($tileBgBrush, $x, $imgY, $tileW, $tileH)
    $g.DrawString([string]$t.label, $labelFont, $whiteBrush, [float]($x + 10), [float]($y + 6))
    if ($t.sub) {
        $g.DrawString([string]$t.sub, $subFont, $subBrush, [float]($x + 10), [float]($y + 29))
    }

    if ($t.overlay_base) {
        $imgBase = [System.Drawing.Image]::FromFile([string]$t.overlay_base)
        $imgTop = [System.Drawing.Image]::FromFile([string]$t.path)
        $destRect = Get-FitRect $imgBase.Width $imgBase.Height $x $imgY $tileW $tileH
        $g.DrawImage($imgBase, $destRect)
        $alpha = [float]$t.alpha
        $cm = New-Object System.Drawing.Imaging.ColorMatrix
        $cm.Matrix00 = 1.0; $cm.Matrix11 = 1.0; $cm.Matrix22 = 1.0; $cm.Matrix33 = $alpha; $cm.Matrix44 = 1.0
        $ia = New-Object System.Drawing.Imaging.ImageAttributes
        $ia.SetColorMatrix($cm, [System.Drawing.Imaging.ColorMatrixFlag]::Default, [System.Drawing.Imaging.ColorAdjustType]::Bitmap)
        $g.DrawImage($imgTop, $destRect, 0, 0, $imgTop.Width, $imgTop.Height, [System.Drawing.GraphicsUnit]::Pixel, $ia)
        $ia.Dispose()
        $imgBase.Dispose()
        $imgTop.Dispose()
        if ($gridOverlay) {
            for ($k = 1; $k -le 3; $k++) {
                $gx = [int]($destRect.X + ($destRect.Width * $k / 4.0))
                $gy = [int]($destRect.Y + ($destRect.Height * $k / 4.0))
                $g.DrawLine($gridPen, $gx, $destRect.Y, $gx, $destRect.Y + $destRect.Height)
                $g.DrawLine($gridPen, $destRect.X, $gy, $destRect.X + $destRect.Width, $gy)
            }
        }
    } else {
        $img = [System.Drawing.Image]::FromFile([string]$t.path)
        $destRect = Get-FitRect $img.Width $img.Height $x $imgY $tileW $tileH
        $g.DrawImage($img, $destRect)
        $img.Dispose()
    }
    $g.DrawRectangle($borderPen, $x, $y, $tileW, $tileH + $headerH)
}

$outPath = [string]$spec.out_path
if ($outPath.ToLower().EndsWith(".png")) {
    $bmp.Save($outPath, [System.Drawing.Imaging.ImageFormat]::Png)
} else {
    $jpegCodec = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }
    $encParams = New-Object System.Drawing.Imaging.EncoderParameters(1)
    $encParams.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]92)
    $bmp.Save($outPath, $jpegCodec, $encParams)
}

$g.Dispose()
$bmp.Dispose()
"""


def read_image_dims(path: Path) -> tuple[int, int] | None:
    """Read pixel dimensions (width, height) of PNG, JPEG, GIF, or WebP using stdlib only."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if len(data) < 12:
        return None
    # PNG
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return (w, h) if w > 0 and h > 0 else None
    # GIF
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        w, h = struct.unpack("<HH", data[6:10])
        return (w, h) if w > 0 and h > 0 else None
    # WEBP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return (w & 0x3FFF, h & 0x3FFF)
        if chunk == b"VP8L" and len(data) >= 25:
            bits = struct.unpack("<I", data[21:25])[0]
            return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return (w, h)
    # JPEG
    if data[:2] == b"\xff\xd8":
        idx = 2
        length = len(data)
        while idx + 4 < length:
            if data[idx] != 0xFF:
                idx += 1
                continue
            while idx < length and data[idx] == 0xFF:
                idx += 1
            if idx >= length:
                break
            marker = data[idx]
            idx += 1
            if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                continue
            if idx + 2 > length:
                break
            seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
            if seg_len < 2 or idx + seg_len > length:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if idx + 7 <= length:
                    h, w = struct.unpack(">HH", data[idx + 3 : idx + 7])
                    return (w, h) if w > 0 and h > 0 else None
            idx += seg_len
    return None


_DRAWTEXT_CACHE: dict[str, bool] = {}


def _find_cjk_font() -> Path | None:
    candidates = [
        Path("C:/Windows/Fonts/msyhbd.ttc"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/STHeiti Medium.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _ffmpeg_has_drawtext(ffmpeg_bin: str) -> bool:
    if ffmpeg_bin in _DRAWTEXT_CACHE:
        return _DRAWTEXT_CACHE[ffmpeg_bin]
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-filters"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        supported = "drawtext" in (proc.stdout or "")
    except (OSError, subprocess.SubprocessError):
        supported = False
    _DRAWTEXT_CACHE[ffmpeg_bin] = supported
    return supported


def _ffmpeg_escape_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _build_qa_sheet_ffmpeg(
    ffmpeg_bin: str,
    normalized_tiles: list[dict[str, Any]],
    out_resolved: Path,
    *,
    title: str,
    cols: int,
    tile_w: int,
    tile_h: int,
    grid_overlay: bool,
) -> bool:
    """Fast cross-platform contact/50%-overlay renderer via ffmpeg filtergraph with CJK drawtext labels."""
    font_path = _find_cjk_font()
    if not _ffmpeg_has_drawtext(ffmpeg_bin) or font_path is None:
        return False
    font_esc = _ffmpeg_escape_path(font_path)

    pad = 16
    header_h = 54
    title_bar_h = 60 if title else 12
    rows = (len(normalized_tiles) + cols - 1) // cols
    canvas_w = pad + cols * (tile_w + pad)
    canvas_h = title_bar_h + pad + rows * (tile_h + header_h + pad)
    cell_w = tile_w + pad
    cell_h = tile_h + header_h + pad

    inputs: list[str] = []
    chains: list[str] = []
    tile_labels: list[str] = []

    def _fit_pad(in_idx: int, out_lbl: str) -> str:
        return (
            f"[{in_idx}:v]scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease,"
            f"pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:color=#0c0e12,setsar=1,format=rgba[{out_lbl}]"
        )

    with tempfile.TemporaryDirectory(prefix="ffqa_") as td:
        tmp = Path(td)
        for idx, tile in enumerate(normalized_tiles):
            lbl_path = tmp / f"lbl_{idx}.txt"
            lbl_path.write_text(str(tile["label"]), encoding="utf-8")
            lbl_esc = _ffmpeg_escape_path(lbl_path)
            text_filters = (
                f"drawtext=fontfile='{font_esc}':textfile='{lbl_esc}':expansion=none:fontsize=20:fontcolor=0xF0F4F8:x=10:y=6"
            )
            if tile["sub"]:
                sub_path = tmp / f"sub_{idx}.txt"
                sub_path.write_text(str(tile["sub"]), encoding="utf-8")
                sub_esc = _ffmpeg_escape_path(sub_path)
                text_filters += (
                    f",drawtext=fontfile='{font_esc}':textfile='{sub_esc}':expansion=none:fontsize=14:fontcolor=0xA4B2C2:x=10:y=30"
                )

            if tile["overlay_base"]:
                base_idx = len(inputs) // 2
                inputs.extend(["-i", tile["overlay_base"]])
                top_idx = len(inputs) // 2
                inputs.extend(["-i", tile["path"]])
                chains.append(_fit_pad(base_idx, f"b{idx}"))
                chains.append(_fit_pad(top_idx, f"t{idx}"))
                alpha = tile["alpha"]
                blend = f"[b{idx}][t{idx}]blend=all_mode=normal:all_opacity={alpha:.3f}"
                if grid_overlay:
                    blend += ",drawgrid=w=iw/4:h=ih/4:t=1:c=cyan@0.55"
                chains.append(f"{blend},pad={cell_w}:{cell_h}:0:{header_h}:color=#121418,{text_filters}[v{idx}]")
            else:
                in_idx = len(inputs) // 2
                inputs.extend(["-i", tile["path"]])
                chains.append(
                    f"[{in_idx}:v]scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease,"
                    f"pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:color=#0c0e12,setsar=1,format=rgba,"
                    f"pad={cell_w}:{cell_h}:0:{header_h}:color=#121418,{text_filters}[v{idx}]"
                )
            tile_labels.append(f"[v{idx}]")

        title_filter = ""
        if title:
            title_path = tmp / "title.txt"
            title_path.write_text(str(title), encoding="utf-8")
            title_esc = _ffmpeg_escape_path(title_path)
            title_filter = (
                f",drawtext=fontfile='{font_esc}':textfile='{title_esc}':expansion=none:fontsize=24:fontcolor=0xF4F7FA:x={pad}:y=16"
            )

        if len(tile_labels) == 1:
            chains.append(
                f"{tile_labels[0]}pad={canvas_w}:{canvas_h}:{pad}:{title_bar_h + pad}:color=#121418"
                f"{title_filter},format=yuv420p[out]"
            )
        else:
            layout_parts = []
            for idx in range(len(tile_labels)):
                c = idx % cols
                r = idx // cols
                layout_parts.append(f"{c * cell_w}_{r * cell_h}")
            chains.append(
                f"{''.join(tile_labels)}xstack=inputs={len(tile_labels)}:layout={'|'.join(layout_parts)}:fill=#121418,"
                f"pad={canvas_w}:{canvas_h}:{pad}:{title_bar_h + pad}:color=#121418"
                f"{title_filter},format=yuv420p[out]"
            )

        cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            *inputs,
            "-filter_complex",
            ";".join(chains),
            "-map",
            "[out]",
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(out_resolved),
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.returncode == 0 and out_resolved.is_file()


def build_qa_sheet(
    tiles: list[dict[str, Any]],
    out_path: Path,
    *,
    title: str = "",
    cols: int = 2,
    tile_w: int = 900,
    tile_h: int = 506,
    grid_overlay: bool = True,
    mode: str = "auto",
) -> dict[str, Any]:
    """Render a labeled contact / 50%-overlay alignment sheet (ffmpeg cross-platform primary, Win PS fallback)."""
    if not tiles:
        raise ValueError("tiles must be a non-empty list")
    if cols < 1:
        raise ValueError("cols must be >= 1")
    if tile_w < 64 or tile_h < 64:
        raise ValueError("tile_w and tile_h must be >= 64")
    clean_mode = str(mode or "auto").strip().lower()
    if clean_mode not in {"auto", "overlay", "side_by_side"}:
        raise ValueError(f"Unsupported qa-sheet mode: {mode!r} (expected auto, overlay, or side_by_side)")
    effective_grid = False if clean_mode == "side_by_side" else bool(grid_overlay)

    normalized_tiles: list[dict[str, Any]] = []
    for idx, tile in enumerate(tiles):
        if not isinstance(tile, dict) or not tile.get("path"):
            raise ValueError(f"Tile at index {idx} must be a dict with 'path'")
        src = Path(str(tile["path"])).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Tile image not found: {src}")
        base_str = ""
        if clean_mode != "side_by_side" and tile.get("overlay_base"):
            base_path = Path(str(tile["overlay_base"])).resolve()
            if not base_path.is_file():
                raise FileNotFoundError(f"Overlay base image not found: {base_path}")
            base_str = str(base_path)
        alpha = float(tile.get("alpha", 0.5))
        if not (0.0 <= alpha <= 1.0):
            raise ValueError(f"Tile alpha must be between 0.0 and 1.0 (got {alpha})")
        normalized_tiles.append(
            {
                "path": str(src),
                "label": str(tile.get("label") or src.name),
                "sub": str(tile.get("sub") or ""),
                "overlay_base": base_str,
                "alpha": alpha,
            }
        )

    out_resolved = Path(out_path).resolve()
    out_resolved.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_info = _find_ffmpeg()
    used_backend = "ffmpeg"
    if ffmpeg_info.get("found") and ffmpeg_info.get("path"):
        ok = _build_qa_sheet_ffmpeg(
            str(ffmpeg_info["path"]),
            normalized_tiles,
            out_resolved,
            title=str(title or ""),
            cols=cols,
            tile_w=tile_w,
            tile_h=tile_h,
            grid_overlay=effective_grid,
        )
        if not ok and os.name != "nt":
            raise RuntimeError("qa-sheet ffmpeg render failed")
    else:
        ok = False

    if not ok:
        if os.name != "nt":
            raise RuntimeError("qa-sheet requires ffmpeg (or Windows PowerShell System.Drawing)")
        used_backend = "powershell"
        rows = (len(normalized_tiles) + cols - 1) // cols
        spec = {
            "title": str(title or ""),
            "cols": cols,
            "rows": rows,
            "tile_w": tile_w,
            "tile_h": tile_h,
            "grid_overlay": effective_grid,
            "out_path": str(out_resolved),
            "tiles": normalized_tiles,
        }

        with tempfile.TemporaryDirectory(prefix="qa_sheet_") as tmp_dir:
            tmp = Path(tmp_dir)
            spec_path = tmp / "spec.json"
            ps_path = tmp / "render.ps1"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
            ps_path.write_text(_PS_QA_SCRIPT, encoding="utf-8")
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_path), "-SpecJsonPath", str(spec_path)],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"qa-sheet render failed (rc={proc.returncode}): {detail}")

    if not out_resolved.is_file():
        raise RuntimeError(f"qa-sheet did not produce output file: {out_resolved}")
    dims = read_image_dims(out_resolved)
    return {
        "out_path": str(out_resolved),
        "width": dims[0] if dims else None,
        "height": dims[1] if dims else None,
        "tiles": len(normalized_tiles),
        "size_bytes": out_resolved.stat().st_size,
        "backend": used_backend,
        "mode": clean_mode,
        "labels_rendered": True,
    }


def _find_ffprobe(ffmpeg_path: str) -> str | None:
    p = Path(ffmpeg_path)
    cand = p.with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if cand.is_file():
        return str(cand)
    return shutil.which("ffprobe")


def probe_video_meta(video_path: Path) -> dict[str, Any]:
    """Read width, height, fps, duration_sec, and has_audio for an MP4/MOV clip via ffprobe or ffmpeg."""
    ffmpeg_info = _find_ffmpeg()
    if not ffmpeg_info.get("found") or not ffmpeg_info.get("path"):
        raise RuntimeError("ffmpeg not found; install ffmpeg to inspect video clips")
    ffmpeg_bin = str(ffmpeg_info["path"])
    ffprobe_bin = _find_ffprobe(ffmpeg_bin)
    target = Path(video_path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Video file not found: {target}")

    if ffprobe_bin:
        proc = subprocess.run(
            [ffprobe_bin, "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration", "-of", "json", str(target)],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            vstream = next((s for s in (parsed.get("streams") or []) if s.get("codec_type") == "video"), {})
            astream = next((s for s in (parsed.get("streams") or []) if s.get("codec_type") == "audio"), None)
            fps = None
            raw_fps = str(vstream.get("r_frame_rate") or "")
            if "/" in raw_fps:
                num, den = raw_fps.split("/", 1)
                if float(den) > 0:
                    fps = round(float(num) / float(den), 3)
            dur = float((parsed.get("format") or {}).get("duration") or 0.0)
            return {
                "width": int(vstream.get("width") or 0),
                "height": int(vstream.get("height") or 0),
                "fps": fps,
                "duration_sec": round(dur, 3),
                "has_audio": astream is not None,
            }

    # Fallback: parse ffmpeg -i stderr
    proc = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(target)],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    err = proc.stderr or ""
    dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    dur_sec = 0.0
    if dur_m:
        dur_sec = int(dur_m.group(1)) * 3600 + int(dur_m.group(2)) * 60 + float(dur_m.group(3))
    dim_m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", err)
    fps_m = re.search(r"(\d+(?:\.\d+)?)\s*fps", err)
    return {
        "width": int(dim_m.group(1)) if dim_m else 0,
        "height": int(dim_m.group(2)) if dim_m else 0,
        "fps": float(fps_m.group(1)) if fps_m else None,
        "duration_sec": round(dur_sec, 3),
        "has_audio": "Audio:" in err,
    }


def _probe_corner_and_caption_bands(ffmpeg_bin: str, target: Path, dur: float) -> dict[str, Any]:
    """Detect high-contrast burned-in bottom captions or top-right corner watermarks across sampled frames."""
    step_fps = "2" if dur <= 4.0 else "1"
    w_res = {"bottom_hits": 0, "corner_hits": 0, "sampled": 0}
    with tempfile.TemporaryDirectory(prefix="vband_") as td:
        bot_log = Path(td) / "bot.txt"
        top_log = Path(td) / "top.txt"
        bot_esc = _ffmpeg_escape_path(bot_log)
        top_esc = _ffmpeg_escape_path(top_log)
        fc = (
            f"[0:v]fps={step_fps},split=2[b_in][t_in];"
            f"[b_in]crop=max(16\\,iw*0.70):max(12\\,ih*0.14):iw*0.15:ih*0.84,signalstats,metadata=mode=print:file='{bot_esc}'[b_out];"
            f"[t_in]crop=max(16\\,iw*0.24):max(12\\,ih*0.11):iw*0.74:ih*0.02,signalstats,metadata=mode=print:file='{top_esc}'[t_out]"
        )
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-i", str(target), "-filter_complex", fc, "-map", "[b_out]", "-map", "[t_out]", "-f", "null", "-"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            return w_res
        for key, p in (("bottom_hits", bot_log), ("corner_hits", top_log)):
            if not p.is_file():
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
            yavgs = [float(x) for x in re.findall(r"lavfi\.signalstats\.YAVG=(\d+(?:\.\d+)?)", txt)]
            ymaxs = [float(x) for x in re.findall(r"lavfi\.signalstats\.YMAX=(\d+(?:\.\d+)?)", txt)]
            w_res["sampled"] = max(w_res["sampled"], len(yavgs))
            hits = sum(1 for avg_v, max_v in zip(yavgs, ymaxs) if max_v >= 232.0 and (max_v - avg_v) >= 60.0)
            w_res[key] = hits
    return w_res


def inspect_video_clip(
    video_path: Path,
    *,
    expected_dur: float | None = None,
    expect_dialogue: bool = False,
    shot_type: str = "normal",
    allow_black_end: bool = False,
) -> dict[str, Any]:
    """Tuned Tier-0 video math audit by shot_type: black flash, freeze, unexpected BGM, dialogue energy, watermarks."""
    clean_shot_type = str(shot_type or "normal").strip().lower()
    if clean_shot_type not in {"normal", "noir_dark", "static_reaction"}:
        clean_shot_type = "normal"

    ffmpeg_info = _find_ffmpeg()
    if not ffmpeg_info.get("found") or not ffmpeg_info.get("path"):
        raise RuntimeError("ffmpeg not found; install ffmpeg to inspect video clips")
    ffmpeg_bin = str(ffmpeg_info["path"])
    target = Path(video_path).resolve()
    meta = probe_video_meta(target)

    black_pix_th = 0.04 if clean_shot_type == "noir_dark" else 0.08
    freeze_min_sec = 2.6 if clean_shot_type == "static_reaction" else 1.0
    vf = f"blackdetect=d=0.15:pix_th={black_pix_th},freezedetect=n=-60dB:d={freeze_min_sec}"
    cmd = [ffmpeg_bin, "-hide_banner", "-i", str(target), "-vf", vf]
    if meta["has_audio"]:
        cmd.extend(["-af", "volumedetect,silencedetect=n=-32dB:d=0.35"])
    else:
        cmd.append("-an")
    cmd.extend(["-f", "null", "-"])

    proc = subprocess.run(
        cmd,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    log = proc.stderr or ""

    black_segments: list[dict[str, float]] = []
    for m in re.finditer(r"black_start:(\d+(?:\.\d+)?)\s+black_end:(\d+(?:\.\d+)?)\s+black_duration:(\d+(?:\.\d+)?)", log):
        black_segments.append({"start": float(m.group(1)), "end": float(m.group(2)), "duration": float(m.group(3))})

    frozen_segments: list[dict[str, float]] = []
    starts = [float(x) for x in re.findall(r"freeze_start:\s*(\d+(?:\.\d+)?)", log)]
    ends = [float(x) for x in re.findall(r"freeze_end:\s*(\d+(?:\.\d+)?)", log)]
    durs = [float(x) for x in re.findall(r"freeze_duration:\s*(\d+(?:\.\d+)?)", log)]
    for idx, st_t in enumerate(starts):
        end_t = ends[idx] if idx < len(ends) else meta["duration_sec"]
        dur_t = durs[idx] if idx < len(durs) else round(max(0.0, end_t - st_t), 3)
        frozen_segments.append({"start": st_t, "end": end_t, "duration": dur_t})

    mean_db_m = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", log)
    max_db_m = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", log)
    mean_db = float(mean_db_m.group(1)) if mean_db_m else None
    max_db = float(max_db_m.group(1)) if max_db_m else None

    dur = float(meta["duration_sec"] or 0.0)
    silence_total = sum(float(x) for x in re.findall(r"silence_duration:\s*(\d+(?:\.\d+)?)", log))
    if "silence_start:" in log and len(re.findall(r"silence_start:", log)) > len(re.findall(r"silence_end:", log)):
        last_st = float(re.findall(r"silence_start:\s*(\d+(?:\.\d+)?)", log)[-1])
        silence_total += max(0.0, dur - last_st)
    silence_ratio = min(1.0, silence_total / dur) if dur > 0 else 0.0

    band_stats = _probe_corner_and_caption_bands(ffmpeg_bin, target, dur)

    issues: list[dict[str, Any]] = []
    skip_black = clean_shot_type == "noir_dark" or bool(allow_black_end)
    if not skip_black:
        for b in black_segments:
            if dur > 0 and b["end"] >= max(0.0, dur - 0.5):
                issues.append({"code": "tail_black_flash", "level": "P0", "severity": "error", "message": f"段尾出现黑场/黑闪 ({b['start']:.2f}s-{b['end']:.2f}s)"})
            elif b["duration"] >= 0.4:
                issues.append({"code": "mid_black_frame", "level": "P1", "severity": "warning", "message": f"片段中段存在黑场 ({b['start']:.2f}s-{b['end']:.2f}s)"})

    freeze_report_threshold = 3.0 if clean_shot_type == "static_reaction" else 1.2
    for fr in frozen_segments:
        if fr["duration"] >= freeze_report_threshold:
            issues.append({"code": "frozen_frame", "level": "P1", "severity": "warning", "message": f"画面疑似卡顿静止 {fr['duration']:.2f}s ({fr['start']:.2f}s起)"})

    if expect_dialogue:
        if not meta["has_audio"] or (mean_db is not None and mean_db < -38.0) or silence_ratio > 0.92:
            issues.append({"code": "silent_dialogue", "level": "P0", "severity": "error", "message": f"对白镜音轨近乎无声或全段静音 (mean_volume={mean_db} dB)"})
        elif (
            dur >= 5.5
            and mean_db is not None
            and max_db is not None
            and mean_db > -14.0
            and silence_ratio < 0.02
            and (max_db - mean_db) < 6.0
        ):
            issues.append({"code": "unexpected_bgm_under_dialogue", "level": "P1", "severity": "warning", "message": f"对白镜全程高密度满铺音轨（动态起伏仅 {max_db - mean_db:.1f} dB），疑似偷加压缩 BGM"})
    else:
        if meta["has_audio"] and mean_db is not None and mean_db > -24.0 and silence_ratio < 0.15:
            issues.append({"code": "unexpected_bgm_or_noise", "level": "P1", "severity": "warning", "message": f"无台词静默/氛围段检测到持续高响度音轨（mean={mean_db:.1f} dB），疑似偷加 BGM 或过强底噪"})

    sampled = int(band_stats.get("sampled") or 0)
    if sampled > 0:
        if band_stats["bottom_hits"] >= max(1, (sampled + 1) // 2):
            issues.append({"code": "corner_watermark_or_caption", "level": "P1", "severity": "warning", "message": "画面底部字幕带出现高反差高亮条块，疑似残留 AI 烧录字幕"})
        elif band_stats["corner_hits"] >= max(1, (sampled + 1) // 2):
            issues.append({"code": "corner_watermark_or_caption", "level": "P1", "severity": "warning", "message": "画面右上角边角区域出现高反差高亮块，疑似残留平台水印或角标"})

    if max_db is not None and max_db >= -0.3:
        issues.append({"code": "audio_clipping", "level": "P1", "severity": "warning", "message": f"音频峰值接近削波爆音 (max_volume={max_db} dB)"})
    if expected_dur is not None and dur > 0 and abs(dur - expected_dur) > 1.2:
        issues.append({"code": "duration_mismatch", "level": "P1", "severity": "warning", "message": f"实测时长 {dur:.2f}s 与预期 {expected_dur:.2f}s 偏差较大"})

    has_p0 = any(i["level"] == "P0" for i in issues)
    has_p1 = any(i["level"] == "P1" for i in issues)
    status = "FAIL" if has_p0 else ("WARN" if has_p1 else "PASS")
    traffic_light = "red" if has_p0 else ("yellow" if has_p1 else "green")

    return {
        "file": str(target),
        "shot_type": clean_shot_type,
        "status": status,
        "traffic_light": traffic_light,
        **meta,
        "mean_volume_db": mean_db,
        "max_volume_db": max_db,
        "silence_ratio": round(silence_ratio, 3),
        "black_segments": black_segments,
        "frozen_segments": frozen_segments,
        "issues": issues,
        "metrics": {
            "duration_sec": meta.get("duration_sec"),
            "mean_volume_db": mean_db,
            "max_volume_db": max_db,
            "silence_ratio": round(silence_ratio, 3),
            **band_stats,
        },
    }


def build_video_qa_sheet(
    video_path: Path,
    out_path: Path,
    *,
    frames: int = 6,
    cols: int = 3,
    clip_label: str | None = None,
) -> dict[str, Any]:
    """Extract evenly spaced frames from a video clip and render a labeled contact QA sheet (shot ID + exact timestamps)."""
    ffmpeg_info = _find_ffmpeg()
    if not ffmpeg_info.get("found") or not ffmpeg_info.get("path"):
        raise RuntimeError("ffmpeg not found; install ffmpeg to build video QA sheets")
    ffmpeg_bin = str(ffmpeg_info["path"])
    target = Path(video_path).resolve()
    meta = probe_video_meta(target)
    dur = max(0.2, float(meta["duration_sec"] or 1.0))
    count = max(1, int(frames))
    label_prefix = str(clip_label or target.stem).strip()
    with tempfile.TemporaryDirectory(prefix="vqa_") as td:
        td_path = Path(td)
        tiles: list[dict[str, Any]] = []
        for idx in range(count):
            t_sec = 0.0 if count == 1 else min(max(0.0, dur - 0.15), (dur * idx) / max(1, count - 1) if idx == count - 1 else (dur * idx) / count)
            frame_path = td_path / f"f{idx + 1}.jpg"
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t_sec:.3f}", "-i", str(target), "-frames:v", "1", "-q:v", "2", str(frame_path)],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0 and frame_path.is_file():
                mm, ss = divmod(t_sec, 60.0)
                tiles.append(
                    {
                        "path": str(frame_path),
                        "label": f"{label_prefix} · #{idx + 1} | {t_sec:05.2f}s",
                        "sub": f"{int(mm):02d}:{ss:05.2f} / {dur:05.2f}s",
                    }
                )
        if not tiles:
            raise RuntimeError(f"Failed to extract frames from {target}")
        return build_qa_sheet(
            tiles,
            out_path,
            title=f"视频质检拼图 | {label_prefix} ({dur:.2f}s)",
            cols=cols,
            grid_overlay=False,
            mode="side_by_side",
        )
