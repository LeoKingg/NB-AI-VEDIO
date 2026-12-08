from __future__ import annotations

import hashlib
import mimetypes
import re
import shutil
from pathlib import Path
from typing import Any

from .storage import MANIFEST_LOCK, ManifestError, project_dir, utcnow, validate_unit_id
from .project_state import load_manifest, save_manifest


SAFE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
PREFIX_BOUNDARIES = {"", "-", "_", ".", " "}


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


def _validate_markup_path(root: Path, markup_file: str | None) -> str | None:
    if not markup_file:
        return None
    markups_dir = (root / "assets" / "markups").resolve()
    target = (root / markup_file).resolve()
    if markups_dir not in target.parents or not target.is_file():
        raise ManifestError(f"Markup file not found in assets/markups: {markup_file}")
    return target.relative_to(root.resolve()).as_posix()


def _ingest_into_manifest(
    data: dict[str, Any],
    root: Path,
    clean_unit_id: str,
    content: bytes,
    original_filename: str,
    *,
    parent_version: str | None = None,
    model: str | None = None,
    markup_file: str | None = None,
    channel: str = "manual",
    submit_id: str | None = None,
    remote: dict[str, Any] | None = None,
    batch_group: str | None = None,
    reset_review: bool = False,
) -> dict[str, Any]:
    if clean_unit_id not in data.get("units", {}):
        raise ManifestError(f"Unknown unit: {clean_unit_id}")
    unit = data["units"][clean_unit_id]
    digest = _digest(content)
    for existing in unit.get("versions", []):
        if existing.get("sha256") == digest:
            return {"duplicate": True, "record": existing}
    versions = unit.setdefault("versions", [])
    if parent_version and parent_version not in {item.get("version") for item in versions}:
        raise ManifestError(f"Unknown parent version: {parent_version}")
    version = _next_version(unit)
    if parent_version is None and versions:
        if batch_group:
            sibling = next((item for item in versions if item.get("batch_group") == str(batch_group)), None)
            if sibling is not None:
                parent_version = sibling.get("parent_version")
            else:
                parent_version = unit.get("approved_version") or versions[-1].get("version")
        else:
            parent_version = versions[-1].get("version")
    ext = _extension(original_filename)
    validated_markup = _validate_markup_path(root, markup_file)
    relative = Path("assets") / "generated" / f"{clean_unit_id}_{version}{ext}"
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    record: dict[str, Any] = {
        "version": version,
        "parent_version": parent_version,
        "file": relative.as_posix(),
        "original_filename": Path(original_filename).name,
        "channel": channel,
        "model": model or unit.get("model"),
        "submit_id": submit_id,
        "markup_file": validated_markup,
        "prompt_hash": hashlib.sha256(str(unit.get("prompt", "")).encode("utf-8")).hexdigest()[:12],
        "sha256": digest,
        "mime_type": mimetypes.guess_type(original_filename)[0] or "application/octet-stream",
        "created_at": utcnow(),
    }
    if remote:
        record["remote"] = dict(remote)
    if batch_group:
        record["batch_group"] = str(batch_group)
    versions.append(record)
    already_clean_approved = (
        unit.get("review_status") == "approved"
        and bool(unit.get("approved_version"))
        and not unit.get("dirty")
    )
    if reset_review or not already_clean_approved:
        unit["review_status"] = "pending"
    return {"duplicate": False, "record": record}


def ingest_bytes(
    slug: str,
    unit_id: str,
    content: bytes,
    original_filename: str,
    parent_version: str | None = None,
    model: str | None = None,
    markup_file: str | None = None,
    projects_root: Path | None = None,
    channel: str = "manual",
    submit_id: str | None = None,
    remote: dict[str, Any] | None = None,
    batch_group: str | None = None,
    reset_review: bool = False,
) -> dict[str, Any]:
    if not content:
        raise ManifestError("Uploaded image is empty")
    clean_unit_id = validate_unit_id(unit_id)
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        root = project_dir(slug, projects_root)
        result = _ingest_into_manifest(
            data,
            root,
            clean_unit_id,
            content,
            original_filename,
            parent_version=parent_version,
            model=model,
            markup_file=markup_file,
            channel=channel,
            submit_id=submit_id,
            remote=remote,
            batch_group=batch_group,
            reset_review=reset_review,
        )
        if not result.get("duplicate"):
            save_manifest(slug, data, projects_root)
        return result


