from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any

from .media import is_plain, valid_component


REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECTS_ROOT = REPO_ROOT / "projects"
SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
UNIT_ID_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9_-]|\.(?!\.)){0,62}[A-Za-z0-9_-]?$")
MANIFEST_LOCK = RLock()


class ManifestError(ValueError):
    pass


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_unit_id(unit_id: str) -> str:
    cleaned = str(unit_id or "").strip()
    if not cleaned or not UNIT_ID_RE.fullmatch(cleaned) or cleaned.endswith("."):
        raise ManifestError(f"Invalid unit id: {unit_id!r}")
    return cleaned


def project_dir(slug: str, projects_root: Path | None = None) -> Path:
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug) or not valid_component(slug):
        raise ManifestError("Project slug must contain only letters, numbers, '_' or '-'")
    root = (projects_root or PROJECTS_ROOT).resolve()
    return sandbox_path(root, slug)


def sandbox_path(root: Path, relative: str) -> Path:
    """Require a literal project-relative path, without symlink/junction aliases."""
    parts = relative.split("/")
    if not parts or any(part in ("", ".", "..") or "\\" in part or ":" in part for part in parts):
        raise ManifestError("路径必须位于当前剧目内")
    target = root.resolve()
    for part in parts:
        target = target / part
        if not is_plain(target):
            raise ManifestError("路径包含链接，无法读写")
    resolved = target.resolve()
    if resolved != target:
        # Windows may keep the extended prefix if a file is atomically replaced
        # during realpath (including SQLite's short-lived journal files).
        literal = str(target)
        extended = "\\\\?\\UNC\\" + literal[2:] if literal.startswith("\\\\") else "\\\\?\\" + literal
        if os.name != "nt" or resolved != Path(extended):
            raise ManifestError("路径超出剧目目录")
    return target


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = text.encode("utf-8")
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    try:
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError:
        pass


def write_script(root: Path, content: str) -> None:
    atomic_write_text(sandbox_path(root, "01_script_pack.md"), content)
