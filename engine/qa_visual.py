"""Zero-dependency visual QA helpers: image dimension reader and contact/overlay sheet builder."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any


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


def build_qa_sheet(
    tiles: list[dict[str, Any]],
    out_path: Path,
    *,
    title: str = "",
    cols: int = 2,
    tile_w: int = 900,
    tile_h: int = 506,
    grid_overlay: bool = True,
) -> dict[str, Any]:
    """Render a labeled contact / 50%-overlay alignment sheet using zero external Python packages."""
    if not tiles:
        raise ValueError("tiles must be a non-empty list")
    if cols < 1:
        raise ValueError("cols must be >= 1")
    if tile_w < 64 or tile_h < 64:
        raise ValueError("tile_w and tile_h must be >= 64")

    normalized_tiles: list[dict[str, Any]] = []
    for idx, tile in enumerate(tiles):
        if not isinstance(tile, dict) or not tile.get("path"):
            raise ValueError(f"Tile at index {idx} must be a dict with 'path'")
        src = Path(str(tile["path"])).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Tile image not found: {src}")
        base_str = ""
        if tile.get("overlay_base"):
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

    if os.name != "nt":
        raise RuntimeError("qa-sheet currently requires Windows PowerShell System.Drawing")

    out_resolved = Path(out_path).resolve()
    out_resolved.parent.mkdir(parents=True, exist_ok=True)
    rows = (len(normalized_tiles) + cols - 1) // cols
    spec = {
        "title": str(title or ""),
        "cols": cols,
        "rows": rows,
        "tile_w": tile_w,
        "tile_h": tile_h,
        "grid_overlay": bool(grid_overlay),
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
    }