def ingest_file(
    slug: str,
    unit_id: str,
    source: Path,
    parent_version: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    return ingest_bytes(slug, unit_id, source.read_bytes(), source.name, parent_version=parent_version, projects_root=projects_root)


def _match_unit_prefix(filename: str, unit_ids: list[str]) -> str | None:
    stem = Path(filename).stem
    for candidate in unit_ids:
        if stem == candidate:
            return candidate
        if filename.startswith(candidate):
            next_char = filename[len(candidate):len(candidate) + 1]
            if next_char in PREFIX_BOUNDARIES:
                return candidate
    return None


def scan_inbox(slug: str, projects_root: Path | None = None) -> list[dict[str, Any]]:
    directory = project_dir(slug, projects_root)
    inbox = directory / "inbox"
    if not inbox.exists():
        return []
    sources = sorted(path for path in inbox.rglob("*") if path.is_file() and not path.name.startswith("."))
    if not sources:
        return []
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        unit_ids = sorted(data.get("units", {}), key=len, reverse=True)
        results: list[dict[str, Any]] = []
        changed = False
        for source in sources:
            unit_id = source.parent.name if source.parent != inbox and source.parent.name in data["units"] else None
            if not unit_id:
                unit_id = _match_unit_prefix(source.name, unit_ids)
            if not unit_id:
                results.append({"file": str(source), "error": "cannot match unit id"})
                continue
            try:
                content = source.read_bytes()
                if not content:
                    raise ManifestError("Uploaded image is empty")
                clean_uid = validate_unit_id(unit_id)
                result = _ingest_into_manifest(data, directory, clean_uid, content, source.name)
                if not result.get("duplicate"):
                    changed = True
                results.append({"file": str(source), **result})
            except (OSError, ManifestError) as exc:
                results.append({"file": str(source), "error": str(exc)})
        if changed:
            save_manifest(slug, data, projects_root)
        return results


def attach_markup(slug: str, unit_id: str, source: Path, projects_root: Path | None = None) -> str:
    clean_unit_id = validate_unit_id(unit_id)
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        if clean_unit_id not in data.get("units", {}):
            raise ManifestError(f"Unknown unit: {clean_unit_id}")
        ext = _extension(source.name)
        unit = data["units"][clean_unit_id]
        index = len(unit.setdefault("aux_inputs", [])) + 1
        relative = Path("assets") / "markups" / f"{clean_unit_id}_m{index}{ext}"
        target = project_dir(slug, projects_root) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        unit["aux_inputs"].append(relative.as_posix())
        save_manifest(slug, data, projects_root)
        return relative.as_posix()


def attach_markup_bytes(slug: str, unit_id: str, content: bytes, filename: str, projects_root: Path | None = None) -> str:
    if not content:
        raise ManifestError("Uploaded markup is empty")
    clean_unit_id = validate_unit_id(unit_id)
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        if clean_unit_id not in data.get("units", {}):
            raise ManifestError(f"Unknown unit: {clean_unit_id}")
        ext = _extension(filename)
        unit = data["units"][clean_unit_id]
        index = len(unit.setdefault("aux_inputs", [])) + 1
        relative = Path("assets") / "markups" / f"{clean_unit_id}_m{index}{ext}"
        target = project_dir(slug, projects_root) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        unit["aux_inputs"].append(relative.as_posix())
        save_manifest(slug, data, projects_root)
        return relative.as_posix()
