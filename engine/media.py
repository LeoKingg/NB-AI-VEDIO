"""Project media inventory shared by the gallery, revision checks and file operations."""
from __future__ import annotations

import ntpath
import os
import re
import stat
from pathlib import Path, PureWindowsPath


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
WATCH_DIRS = ("reference", "assets", "shots", "out", "script_workshop")
WATCH_FILES = ("manifest.json", "01_script_pack.md", ".canvas_layout.json", "reference_replica.json")
Inventory = dict[str, tuple[int, int]]


def valid_component(name: str) -> bool:
    """Use portable filename rules even when the server is running on Unix."""
    # Python 3.13 moved reserved-name detection from pathlib to ntpath.
    reserved = ntpath.isreserved(name) if hasattr(ntpath, "isreserved") else PureWindowsPath(name).is_reserved()
    return bool(
        name and name == name.strip() and not name.startswith(".") and not name.endswith(".")
        and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        and not reserved
    )


def is_link(info: os.stat_result) -> bool:
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def is_plain(path: Path) -> bool:
    try:
        return not is_link(path.lstat())
    except FileNotFoundError:
        return True


def project_inventory(root: Path) -> Inventory:
    """Read metadata only. Never follow links or descend into temporary exports."""
    found = {}

    def visit(path: Path, rel: str, info: os.stat_result) -> None:
        if is_link(info):
            return
        if stat.S_ISREG(info.st_mode):
            found[rel] = (info.st_mtime_ns, info.st_size)
        elif stat.S_ISDIR(info.st_mode):
            try:
                with os.scandir(path) as entries:
                    for entry in entries:
                        if entry.name.startswith("."):
                            continue
                        try:
                            visit(Path(entry.path), f"{rel}/{entry.name}", entry.stat(follow_symlinks=False))
                        except FileNotFoundError:
                            continue
            except FileNotFoundError:
                pass

    for name in (*WATCH_FILES, *WATCH_DIRS):
        path = root / name
        try:
            visit(path, name, path.lstat())
        except FileNotFoundError:
            continue
    return found


def visible_output(rel: Path) -> bool:
    return not any(part == "old" or part.startswith((".", "_")) for part in rel.parts)
