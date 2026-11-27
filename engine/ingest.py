from __future__ import annotations

import hashlib
import mimetypes
import re
import shutil
from pathlib import Path
from typing import Any

from .manifest import ManifestError, load_manifest, project_dir, save_manifest, utcnow


SAFE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _extension(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in SAFE_EXTENSIONS:
        raise ManifestError(f"Unsupported image extension: {suffix or '(none)'}")
    return suffix


def _next_version(unit: dict[str, Any]) -> str:
    numbers = []
    for item in unit.get("versions", []):
        match = re.fullmatch(r"v(\d+)", str(item.get("version", "")))
        if match:
            numbers.append(int(match.group(1)))
    return f"v{max(numbers, default=0) + 1}"


def ingest_bytes(
    slug: str,
    unit_id: str,
    content: bytes,
    original_filename: str,
    parent_version: str | None = None,
    model: str | None = None,
    markup_file: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    if not content:
        raise ManifestError("Uploaded image is empty")
    data = load_manifest(slug, projects_root)
    if unit_id not in data.get("units", {}):
        raise ManifestError(f"Unknown unit: {unit_id}")
    unit = data["units"][unit_id]
    digest = _digest(content)
    for existing in unit.get("versions", []):
        if existing.get("sha256") == digest:
            return {"duplicate": True, "record": existing}
    versions = unit.setdefault("versions", [])
    if parent_version and parent_version not in {item.get("version") for item in versions}:
        raise ManifestError(f"Unknown parent version: {parent_version}")
    version = _next_version(unit)
    if parent_version is None and versions:
        parent_version = versions[-1].get("version")
    ext = _extension(original_filename)
    relative = Path("assets") / "generated" / f"{unit_id}_{version}{ext}"
    target = project_dir(slug, projects_root) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    record = {
        "version": version,
        "parent_version": parent_version,
        "file": relative.as_posix(),
        "original_filename": Path(original_filename).name,
        "channel": "manual",
        "model": model or unit.get("model"),
        "submit_id": None,
        "markup_file": markup_file,
        "prompt_hash": hashlib.sha256(str(unit.get("prompt", "")).encode()).hexdigest()[:12],
        "sha256": digest,
        "mime_type": mimetypes.guess_type(original_filename)[0] or "application/octet-stream",
        "created_at": utcnow(),
    }
    versions.append(record)
    unit["review_status"] = "pending"
    save_manifest(slug, data, projects_root)
    return {"duplicate": False, "record": record}


def ingest_file(
    slug: str,
    unit_id: str,
    source: Path,
    parent_version: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    return ingest_bytes(slug, unit_id, source.read_bytes(), source.name, parent_version=parent_version, projects_root=projects_root)


def scan_inbox(slug: str, projects_root: Path | None = None) -> list[dict[str, Any]]:
    directory = project_dir(slug, projects_root)
    inbox = directory / "inbox"
    data = load_manifest(slug, projects_root)
    unit_ids = sorted(data.get("units", {}), key=len, reverse=True)
    results: list[dict[str, Any]] = []
    if not inbox.exists():
        return results
    for source in sorted(path for path in inbox.rglob("*") if path.is_file()):
        unit_id = source.parent.name if source.parent != inbox and source.parent.name in data["units"] else None
        if not unit_id:
            unit_id = next((candidate for candidate in unit_ids if source.name.startswith(candidate)), None)
        if not unit_id:
            results.append({"file": str(source), "error": "cannot match unit id"})
            continue
        try:
            result = ingest_file(slug, unit_id, source, projects_root=projects_root)
            results.append({"file": str(source), **result})
        except (OSError, ManifestError) as exc:
            results.append({"file": str(source), "error": str(exc)})
    return results


def attach_markup(slug: str, unit_id: str, source: Path, projects_root: Path | None = None) -> str:
    data = load_manifest(slug, projects_root)
    if unit_id not in data.get("units", {}):
        raise ManifestError(f"Unknown unit: {unit_id}")
    ext = _extension(source.name)
    unit = data["units"][unit_id]
    index = len(unit.setdefault("aux_inputs", [])) + 1
    relative = Path("assets") / "markups" / f"{unit_id}_m{index}{ext}"
    target = project_dir(slug, projects_root) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    unit["aux_inputs"].append(relative.as_posix())
    save_manifest(slug, data, projects_root)
    return relative.as_posix()


def attach_markup_bytes(slug: str, unit_id: str, content: bytes, filename: str, projects_root: Path | None = None) -> str:
    if not content:
        raise ManifestError("Uploaded markup is empty")
    data = load_manifest(slug, projects_root)
    if unit_id not in data.get("units", {}):
        raise ManifestError(f"Unknown unit: {unit_id}")
    ext = _extension(filename)
    unit = data["units"][unit_id]
    index = len(unit.setdefault("aux_inputs", [])) + 1
    relative = Path("assets") / "markups" / f"{unit_id}_m{index}{ext}"
    target = project_dir(slug, projects_root) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    unit["aux_inputs"].append(relative.as_posix())
    save_manifest(slug, data, projects_root)
    return relative.as_posix()

