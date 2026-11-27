from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from .manifest import ManifestError, project_dir


def intake_reference(
    slug: str,
    video_path: Path,
    threshold: float = 0.35,
    interval: float = 2.0,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    del threshold  # Reserved for a later scene-cut strategy; interval extraction is deterministic.
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"status": "unavailable", "message": "ffmpeg is optional and was not found"}
    if not video_path.is_file():
        raise ManifestError(f"Reference video not found: {video_path}")
    output = project_dir(slug, projects_root) / "reference" / "contact"
    frames = output / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    frame_pattern = frames / "frame_%04d.jpg"
    subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video_path), "-vf", f"fps=1/{max(interval, 0.1)}", str(frame_pattern)],
        check=True,
    )
    extracted = sorted(frames.glob("frame_*.jpg"))
    if not extracted:
        raise ManifestError("ffmpeg did not extract any frames")
    contact = output / "contact_sheet.jpg"
    subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-pattern_type", "glob", "-i", str(frames / "frame_*.jpg"), "-vf", "scale=320:-1,tile=4x4:padding=4:margin=4", "-frames:v", "1", str(contact)],
        check=True,
    )
    return {"status": "ok", "frames": len(extracted), "contact_sheet": str(contact.relative_to(project_dir(slug, projects_root)))}

