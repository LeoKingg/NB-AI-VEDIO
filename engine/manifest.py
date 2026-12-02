from __future__ import annotations

import json
import os
import re
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Iterable

from .registry import REGISTRY_ROOT, load_models, load_platforms
from .media import AUDIO_EXTS, IMAGE_EXTS, VIDEO_EXTS, Inventory, is_plain, project_inventory, valid_component, visible_output


REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECTS_ROOT = REPO_ROOT / "projects"
SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
UNIT_ID_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9_-]|\.(?!\.)){0,62}[A-Za-z0-9_-]?$")
ENTITY_GROUPS = {"actors", "spaces", "props"}
VALID_REVIEW_STATUSES = {"approved", "revise", "fallback"}
VALID_VIDEO_REVIEW_STATUSES = {"pending", "approved", "revise", "reshoot"}
VALID_FALLBACK_ROUTES = {"scribble", "nano-banana-2.1", "chatgpt-image", "bridge-to-seedream"}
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
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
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


def manifest_path(slug: str, projects_root: Path | None = None) -> Path:
    return sandbox_path(project_dir(slug, projects_root), "manifest.json")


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
    data.setdefault("project", {}).setdefault("fixed_style_sentence", "")
    data.setdefault("entities", {"actors": {}, "spaces": {}, "props": {}})
    for group in ENTITY_GROUPS:
        data["entities"].setdefault(group, {})
    data.setdefault("acts", {})
    data.setdefault("units", {})
    data.setdefault("video_reviews", {})
    data.setdefault("last_video_lint", None)
    data.setdefault("video_lint_by_file", {})
    return data


def save_manifest(slug: str, data: dict[str, Any], projects_root: Path | None = None) -> None:
    atomic_write_json(manifest_path(slug, projects_root), data)


def extract_fixed_style_sentence(script_text: str) -> str:
    """Extract the verbatim whole-film fixed style sentence from 01_script_pack.md."""
    for raw in script_text.splitlines():
        line = raw.strip()
        if "全片固定风格句" not in line:
            continue
        match = re.search(r"全片固定风格句[^：:]*[：:]\s*(.+)$", line)
        if not match:
            continue
        candidate = match.group(1).strip().strip("`").strip()
        if not candidate or candidate.startswith(("（例如", "(例如", "例如")):
            continue
        return candidate.strip("\"'“”` ")
    return ""


def normalize_act_id(act: str | None) -> str | None:
    if act is None:
        return None
    raw = str(act).strip()
    if not raw:
        return None
    match = re.fullmatch(r"(?:act|ep|e)?0*(\d+)", raw, re.IGNORECASE)
    if match:
        return f"{int(match.group(1)):02d}"
    return raw


def _validate_ref_audio_path(raw: Any) -> str | None:
    if raw is None:
        return None
    cleaned = str(raw).strip().replace("\\", "/")
    if not cleaned:
        return None
    if cleaned.startswith("/") or ".." in Path(cleaned).parts:
        raise ManifestError(f"Invalid ref_audio_path (must be project-relative without '..'): {raw!r}")
    return cleaned


def generate_project_slug(title: str = "", projects_root: Path | None = None) -> str:
    root = projects_root or PROJECTS_ROOT
    ascii_part = re.sub(r"[^a-zA-Z0-9]+", "_", title.strip()).strip("_").lower()[:28]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    base = f"{ascii_part}_{stamp}" if ascii_part and ascii_part[0].isalnum() else f"film_{stamp}"
    candidate = base[:60]
    suffix = 2
    while (root / candidate / "manifest.json").exists():
        candidate = f"{base[:54]}_{suffix}"
        suffix += 1
    return candidate


def project_directories(projects_root: Path | None = None) -> Iterable[Path]:
    root = projects_root or PROJECTS_ROOT
    for child in sorted(root.iterdir()) if root.is_dir() else ():
        if not SLUG_RE.fullmatch(child.name) or not valid_component(child.name) or not is_plain(child):
            continue
        mpath = child / "manifest.json"
        if is_plain(mpath) and mpath.is_file():
            yield child


def has_script_body(lines: Iterable[str]) -> bool:
    return any(line.strip() and not line.lstrip().startswith("#") for line in lines)


