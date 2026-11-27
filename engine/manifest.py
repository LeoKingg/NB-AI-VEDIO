from __future__ import annotations

import json
import os
import re
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Iterable

from .registry import REGISTRY_ROOT, load_models, load_platforms


REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECTS_ROOT = REPO_ROOT / "projects"
SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
MANIFEST_LOCK = RLock()


class ManifestError(ValueError):
    pass


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def project_dir(slug: str, projects_root: Path | None = None) -> Path:
    if not SLUG_RE.fullmatch(slug):
        raise ManifestError("Project slug must contain only letters, numbers, '_' or '-'")
    return (projects_root or PROJECTS_ROOT) / slug


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    encoded = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with tmp.open("wb") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    try:
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError:
        pass


def manifest_path(slug: str, projects_root: Path | None = None) -> Path:
    return project_dir(slug, projects_root) / "manifest.json"


def load_manifest(slug: str, projects_root: Path | None = None) -> dict[str, Any]:
    path = manifest_path(slug, projects_root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ManifestError(f"Unknown project: {slug}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestError(f"Invalid manifest for {slug}: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != "1.0":
        raise ManifestError(f"Unsupported manifest schema for {slug}")
    return data


def save_manifest(slug: str, data: dict[str, Any], projects_root: Path | None = None) -> None:
    atomic_write_json(manifest_path(slug, projects_root), data)


def init_project(
    slug: str,
    title: str,
    platform: str = "douyin-9x16",
    image_model: str = "seedream-5.5",
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    root = registry_root or REGISTRY_ROOT
    if platform not in load_platforms(root):
        raise ManifestError(f"Unknown platform: {platform}")
    if image_model not in load_models(root):
        raise ManifestError(f"Unknown image model: {image_model}")
    directory = project_dir(slug, projects_root)
    if (directory / "manifest.json").exists():
        raise ManifestError(f"Project already exists: {slug}")
    for child in ("inbox", "assets/generated", "assets/markups", "reference/moodboard", "exports"):
        (directory / child).mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {
        "schema_version": "1.0",
        "project": {
            "slug": slug,
            "title": title,
            "platform": platform,
            "default_image_model": image_model,
            "default_video_model": "seedance-2.5",
            "created_at": utcnow(),
            "script_locked": False,
            "script_locked_at": None,
        },
        "entities": {"actors": {}, "spaces": {}, "props": {}},
        "acts": {},
        "units": {},
    }
    save_manifest(slug, data, projects_root)
    script = directory / "01_script_pack.md"
    script.write_text(f"# 《{title}》拍摄定稿剧本包\n\n", encoding="utf-8")
    return data


def lock_script(slug: str, projects_root: Path | None = None) -> dict[str, Any]:
    directory = project_dir(slug, projects_root)
    script = directory / "01_script_pack.md"
    try:
        body = script.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ManifestError("01_script_pack.md does not exist") from exc
    meaningful = [line for line in body.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not meaningful:
        raise ManifestError("01_script_pack.md has no script content")
    data = load_manifest(slug, projects_root)
    data["project"]["script_locked"] = True
    data["project"]["script_locked_at"] = utcnow()
    save_manifest(slug, data, projects_root)
    return data


def _preserve_runtime_fields(incoming: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    merged = deepcopy(incoming)
    defaults = {
        "dirty": False,
        "lint_status": "UNRUN",
        "review_status": "pending",
        "review_note": "",
        "fallback_route": None,
        "approved_version": None,
        "versions": [],
    }
    for key, value in defaults.items():
        merged.setdefault(key, deepcopy(value))
    if old:
        for key in ("versions", "approved_version", "review_status", "review_note", "fallback_route"):
            merged[key] = deepcopy(old.get(key, merged[key]))
        if old.get("prompt") == merged.get("prompt") and old.get("refs") == merged.get("refs"):
            merged["dirty"] = bool(old.get("dirty", False))
            merged["lint_status"] = old.get("lint_status", "UNRUN")
        else:
            merged["dirty"] = True if old.get("approved_version") else bool(old.get("dirty", False))
            merged["lint_status"] = "UNRUN"
    return merged


def sync_units(
    slug: str,
    units: Iterable[dict[str, Any]],
    arcs: dict[str, list[str]] | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    data = load_manifest(slug, projects_root)
    if not data["project"].get("script_locked"):
        raise ManifestError("Script must be locked before syncing storyboard prompts")
    old_units = data.setdefault("units", {})
    changed_entities: set[str] = set()
    for incoming in units:
        unit_id = str(incoming.get("id", ""))
        if not unit_id:
            raise ManifestError("Every unit needs an id")
        old = old_units.get(unit_id)
        merged = _preserve_runtime_fields(incoming, old)
        old_units[unit_id] = merged
        if merged.get("layer") == "entity" and old and (
            old.get("prompt") != merged.get("prompt") or old.get("refs") != merged.get("refs")
        ):
            changed_entities.add(unit_id)
    if changed_entities:
        for unit in old_units.values():
            if changed_entities.intersection(set(unit.get("depends_on", []))):
                unit["dirty"] = True
                unit["review_status"] = "pending"
                unit["approved_version"] = None
    for act_id, visual_arc in (arcs or {}).items():
        data.setdefault("acts", {}).setdefault(act_id, {"title": f"Act {act_id}"})["visual_arc"] = visual_arc
    save_manifest(slug, data, projects_root)
    return data


def known_asset_ids(data: dict[str, Any]) -> set[str]:
    ids = set(data.get("units", {}))
    entities = data.get("entities", {})
    for actor_id, actor in entities.get("actors", {}).items():
        ids.add(actor_id)
        ids.update(actor.get("anchors", []))
    for space_id, space in entities.get("spaces", {}).items():
        ids.add(space_id)
        if space.get("master_asset"):
            ids.add(space["master_asset"])
        ids.update(space.get("angle_plates", []))
    for prop_id, prop in entities.get("props", {}).items():
        ids.add(prop_id)
        if prop.get("anchor_asset"):
            ids.add(prop["anchor_asset"])
    return ids


def phase4_status(data: dict[str, Any]) -> tuple[bool, list[str]]:
    blockers: list[str] = []
    if not data.get("project", {}).get("script_locked"):
        blockers.append("script-not-locked")
    units = data.get("units", {})
    hero = units.get("HERO-LOOKDEV")
    if not hero or hero.get("review_status") != "approved" or hero.get("dirty"):
        blockers.append("HERO-LOOKDEV")
    elif hero.get("lint_status") != "PASS":
        blockers.append("HERO-LOOKDEV:lint")
    shots = [u for u in units.values() if u.get("layer") == "shot" and u.get("kind", "image") == "image"]
    if not shots:
        blockers.append("no-shot-keyframes")
    for unit in shots:
        if unit.get("review_status") != "approved" or unit.get("dirty") or not unit.get("approved_version"):
            blockers.append(str(unit.get("id")))
        elif unit.get("lint_status") != "PASS":
            blockers.append(f"{unit.get('id')}:lint")
    return not blockers, blockers


def set_review(
    slug: str,
    unit_id: str,
    status: str,
    version: str | None = None,
    note: str = "",
    fallback_route: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    if status not in {"approved", "revise", "fallback"}:
        raise ManifestError(f"Invalid review status: {status}")
    data = load_manifest(slug, projects_root)
    try:
        unit = data["units"][unit_id]
    except KeyError as exc:
        raise ManifestError(f"Unknown unit: {unit_id}") from exc
    if version and version not in {item.get("version") for item in unit.get("versions", [])}:
        raise ManifestError(f"Unknown version {version} for {unit_id}")
    if status == "approved" and not version:
        version = unit.get("versions", [{}])[-1].get("version") if unit.get("versions") else None
    if status == "approved" and not version:
        raise ManifestError("Approval requires an ingested version")
    unit["review_status"] = status
    unit["review_note"] = note
    unit["fallback_route"] = fallback_route if status == "fallback" else None
    unit["approved_version"] = version if status == "approved" else None
    unit["dirty"] = False if status == "approved" else unit.get("dirty", False)
    save_manifest(slug, data, projects_root)
    return data