def _gallery_progress(root: Path, data: dict[str, Any], files: Inventory) -> dict[str, Any]:
    # A shot may contain multiple keyframes. All its slots must be approved.
    shots: dict[tuple[str, str], list[bool]] = {}
    covers: list[tuple[int, int, str]] = []
    hero_approved = False
    script_body = False
    if "01_script_pack.md" in files:
        try:
            with sandbox_path(root, "01_script_pack.md").open(encoding="utf-8-sig") as script:
                script_body = has_script_body(script)
        except (OSError, UnicodeError, ManifestError):
            pass  # An unreadable draft must not prevent other projects from opening.
    for uid, unit in data.get("units", {}).items():
        approved = unit.get("approved_version") if unit.get("review_status") == "approved" and not unit.get("dirty") else None
        has_approved = False
        for record in unit.get("versions") or []:
            rel = str(record.get("file") or "").replace("\\", "/")
            if rel not in files or Path(rel).suffix.lower() not in IMAGE_EXTS:
                continue
            approved_record = bool(approved and approved == record.get("version"))
            has_approved |= approved_record
            priority = 3 if approved_record and uid == "HERO-LOOKDEV" else 2 if approved_record else 1
            covers.append((priority, files[rel][0], rel))
        if uid == "HERO-LOOKDEV":
            hero_approved = has_approved
        if unit.get("layer") == "shot" and unit.get("kind", "image") == "image":
            key = (normalize_act_id(unit.get("act")) or "", str(unit.get("shot_id") or uid))
            shots.setdefault(key, []).append(has_approved)
    video_count = final_count = ref_count = 0
    for rel, (stamp, _) in files.items():
        path = Path(rel)
        if path.suffix.lower() in VIDEO_EXTS:
            if path.parts[0] == "out" and visible_output(Path(*path.parts[1:])):
                video_count += 1
                if path.parent.as_posix() == "out":
                    final_count += 1
            elif path.parent.as_posix() == "reference":
                ref_count += 1
        elif path.suffix.lower() in IMAGE_EXTS:
            if rel.startswith("assets/generated/"):
                covers.append((1, stamp, rel))
            elif path.parent.as_posix() == "reference/moodboard":
                covers.append((0, stamp, rel))
            elif path.parent.as_posix() == "reference/contact" and path.name.startswith("contact_sheet"):
                covers.append((-1, stamp, rel))
    latest = max((stamp for stamp, _ in files.values()), default=0)
    return {
        "cover_file": max(covers)[2] if covers else None,
        "has_script_body": script_body,
        "hero_approved": hero_approved,
        "final_count": final_count,
        "shot_count": len(shots),
        "approved_shots": sum(all(slots) for slots in shots.values()),
        "video_count": video_count,
        "ref_video_count": ref_count,
        "phase4_ready": phase4_status(data, project_root=root)[0],
        "updated_at": datetime.fromtimestamp(latest / 1e9, timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def list_projects(projects_root: Path | None = None, *, inventories: dict[str, Inventory] | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for child in project_directories(projects_root):
        try:
            data = load_manifest(child.name, projects_root)
        except (OSError, ManifestError):
            continue
        proj = data.get("project") or {}
        items.append(
            {
                "slug": child.name,
                "title": str(proj.get("title") or child.name),
                "platform": str(proj.get("platform") or "douyin-9x16"),
                "default_image_model": str(proj.get("default_image_model") or "seedream-5.5"),
                "script_locked": bool(proj.get("script_locked")),
                "unit_count": len(data.get("units") or {}),
                "created_at": str(proj.get("created_at") or ""),
                **_gallery_progress(child, data, project_inventory(child) if inventories is None else inventories.get(child.name, {})),
            }
        )
    items.sort(key=lambda item: (item["updated_at"], item["slug"]), reverse=True)
    return items


def rename_project(slug: str, title: str, projects_root: Path | None = None) -> dict[str, Any]:
    if not isinstance(title, str) or not title.strip():
        raise ManifestError("请填写剧目名称")
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        data["project"]["title"] = title.strip()
        save_manifest(slug, data, projects_root)
        return data


def update_project_config(
    slug: str,
    *,
    image_model: str | None = None,
    video_model: str | None = None,
    platform: str | None = None,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Update project-level default image/video model or platform atomically."""
    if image_model is None and video_model is None and platform is None:
        raise ManifestError("At least one of image_model, video_model, or platform must be provided")
    _validate_project_choices(
        platform=platform,
        image_model=image_model,
        video_model=video_model,
        registry_root=registry_root,
        require_known_video=True,
    )
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        proj = data.setdefault("project", {})
        if image_model is not None:
            proj["default_image_model"] = image_model
        if video_model is not None:
            proj["default_video_model"] = video_model
        if platform is not None:
            proj["platform"] = platform
        save_manifest(slug, data, projects_root)
        return data


def delete_project(slug: str, projects_root: Path | None = None) -> None:
    with MANIFEST_LOCK:
        load_manifest(slug, projects_root)
        root = project_dir(slug, projects_root)
        # Detach the whole project in one filesystem operation before removing its contents.
        with tempfile.TemporaryDirectory(prefix=".deleted-", dir=root.parent) as staging:
            root.rename(Path(staging) / slug)


def bind_actor_audio(slug: str, actor_id: str, relative: str, projects_root: Path | None = None) -> dict[str, Any]:
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        actor = data["entities"]["actors"].get(validate_unit_id(actor_id))
        if actor is None:
            raise ManifestError("未找到要绑定干声的角色")
        file = sandbox_path(project_dir(slug, projects_root), relative)
        if not relative.startswith("assets/audio/") or file.suffix.lower() not in AUDIO_EXTS or not file.is_file():
            raise ManifestError("未找到剧目干声文件")
        actor.setdefault("voice_profile", {"tone_notes": ""})["ref_audio_path"] = relative
        save_manifest(slug, data, projects_root)
        return data


def _validate_project_choices(
    *,
    platform: str | None = None,
    image_model: str | None = None,
    video_model: str | None = None,
    registry_root: Path | None = None,
    require_known_video: bool = False,
) -> None:
    root = registry_root or REGISTRY_ROOT
    if platform is not None and platform not in load_platforms(root):
        raise ManifestError(f"Unknown platform: {platform}")
    if image_model is None and video_model is None:
        return
    models = load_models(root)
    if image_model is not None:
        if image_model not in models:
            raise ManifestError(f"Unknown image model: {image_model}")
        if models[image_model].get("category") not in (None, "image"):
            raise ManifestError(f"Model is not an image model: {image_model}")
        if models[image_model].get("status", "active") != "active":
            raise ManifestError(f"Image model is not active: {image_model}")
    if video_model is not None:
        if video_model not in models:
            if require_known_video:
                raise ManifestError(f"Unknown video model: {video_model}")
        elif models[video_model].get("category") != "video" or models[video_model].get("status", "active") != "active":
            raise ManifestError(f"Video model is not active: {video_model}")


def init_project(
    slug: str,
    title: str,
    platform: str = "douyin-9x16",
    image_model: str = "seedream-5.5",
    projects_root: Path | None = None,
    registry_root: Path | None = None,
    video_model: str = "seedance-2.5",
) -> dict[str, Any]:
    _validate_project_choices(
        platform=platform,
        image_model=image_model,
        video_model=video_model,
        registry_root=registry_root,
        require_known_video=False,
    )
    directory = project_dir(slug, projects_root)
    if (directory / "manifest.json").exists():
        raise ManifestError(f"Project already exists: {slug}")
    for child in (
        "inbox",
        "assets/generated",
        "assets/markups",
        "assets/audio",
        "reference/moodboard",
        "shots",
        "out",
        "exports",
    ):
        (directory / child).mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {
        "schema_version": "1.0",
        "project": {
            "slug": slug,
            "title": title,
            "platform": platform,
            "default_image_model": image_model,
            "default_video_model": video_model,
            "fixed_style_sentence": "",
            "created_at": utcnow(),
            "script_locked": False,
            "script_locked_at": None,
        },
        "entities": {"actors": {}, "spaces": {}, "props": {}},
        "acts": {},
        "units": {},
        "last_lint": None,
        "video_reviews": {},
        "last_video_lint": None,
        "video_lint_by_file": {},
    }
    save_manifest(slug, data, projects_root)
    script = directory / "01_script_pack.md"
    script.write_text(f"# 《{title}》拍摄定稿剧本包\n\n", encoding="utf-8")
    return data


def lock_script(
    slug: str,
    projects_root: Path | None = None,
    fixed_style_sentence: str | None = None,
) -> dict[str, Any]:
    with MANIFEST_LOCK:
        directory = project_dir(slug, projects_root)
        script = directory / "01_script_pack.md"
        try:
            body = script.read_text(encoding="utf-8-sig")
        except FileNotFoundError as exc:
            raise ManifestError("01_script_pack.md does not exist") from exc
        if not has_script_body(body.splitlines()):
            raise ManifestError("01_script_pack.md has no script content")
        data = load_manifest(slug, projects_root)
        from .script_workshop import check_entry_a_lock_gate
        check_entry_a_lock_gate(directory, data, body)
        data["project"]["script_locked"] = True
        data["project"]["script_locked_at"] = utcnow()
        extracted = fixed_style_sentence.strip() if fixed_style_sentence is not None else extract_fixed_style_sentence(body)
        if extracted:
            data["project"]["fixed_style_sentence"] = extracted
        save_manifest(slug, data, projects_root)
        return data


def _merge_entity(existing: dict[str, Any] | None, incoming: dict[str, Any], group: str) -> dict[str, Any]:
    merged = deepcopy(existing) if existing else {}
    if group == "actors":
        merged.setdefault("name", incoming.get("name", ""))
        merged.setdefault("anchors", [])
        merged.setdefault("voice_profile", {"tone_notes": "", "ref_audio_path": None})
        if "name" in incoming and incoming["name"]:
            merged["name"] = str(incoming["name"])
        if "anchors" in incoming and incoming["anchors"] is not None:
            merged["anchors"] = [str(item) for item in incoming["anchors"]]
        voice = incoming.get("voice_profile")
        if isinstance(voice, dict):
            if "tone_notes" in voice and voice["tone_notes"] is not None:
                merged["voice_profile"]["tone_notes"] = str(voice["tone_notes"])
            if "ref_audio_path" in voice:
                merged["voice_profile"]["ref_audio_path"] = _validate_ref_audio_path(voice["ref_audio_path"])
        if "tone_notes" in incoming and incoming["tone_notes"] is not None:
            merged["voice_profile"]["tone_notes"] = str(incoming["tone_notes"])
        if "ref_audio_path" in incoming:
            merged["voice_profile"]["ref_audio_path"] = _validate_ref_audio_path(incoming["ref_audio_path"])
    elif group == "spaces":
        merged.setdefault("name", incoming.get("name", ""))
        merged.setdefault("master_asset", None)
        merged.setdefault("angle_plates", [])
        if "name" in incoming and incoming["name"]:
            merged["name"] = str(incoming["name"])
        if "master_asset" in incoming:
            merged["master_asset"] = incoming["master_asset"]
        if "angle_plates" in incoming and incoming["angle_plates"] is not None:
            merged["angle_plates"] = [str(item) for item in incoming["angle_plates"]]
    elif group == "props":
        merged.setdefault("name", incoming.get("name", ""))
        merged.setdefault("anchor_asset", None)
        merged.setdefault("states", {})
        if "name" in incoming and incoming["name"]:
            merged["name"] = str(incoming["name"])
        if "anchor_asset" in incoming:
            merged["anchor_asset"] = incoming["anchor_asset"]
        if isinstance(incoming.get("states"), dict):
            merged["states"].update({str(k): str(v) for k, v in incoming["states"].items()})
    return merged


def upsert_entity(
    slug: str,
    group: str,
    entity_id: str,
    payload: dict[str, Any],
    projects_root: Path | None = None,
) -> dict[str, Any]:
    if group not in ENTITY_GROUPS:
        raise ManifestError(f"Unknown entity group: {group} (expected actors, spaces, or props)")
    clean_id = validate_unit_id(entity_id)
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        bucket = data["entities"].setdefault(group, {})
        bucket[clean_id] = _merge_entity(bucket.get(clean_id), payload, group)
        save_manifest(slug, data, projects_root)
        return data


def _mark_dependents_dirty(units: dict[str, dict[str, Any]], changed_ids: set[str]) -> list[str]:
    affected: list[str] = []
    if not changed_ids:
        return affected
    for uid, unit in units.items():
        if uid in changed_ids:
            continue
        deps = set(unit.get("depends_on") or []) | set(unit.get("refs") or [])
        if changed_ids.intersection(deps):
            unit["dirty"] = True
            unit["review_status"] = "pending"
            unit["approved_version"] = None
            affected.append(uid)
    return affected


def _preserve_runtime_fields(incoming: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    merged = deepcopy(incoming)
    defaults: dict[str, Any] = {
        "layer": "shot",
        "kind": "image",
        "refs": [],
        "depends_on": list(merged.get("refs") or []),
        "aux_inputs": [],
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
        # Preserve runtime-uploaded scribble markups while keeping any explicitly declared aux_inputs.
        preserved_aux = list(old.get("aux_inputs") or [])
        for item in merged.get("aux_inputs") or []:
            if item not in preserved_aux:
                preserved_aux.append(item)
        merged["aux_inputs"] = preserved_aux
        visual_unchanged = (
            old.get("prompt") == merged.get("prompt")
            and old.get("prompt_cn") == merged.get("prompt_cn")
            and old.get("refs") == merged.get("refs")
            and old.get("model") == merged.get("model")
            and old.get("aspect_ratio") == merged.get("aspect_ratio")
            and old.get("resolution") == merged.get("resolution")
        )
        meta_unchanged = (
            old.get("state_tags") == merged.get("state_tags")
            and old.get("layer") == merged.get("layer")
            and old.get("entity_group") == merged.get("entity_group")
            and old.get("entity_id") == merged.get("entity_id")
            and old.get("depends_on") == merged.get("depends_on")
            and old.get("speaker_id") == merged.get("speaker_id")
            and old.get("shot_id") == merged.get("shot_id")
            and old.get("keyframe_slot") == merged.get("keyframe_slot")
            and old.get("planned_camera_move") == merged.get("planned_camera_move")
        )
        if visual_unchanged:
            merged["dirty"] = bool(old.get("dirty", False))
            merged["lint_status"] = old.get("lint_status", "UNRUN") if meta_unchanged else "UNRUN"
        else:
            merged["dirty"] = True if old.get("approved_version") else bool(old.get("dirty", False))
            merged["lint_status"] = "UNRUN"
    return merged


def _auto_link_unit_to_entity(data: dict[str, Any], unit: dict[str, Any]) -> None:
    if unit.get("layer") != "entity":
        return
    group = str(unit.get("entity_group") or "").strip()
    entity_id = str(unit.get("entity_id") or "").strip()
    if group not in ENTITY_GROUPS or not entity_id:
        return
    clean_entity_id = validate_unit_id(entity_id)
    bucket = data["entities"].setdefault(group, {})
    existing = bucket.get(clean_entity_id)
    uid = unit["id"]
    if group == "actors":
        entry = _merge_entity(existing, {"name": existing.get("name", clean_entity_id) if existing else clean_entity_id}, "actors")
        if uid not in entry["anchors"]:
            entry["anchors"].append(uid)
        bucket[clean_entity_id] = entry
    elif group == "spaces":
        entry = _merge_entity(existing, {"name": existing.get("name", clean_entity_id) if existing else clean_entity_id}, "spaces")
        if "MASTER" in uid.upper() and not entry.get("master_asset"):
            entry["master_asset"] = uid
        elif uid != entry.get("master_asset") and uid not in entry["angle_plates"]:
            entry["angle_plates"].append(uid)
        bucket[clean_entity_id] = entry
    elif group == "props":
        entry = _merge_entity(existing, {"name": existing.get("name", clean_entity_id) if existing else clean_entity_id}, "props")
        if not entry.get("anchor_asset"):
            entry["anchor_asset"] = uid
        bucket[clean_entity_id] = entry


def sync_units(
    slug: str,
    units: Iterable[dict[str, Any]],
    arcs: dict[str, list[str]] | None = None,
    projects_root: Path | None = None,
    entities: Iterable[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        if not data["project"].get("script_locked"):
            raise ManifestError("Script must be locked before syncing storyboard prompts")
        for entity in entities or ():
            group = str(entity.get("group", "")).strip()
            eid = validate_unit_id(str(entity.get("id", "")))
            if group not in ENTITY_GROUPS:
                raise ManifestError(f"Unknown entity group for {eid}: {group}")
            bucket = data["entities"].setdefault(group, {})
            bucket[eid] = _merge_entity(bucket.get(eid), entity, group)
        old_units = data.setdefault("units", {})
        changed_entities: set[str] = set()
        for incoming in units:
            unit_id = validate_unit_id(str(incoming.get("id", "")))
            normalized = deepcopy(incoming)
            normalized["id"] = unit_id
            if not normalized.get("model"):
                normalized["model"] = data["project"].get("default_image_model")
            old = old_units.get(unit_id)
            merged = _preserve_runtime_fields(normalized, old)
            old_units[unit_id] = merged
            _auto_link_unit_to_entity(data, merged)
            if merged.get("layer") in {"entity", "hero"} and old and (
                old.get("prompt") != merged.get("prompt")
                or old.get("refs") != merged.get("refs")
                or old.get("model") != merged.get("model")
            ):
                changed_entities.add(unit_id)
        _mark_dependents_dirty(old_units, changed_entities)
        for act_id, visual_arc in (arcs or {}).items():
            act_key = str(act_id)
            data.setdefault("acts", {}).setdefault(act_key, {"title": f"Act {act_key}"})["visual_arc"] = visual_arc
        save_manifest(slug, data, projects_root)
        return data


def abstract_entity_ids(data: dict[str, Any]) -> set[str]:
    entities = data.get("entities", {})
    ids: set[str] = set()
    for group in ENTITY_GROUPS:
        ids.update((entities.get(group) or {}).keys())
    return ids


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


def _approved_file_missing(unit: dict[str, Any], project_root: Path | None) -> bool:
    if project_root is None:
        return False
    approved = unit.get("approved_version")
    record = next((item for item in unit.get("versions", []) if item.get("version") == approved), None)
    if not record or not record.get("file"):
        return True
    base = project_root.resolve()
    target = (base / str(record["file"])).resolve()
    return (target != base and base not in target.parents) or not target.is_file()


def resolve_approved_unit_file(
    data: dict[str, Any],
    unit_id: str,
    project_root: Path | None = None,
    *,
    require_lint_pass: bool = True,
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """Resolve a manifest unit ID to its approved assets/generated file path.

    Returns (unit, rel_file, error_code) where error_code is None on success.
    """
    unit = (data.get("units") or {}).get(unit_id)
    if unit is None:
        return None, None, "missing"
    approved = unit.get("approved_version")
    if unit.get("review_status") != "approved" or not approved:
        return unit, None, "not-approved"
    if unit.get("dirty"):
        return unit, None, "dirty"
    if require_lint_pass and unit.get("lint_status") != "PASS":
        return unit, None, "lint"
    record = next((item for item in unit.get("versions", []) if item.get("version") == approved), None)
    if not record or not record.get("file"):
        return unit, None, "file-missing"
    rel_file = str(record["file"]).replace("\\", "/")
    if project_root is not None:
        base = project_root.resolve()
        target = (base / rel_file).resolve()
        if (target != base and base not in target.parents) or not target.is_file():
            return unit, None, "file-missing"
    return unit, rel_file, None


def find_unit_by_approved_file(
    data: dict[str, Any],
    rel_path: str,
) -> dict[str, Any] | None:
    cleaned = rel_path.strip().replace("\\", "/").lstrip("./")
    for unit in (data.get("units") or {}).values():
        approved = unit.get("approved_version")
        if not approved:
            continue
        record = next((item for item in unit.get("versions", []) if item.get("version") == approved), None)
        if record and str(record.get("file") or "").replace("\\", "/").lstrip("./") == cleaned:
            return unit
    return None


def _unit_blocker(uid: str, unit: dict[str, Any], project_root: Path | None) -> str | None:
    if unit.get("review_status") != "approved" or unit.get("dirty") or not unit.get("approved_version"):
        return uid
    if unit.get("lint_status") != "PASS":
        return f"{uid}:lint"
    if _approved_file_missing(unit, project_root):
        return f"{uid}:file-missing"
    return None


def phase4_status(
    data: dict[str, Any],
    project_root: Path | None = None,
    act: str | None = None,
) -> tuple[bool, list[str]]:
    blockers: list[str] = []
    if not data.get("project", {}).get("script_locked"):
        blockers.append("script-not-locked")
    units = data.get("units", {})
    hero = units.get("HERO-LOOKDEV")
    if not hero:
        blockers.append("HERO-LOOKDEV")
    else:
        hero_blocker = _unit_blocker("HERO-LOOKDEV", hero, project_root)
        if hero_blocker:
            blockers.append(hero_blocker)
    target_act = normalize_act_id(act) if act is not None else None
    shots = [
        u
        for u in units.values()
        if u.get("layer") == "shot"
        and u.get("kind", "image") == "image"
        and (target_act is None or normalize_act_id(u.get("act")) == target_act)
    ]
    if not shots:
        blockers.append(f"no-shot-keyframes:{target_act}" if target_act else "no-shot-keyframes")

    # Collect transitive upstream entity dependencies strictly needed by the selected act's shots (plus HERO).
    required_entities: list[str] = []
    seen_deps: set[str] = set()
    queue: list[str] = []
    for unit in shots:
        queue.extend(str(r) for r in (unit.get("refs") or []))
        queue.extend(str(r) for r in (unit.get("depends_on") or []))
    if hero:
        queue.extend(str(r) for r in (hero.get("refs") or []))
        queue.extend(str(r) for r in (hero.get("depends_on") or []))
    while queue:
        dep_id = queue.pop(0)
        if not dep_id or dep_id in seen_deps:
            continue
        seen_deps.add(dep_id)
        dep_unit = units.get(dep_id)
        if dep_unit is None:
            continue
        if dep_unit.get("layer") == "entity":
            required_entities.append(dep_id)
        queue.extend(str(r) for r in (dep_unit.get("refs") or []))
        queue.extend(str(r) for r in (dep_unit.get("depends_on") or []))

    for eid in sorted(required_entities):
        ent_blocker = _unit_blocker(eid, units[eid], project_root)
        if ent_blocker and ent_blocker not in blockers:
            blockers.append(ent_blocker)

    for unit in shots:
        uid = str(unit.get("id"))
        shot_blocker = _unit_blocker(uid, unit, project_root)
        if shot_blocker and shot_blocker not in blockers:
            blockers.append(shot_blocker)
    return not blockers, blockers


def phase4_by_act(
    data: dict[str, Any],
    project_root: Path | None = None,
) -> dict[str, dict[str, Any]]:
    act_keys: set[str] = set()
    for unit in (data.get("units") or {}).values():
        if unit.get("layer") == "shot" and unit.get("kind", "image") == "image":
            norm = normalize_act_id(unit.get("act"))
            if norm:
                act_keys.add(norm)
    for raw_act in (data.get("acts") or {}).keys():
        norm = normalize_act_id(raw_act)
        if norm:
            act_keys.add(norm)
    result: dict[str, dict[str, Any]] = {}
    for act_key in sorted(act_keys):
        ready, blockers = phase4_status(data, project_root=project_root, act=act_key)
        result[act_key] = {"ready": ready, "blockers": blockers}
    return result


def set_review(
    slug: str,
    unit_id: str,
    status: str,
    version: str | None = None,
    note: str = "",
    fallback_route: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    if status not in VALID_REVIEW_STATUSES:
        raise ManifestError(f"Invalid review status: {status}")
    if status == "fallback" and fallback_route is not None and fallback_route not in VALID_FALLBACK_ROUTES:
        raise ManifestError(f"Invalid fallback route: {fallback_route}")
    with MANIFEST_LOCK:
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
        previous_approved = unit.get("approved_version")
        unit["review_status"] = status
        unit["review_note"] = note
        unit["fallback_route"] = fallback_route if status == "fallback" else None
        unit["approved_version"] = version if status == "approved" else None
        unit["dirty"] = False if status == "approved" else unit.get("dirty", False)
        # If an upstream entity/hero switches to a new approved version, mark downstream dependents dirty.
        if (
            status == "approved"
            and unit.get("layer") in {"entity", "hero"}
            and previous_approved is not None
            and previous_approved != version
        ):
            _mark_dependents_dirty(data["units"], {unit_id})
        save_manifest(slug, data, projects_root)
        return data


def set_video_review(
    slug: str,
    clip_id: str,
    status: str,
    note: str = "",
    projects_root: Path | None = None,
    *,
    media_version: str | None = None,
) -> dict[str, Any]:
    cleaned_id = str(clip_id or "").strip().strip("/")
    if not cleaned_id or not all(valid_component(part) for part in cleaned_id.split("/")):
        raise ManifestError(f"Invalid video clip id: {clip_id!r}")
    if status not in VALID_VIDEO_REVIEW_STATUSES:
        raise ManifestError(f"Invalid video review status: {status}")
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        reviews = data.setdefault("video_reviews", {})
        reviews[cleaned_id] = {
            "clip_id": cleaned_id,
            "status": status,
            "note": str(note or "").strip(),
            "updated_at": utcnow(),
        }
        if media_version is not None:
            reviews[cleaned_id]["media_version"] = media_version
        save_manifest(slug, data, projects_root)
        return data

