from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .registry import REGISTRY_ROOT, load_models, load_platforms
from .media import AUDIO_EXTS, IMAGE_EXTS, VIDEO_EXTS, Inventory, is_plain, project_inventory, valid_component, visible_output


from . import storage
from .storage import (
    MANIFEST_LOCK,
    ManifestError,
    SLUG_RE,
    atomic_write_json,
    project_dir,
    sandbox_path,
    utcnow,
    validate_unit_id,
)


ENTITY_GROUPS = {"actors", "spaces", "props"}
VALID_REVIEW_STATUSES = {"approved", "revise", "fallback"}
VALID_VIDEO_REVIEW_STATUSES = {"pending", "approved", "revise", "audio_only", "reshoot", "fallback_still"}
VALID_FALLBACK_ROUTES = {"scribble", "gflow-nano-banana", "nano-banana-3", "seedream-5.5", "nano-banana-2.1", "chatgpt-image", "bridge-to-seedream"}
VALID_BUDGET_TRACKS = {"free_preview", "paid_hq"}
VALID_GENRE_TRACKS = {"boutique_short", "serial_drama"}
VALID_STYLE_MODES = {"realistic", "comic"}
VALID_ASSET_TIERS = {"A", "B"}
VALID_VIDEO_BLIND_AUDIT_STATUSES = {"UNRUN", "PASS", "FAIL"}
VALID_TRIAL_STATUSES = {"active", "archived", "promoted"}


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
    proj = data.setdefault("project", {})
    proj.setdefault("fixed_style_sentence", "")
    if not proj.get("budget_track"):
        inferred_model = str(proj.get("default_image_model") or "").strip().lower()
        proj["budget_track"] = "free_preview" if inferred_model in {"nano-banana-3", "nano-banana-2.1"} else "paid_hq"
    proj.setdefault("genre_track", "boutique_short")
    proj.setdefault("style_mode", "realistic")
    proj.setdefault(
        "style_layers",
        {
            "base_imaging_zh": str(proj.get("fixed_style_sentence") or ""),
            "base_imaging_en": "",
            "scene_moods": {},
        },
    )
    proj.setdefault("inherited_from_project", None)
    proj.setdefault("base_inherited", False)
    data.setdefault("entities", {"actors": {}, "spaces": {}, "props": {}})
    for group in ENTITY_GROUPS:
        bucket = data["entities"].setdefault(group, {})
        if isinstance(bucket, dict):
            for ent in bucket.values():
                if isinstance(ent, dict):
                    ent.setdefault("tier", "A")
                    if group == "actors":
                        vp = ent.setdefault("voice_profile", {"tone_notes": "", "ref_audio_path": None})
                        if isinstance(vp, dict):
                            vp.setdefault("locked", False)
    data.setdefault("acts", {})
    units = data.setdefault("units", {})
    if isinstance(units, dict):
        for uid, unit in units.items():
            if isinstance(unit, dict) and unit.get("layer") == "shot":
                unit.setdefault("shot_uid", uid)
    data.setdefault("video_reviews", {})
    data.setdefault("video_qa", {})
    data.setdefault("last_video_lint", None)
    data.setdefault("video_lint_by_file", {})
    data.setdefault("video_blind_audits", {})
    data.setdefault("video_versions", {})
    data.setdefault("deliveries", {})
    data.setdefault("trial_acts", {})
    data.setdefault(
        "treatments",
        {"proposals": [], "selected_id": None, "mix_note": "", "confirmed_at": None},
    )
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
    root = projects_root or storage.PROJECTS_ROOT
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
    root = projects_root or storage.PROJECTS_ROOT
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
            if unit.get("trial_status") in {"archived", "promoted"}:
                continue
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
                "budget_track": str(proj.get("budget_track") or "free_preview"),
                "genre_track": str(proj.get("genre_track") or "boutique_short"),
                "style_mode": str(proj.get("style_mode") or "realistic"),
                "default_image_model": str(proj.get("default_image_model") or "nano-banana-3"),
                "default_thinking_level": str(proj.get("default_thinking_level") or "high"),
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


def _validate_track_choices(
    *,
    budget_track: str | None = None,
    genre_track: str | None = None,
    style_mode: str | None = None,
) -> None:
    if budget_track is not None and budget_track not in VALID_BUDGET_TRACKS:
        raise ManifestError(f"Unknown budget_track: {budget_track}")
    if genre_track is not None and genre_track not in VALID_GENRE_TRACKS:
        raise ManifestError(f"Unknown genre_track: {genre_track}")
    if style_mode is not None and style_mode not in VALID_STYLE_MODES:
        raise ManifestError(f"Unknown style_mode: {style_mode}")


def update_project_config(
    slug: str,
    *,
    image_model: str | None = None,
    video_model: str | None = None,
    platform: str | None = None,
    budget_track: str | None = None,
    genre_track: str | None = None,
    style_mode: str | None = None,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Update project-level default image/video model, platform, or tracks atomically."""
    if all(v is None for v in (image_model, video_model, platform, budget_track, genre_track, style_mode)):
        raise ManifestError("At least one of image_model, video_model, platform, or track options must be provided")
    _validate_track_choices(budget_track=budget_track, genre_track=genre_track, style_mode=style_mode)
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
        if budget_track is not None:
            proj["budget_track"] = budget_track
        if genre_track is not None:
            proj["genre_track"] = genre_track
        if style_mode is not None:
            proj["style_mode"] = style_mode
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
    image_model: str | None = None,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
    video_model: str = "seedance-2.5",
    budget_track: str = "free_preview",
    genre_track: str = "boutique_short",
    style_mode: str = "realistic",
    inherit_from: str | None = None,
) -> dict[str, Any]:
    _validate_track_choices(budget_track=budget_track, genre_track=genre_track, style_mode=style_mode)
    resolved_image_model = image_model or ("nano-banana-3" if budget_track == "free_preview" else "seedream-5.5")
    _validate_project_choices(
        platform=platform,
        image_model=resolved_image_model,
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
            "budget_track": budget_track,
            "genre_track": genre_track,
            "style_mode": style_mode,
            "default_image_model": resolved_image_model,
            "default_thinking_level": "high",
            "default_video_model": video_model,
            "fixed_style_sentence": "",
            "style_layers": {"base_imaging_zh": "", "base_imaging_en": "", "scene_moods": {}},
            "inherited_from_project": None,
            "base_inherited": False,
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
        "video_blind_audits": {},
        "video_versions": {},
        "deliveries": {},
        "trial_acts": {},
        "treatments": {"proposals": [], "selected_id": None, "mix_note": "", "confirmed_at": None},
    }
    save_manifest(slug, data, projects_root)
    storage.write_script(directory, f"# 《{title}》拍摄定稿剧本包\n\n")
    if inherit_from:
        data = inherit_visual_base(slug, inherit_from, projects_root=projects_root)
    return data


def _merge_entity(existing: dict[str, Any] | None, incoming: dict[str, Any], group: str) -> dict[str, Any]:
    merged = deepcopy(existing) if existing else {}
    tier = str(incoming.get("tier") or merged.get("tier") or "A").strip().upper()
    if tier not in VALID_ASSET_TIERS:
        raise ManifestError(f"Invalid asset tier: {tier!r} (expected A or B)")
    merged["tier"] = tier
    if group == "actors":
        merged.setdefault("name", incoming.get("name", ""))
        merged.setdefault("anchors", [])
        merged.setdefault("voice_profile", {"tone_notes": "", "ref_audio_path": None, "locked": False})
        merged["voice_profile"].setdefault("locked", False)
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
            if "locked" in voice:
                merged["voice_profile"]["locked"] = bool(voice["locked"])
        if "tone_notes" in incoming and incoming["tone_notes"] is not None:
            merged["voice_profile"]["tone_notes"] = str(incoming["tone_notes"])
        if "ref_audio_path" in incoming:
            merged["voice_profile"]["ref_audio_path"] = _validate_ref_audio_path(incoming["ref_audio_path"])
        if "voice_locked" in incoming and incoming["voice_locked"] is not None:
            merged["voice_profile"]["locked"] = bool(incoming["voice_locked"])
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


def lock_actor_voice(
    slug: str,
    actor_id: str,
    *,
    tone_notes: str | None = None,
    ref_audio_path: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Lock an actor's voice tone description and/or dry audio anchor at Gate 2."""
    clean_id = validate_unit_id(actor_id)
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        actor = (data.get("entities") or {}).get("actors", {}).get(clean_id)
        if actor is None:
            raise ManifestError(f"未找到角色实体：{clean_id}")
        vp = actor.setdefault("voice_profile", {"tone_notes": "", "ref_audio_path": None, "locked": False})
        if tone_notes is not None:
            vp["tone_notes"] = str(tone_notes).strip()
        if ref_audio_path is not None:
            checked = _validate_ref_audio_path(ref_audio_path)
            if checked:
                file = sandbox_path(project_dir(slug, projects_root), checked)
                if not file.is_file():
                    raise ManifestError(f"参考干声文件不存在：{checked}")
            vp["ref_audio_path"] = checked
        if not str(vp.get("tone_notes") or "").strip() and not str(vp.get("ref_audio_path") or "").strip():
            raise ManifestError(f"锁定角色 {clean_id} 声线前，请先填写声线文字特征（tone_notes）或绑定干声文件")
        vp["locked"] = True
        vp["locked_at"] = utcnow()
        save_manifest(slug, data, projects_root)
        return data


def gate2_audio_readiness(data: dict[str, Any]) -> tuple[bool, list[str]]:
    """Verify every A-tier actor has a tone anchor or reference dry audio before Gate 2 completes."""
    actors = (data.get("entities") or {}).get("actors") or {}
    missing: list[str] = []
    for aid, actor in sorted(actors.items()):
        if not isinstance(actor, dict) or str(actor.get("tier") or "A").upper() == "B":
            continue
        vp = actor.get("voice_profile") or {}
        if not str(vp.get("tone_notes") or "").strip() and not str(vp.get("ref_audio_path") or "").strip():
            missing.append(aid)
    return not missing, missing


def inherit_visual_base(
    slug: str,
    source_slug: str,
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Inherit approved Gate-2 visual & voice base from an earlier episode/project into a sequel."""
    with MANIFEST_LOCK:
        src_data = load_manifest(source_slug, projects_root)
        dst_data = load_manifest(slug, projects_root)
        src_root = project_dir(source_slug, projects_root)
        dst_root = project_dir(slug, projects_root)
        if source_slug == slug:
            raise ManifestError("不能继承项目自身底座")

        src_proj = src_data.get("project") or {}
        dst_proj = dst_data.setdefault("project", {})
        dst_proj["fixed_style_sentence"] = src_proj.get("fixed_style_sentence") or ""
        dst_proj["style_layers"] = deepcopy(
            src_proj.get("style_layers")
            or {"base_imaging_zh": dst_proj["fixed_style_sentence"], "base_imaging_en": "", "scene_moods": {}}
        )
        if src_proj.get("director_palette"):
            dst_proj["director_palette"] = deepcopy(src_proj["director_palette"])
        if src_proj.get("jianying_music"):
            dst_proj["jianying_music"] = deepcopy(src_proj["jianying_music"])
        if src_proj.get("style_mode"):
            dst_proj["style_mode"] = src_proj["style_mode"]
        dst_proj["inherited_from_project"] = source_slug
        dst_proj["base_inherited"] = True

        src_treat = src_data.get("treatments") or {}
        if src_treat.get("selected_id"):
            dst_data["treatments"] = {
                **deepcopy(src_treat),
                "inherited_from": source_slug,
            }

        # Copy entities and referenced dry audio files.
        for group in ENTITY_GROUPS:
            src_bucket = (src_data.get("entities") or {}).get(group) or {}
            dst_bucket = dst_data["entities"].setdefault(group, {})
            for eid, ent in src_bucket.items():
                if not isinstance(ent, dict):
                    continue
                cloned = deepcopy(ent)
                if group == "actors":
                    ref_audio = str((cloned.get("voice_profile") or {}).get("ref_audio_path") or "").strip()
                    if ref_audio:
                        src_audio = sandbox_path(src_root, ref_audio)
                        dst_audio = sandbox_path(dst_root, ref_audio)
                        if src_audio.is_file():
                            dst_audio.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(src_audio, dst_audio)
                dst_bucket[eid] = _merge_entity(dst_bucket.get(eid), cloned, group)

        # Copy approved entity units & HERO-LOOKDEV along with their approved image files.
        dst_units = dst_data.setdefault("units", {})
        for uid, unit in (src_data.get("units") or {}).items():
            if not isinstance(unit, dict):
                continue
            if unit.get("layer") not in {"entity", "hero"}:
                continue
            if uid.startswith("TREAT-"):
                continue
            if unit.get("review_status") != "approved" or unit.get("dirty") or not unit.get("approved_version"):
                continue
            cloned_unit = deepcopy(unit)
            approved_ver = cloned_unit["approved_version"]
            new_versions: list[dict[str, Any]] = []
            for rec in cloned_unit.get("versions") or []:
                if rec.get("version") != approved_ver:
                    continue
                rel = str(rec.get("file") or "").replace("\\", "/")
                if rel:
                    src_img = sandbox_path(src_root, rel)
                    dst_img = sandbox_path(dst_root, rel)
                    if src_img.is_file():
                        dst_img.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src_img, dst_img)
                        new_versions.append(dict(rec))
            if new_versions:
                cloned_unit["versions"] = new_versions
                cloned_unit["inherited_from"] = f"{source_slug}:{uid}"
                dst_units[uid] = cloned_unit

        save_manifest(slug, dst_data, projects_root)
        return dst_data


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
    """Transitively mark downstream units dirty across entities, hero, start->mid/end, and child shots."""
    affected: list[str] = []
    if not changed_ids:
        return affected
    visited: set[str] = set(changed_ids)
    queue: deque[str] = deque(sorted(changed_ids))
    while queue:
        cur = queue.popleft()
        cur_unit = units.get(cur) or {}
        cur_is_shot_start = (
            cur_unit.get("layer") == "shot"
            and str(cur_unit.get("keyframe_slot") or "start").strip().lower() == "start"
            and bool(cur_unit.get("shot_id"))
        )
        cur_act = normalize_act_id(cur_unit.get("act")) if cur_is_shot_start else None
        cur_shot_id = cur_unit.get("shot_id") if cur_is_shot_start else None

        for uid, unit in units.items():
            if uid in visited:
                continue
            deps = set(unit.get("depends_on") or []) | set(unit.get("refs") or [])
            same_shot_downstream = (
                cur_is_shot_start
                and unit.get("layer") == "shot"
                and normalize_act_id(unit.get("act")) == cur_act
                and unit.get("shot_id") == cur_shot_id
                and str(unit.get("keyframe_slot") or "start").strip().lower() in {"mid", "end"}
            )
            if cur in deps or same_shot_downstream:
                unit["dirty"] = True
                unit["review_status"] = "pending"
                unit["approved_version"] = None
                visited.add(uid)
                queue.append(uid)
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
    if merged.get("layer") == "shot":
        merged["shot_uid"] = str(merged.get("shot_uid") or (old.get("shot_uid") if old else "") or merged["id"])
    if old:
        for key in ("versions", "approved_version", "review_status", "review_note", "fallback_route"):
            merged[key] = deepcopy(old.get(key, merged[key]))
        if old.get("trial_status") and not merged.get("trial_status"):
            merged["trial_status"] = old["trial_status"]
        if old.get("promoted_to") and not merged.get("promoted_to"):
            merged["promoted_to"] = old["promoted_to"]
        if old.get("promoted_from") and not merged.get("promoted_from"):
            merged["promoted_from"] = old["promoted_from"]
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
            and old.get("state_transitions") == merged.get("state_transitions")
            and old.get("ref_excludes") == merged.get("ref_excludes")
            and old.get("layer") == merged.get("layer")
            and old.get("entity_group") == merged.get("entity_group")
            and old.get("entity_id") == merged.get("entity_id")
            and old.get("depends_on") == merged.get("depends_on")
            and old.get("speaker_id") == merged.get("speaker_id")
            and old.get("shot_id") == merged.get("shot_id")
            and old.get("keyframe_slot") == merged.get("keyframe_slot")
            and old.get("planned_camera_move") == merged.get("planned_camera_move")
            and old.get("pack_group") == merged.get("pack_group")
            and old.get("mouth_visible") == merged.get("mouth_visible")
            and old.get("in_place_edit") == merged.get("in_place_edit")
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
    *,
    prune_missing: bool = False,
    force_prune_approved: bool = False,
    prune_act: str | None = None,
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

        incoming_list = list(units)
        old_units = data.setdefault("units", {})
        old_snapshot = deepcopy(old_units)
        old_by_shot_uid: dict[str, tuple[str, dict[str, Any]]] = {
            str(u.get("shot_uid")): (uid, u)
            for uid, u in old_snapshot.items()
            if u.get("layer") == "shot" and u.get("shot_uid")
        }

        incoming_ids: set[str] = set()
        claimed_old_ids: set[str] = set()
        id_remap: dict[str, str] = {}
        changed_upstream: set[str] = set()
        touched_acts: set[str] = set()

        for incoming in incoming_list:
            unit_id = validate_unit_id(str(incoming.get("id", "")))
            incoming_ids.add(unit_id)
            normalized = deepcopy(incoming)
            normalized["id"] = unit_id
            if not normalized.get("model"):
                normalized["model"] = data["project"].get("default_image_model")
            if normalized.get("layer", "shot") == "shot":
                norm_act = normalize_act_id(normalized.get("act"))
                if norm_act:
                    touched_acts.add(norm_act)

            old: dict[str, Any] | None = None
            raw_suid = str(normalized.get("shot_uid") or "").strip()
            if normalized.get("layer", "shot") == "shot" and raw_suid and raw_suid in old_by_shot_uid:
                old_id, matched_old = old_by_shot_uid[raw_suid]
                old = matched_old
                claimed_old_ids.add(old_id)
                if old_id != unit_id:
                    id_remap[old_id] = unit_id
            elif unit_id in old_snapshot and unit_id not in claimed_old_ids:
                candidate = old_snapshot[unit_id]
                cand_suid = str(candidate.get("shot_uid") or unit_id)
                if not raw_suid or cand_suid == raw_suid:
                    old = candidate
                    claimed_old_ids.add(unit_id)

            merged = _preserve_runtime_fields(normalized, old)
            old_units[unit_id] = merged
            _auto_link_unit_to_entity(data, merged)
            if old and merged.get("layer") in {"entity", "hero", "shot"} and (
                old.get("prompt") != merged.get("prompt")
                or old.get("refs") != merged.get("refs")
                or old.get("model") != merged.get("model")
            ):
                changed_upstream.add(unit_id)

        # Clean up old slot IDs that migrated to new shot numbers via shot_uid.
        for old_id, new_id in id_remap.items():
            if old_id not in incoming_ids and old_id in old_units:
                del old_units[old_id]
        if id_remap:
            for unit in old_units.values():
                for key in ("refs", "depends_on"):
                    vals = unit.get(key)
                    if isinstance(vals, list) and vals:
                        unit[key] = [id_remap.get(str(v), v) for v in vals]

        # Safely prune stale unapproved shot units removed from the synced act(s).
        if prune_missing:
            scope_acts = set(touched_acts)
            if prune_act:
                norm_pa = normalize_act_id(prune_act)
                if norm_pa:
                    scope_acts.add(norm_pa)
            stale_ids: list[str] = []
            approved_stale: list[str] = []
            for uid, u in list(old_units.items()):
                if uid in incoming_ids or u.get("layer") != "shot":
                    continue
                u_act = normalize_act_id(u.get("act"))
                if scope_acts and u_act not in scope_acts:
                    continue
                if u.get("review_status") == "approved" or u.get("approved_version"):
                    approved_stale.append(uid)
                else:
                    stale_ids.append(uid)
            if approved_stale and not force_prune_approved:
                raise ManifestError(
                    f"以下已过审镜头在新稿中已移除（{', '.join(sorted(approved_stale))}），"
                    "为防误删已出图资产已拦截；如需强行清理请显式确认（--force-prune-approved）。"
                )
            for uid in stale_ids + (approved_stale if force_prune_approved else []):
                old_units.pop(uid, None)

        _mark_dependents_dirty(old_units, changed_upstream)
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


def is_approved_file_missing(unit: dict[str, Any], project_root: Path | None) -> bool:
    return project_root is not None and _approved_file(unit, project_root) is None


def _approved_file(unit: dict[str, Any], project_root: Path | None) -> str | None:
    approved = unit.get("approved_version")
    record = next((v for v in unit.get("versions", []) if v.get("version") == approved), None)
    if not record or not record.get("file"):
        return None
    relative = str(record["file"]).replace("\\", "/")
    if project_root is not None:
        try:
            target = sandbox_path(project_root, relative)
        except ManifestError:
            return None
        if not target.is_file():
            return None
    return relative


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
    rel_file = _approved_file(unit, project_root)
    if rel_file is None:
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


def _unit_has_2k(unit: dict[str, Any]) -> bool:
    if str(unit.get("resolution") or "").strip().upper() in {"2K", "4K"}:
        return True
    approved = unit.get("approved_version")
    record = next((v for v in unit.get("versions", []) if v.get("version") == approved), None)
    if not isinstance(record, dict):
        return False
    if str(record.get("resolution") or "").strip().upper() in {"2K", "4K"}:
        return True
    if str(record.get("channel") or "").strip().lower() in {"gflow_2k", "upscale_2k"}:
        return True
    rel_file = str(record.get("file") or "").lower()
    return "_2k" in rel_file or "_4k" in rel_file


def _is_b_tier_transition_shot(unit: dict[str, Any]) -> bool:
    if unit.get("layer") != "shot":
        return False
    tier = str(unit.get("asset_tier") or "").strip().upper()
    fn = str(unit.get("shot_function") or "").strip().lower()
    return tier == "B" and (bool(unit.get("skip_keyframe")) or fn in {"transition", "atmosphere", "b_roll"})


def _unit_blocker(
    uid: str,
    unit: dict[str, Any],
    project_root: Path | None,
    *,
    require_2k: bool = False,
) -> str | None:
    if unit.get("review_status") != "approved" or unit.get("dirty") or not unit.get("approved_version"):
        return uid
    if unit.get("lint_status") != "PASS":
        return f"{uid}:lint"
    if is_approved_file_missing(unit, project_root):
        return f"{uid}:file-missing"
    if require_2k and not _unit_has_2k(unit):
        return f"{uid}:needs-2k-upscale"
    return None


def phase4_status(
    data: dict[str, Any],
    project_root: Path | None = None,
    act: str | None = None,
) -> tuple[bool, list[str]]:
    blockers: list[str] = []
    proj = data.get("project") or {}
    if not proj.get("script_locked"):
        blockers.append("script-not-locked")
    budget_track = str(proj.get("budget_track") or "free_preview").strip()
    is_paid_hq = budget_track == "paid_hq"

    units = data.get("units", {})
    hero = units.get("HERO-LOOKDEV")
    if not hero:
        blockers.append("HERO-LOOKDEV")
    else:
        hero_blocker = _unit_blocker("HERO-LOOKDEV", hero, project_root, require_2k=is_paid_hq)
        if hero_blocker:
            blockers.append(hero_blocker)
    target_act = normalize_act_id(act) if act is not None else None
    has_formal_shots = any(
        u.get("layer") == "shot"
        and u.get("kind", "image") == "image"
        and u.get("trial_status") not in {"archived", "promoted"}
        and normalize_act_id(u.get("act")) not in (None, "00")
        for u in units.values()
    )
    all_act_shots = [
        u
        for u in units.values()
        if u.get("layer") == "shot"
        and u.get("kind", "image") == "image"
        and u.get("trial_status") not in {"archived", "promoted"}
        and (target_act is None or normalize_act_id(u.get("act")) == target_act)
        and not (target_act is None and has_formal_shots and normalize_act_id(u.get("act")) == "00")
    ]
    # B-tier atmospheric/transition shots are exempt from Gate-3 keyframe blockers (G5-S4).
    shots = [u for u in all_act_shots if not _is_b_tier_transition_shot(u)]
    if not all_act_shots:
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
        ent_unit = units[eid]
        ent_req_2k = is_paid_hq and str(ent_unit.get("asset_tier") or "A").upper() == "A"
        ent_blocker = _unit_blocker(eid, ent_unit, project_root, require_2k=ent_req_2k)
        if ent_blocker and ent_blocker not in blockers:
            blockers.append(ent_blocker)

    for unit in shots:
        uid = str(unit.get("id"))
        shot_req_2k = is_paid_hq and str(unit.get("shot_tier") or "").strip().lower() == "hero"
        shot_blocker = _unit_blocker(uid, unit, project_root, require_2k=shot_req_2k)
        if shot_blocker and shot_blocker not in blockers:
            blockers.append(shot_blocker)
    return not blockers, blockers


def phase4_by_act(
    data: dict[str, Any],
    project_root: Path | None = None,
) -> dict[str, dict[str, Any]]:
    act_keys: set[str] = set()
    for unit in (data.get("units") or {}).values():
        if (
            unit.get("layer") == "shot"
            and unit.get("kind", "image") == "image"
            and unit.get("trial_status") not in {"archived", "promoted"}
        ):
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
        # If an upstream entity/hero/shot switches to a new approved version, mark downstream dependents dirty.
        if (
            status == "approved"
            and unit.get("layer") in {"entity", "hero", "shot"}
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
    trim_start: float | None = None,
    trim_end: float | None = None,
) -> dict[str, Any]:
    cleaned_id = str(clip_id or "").strip().strip("/")
    if not cleaned_id or not all(valid_component(part) for part in cleaned_id.split("/")):
        raise ManifestError(f"Invalid video clip id: {clip_id!r}")
    if status not in VALID_VIDEO_REVIEW_STATUSES:
        raise ManifestError(f"Invalid video review status: {status}")
    if trim_start is not None and float(trim_start) < 0:
        raise ManifestError("trim_start 裁剪起点不能小于 0 秒")
    if trim_end is not None:
        st_val = float(trim_start) if trim_start is not None else 0.0
        if float(trim_end) <= st_val:
            raise ManifestError("trim_end 裁剪终点必须大于裁剪起点")
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        reviews = data.setdefault("video_reviews", {})
        entry: dict[str, Any] = {
            "clip_id": cleaned_id,
            "status": status,
            "note": str(note or "").strip(),
            "updated_at": utcnow(),
        }
        if media_version is not None:
            entry["media_version"] = media_version
        if trim_start is not None:
            entry["trim_start"] = round(float(trim_start), 3)
        if trim_end is not None:
            entry["trim_end"] = round(float(trim_end), 3)
        reviews[cleaned_id] = entry
        save_manifest(slug, data, projects_root)
        return data


def register_video_clip_version(
    slug: str,
    clip_id: str,
    rel_file: str,
    *,
    model: str | None = None,
    resolution: str | None = None,
    duration_sec: float | None = None,
    sig: str | None = None,
    select: bool = True,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Register a versioned generated video clip (v1, v2, ...) without overwriting prior takes (G5-02)."""
    cleaned_id = str(clip_id or "").strip().strip("/")
    if not cleaned_id:
        raise ManifestError("clip_id is required")
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        clips_map = data.setdefault("video_clips", {})
        rec = clips_map.setdefault(
            cleaned_id,
            {"clip_id": cleaned_id, "selected_version": None, "versions": []},
        )
        versions = rec.setdefault("versions", [])
        nums: list[int] = []
        for item in versions:
            m = re.fullmatch(r"v(\d+)", str(item.get("version") or ""))
            if m:
                nums.append(int(m.group(1)))
        ver = f"v{max(nums, default=0) + 1}"
        ver_entry: dict[str, Any] = {
            "version": ver,
            "file": str(rel_file).replace("\\", "/"),
            "created_at": utcnow(),
        }
        if model:
            ver_entry["model"] = str(model)
        if resolution:
            ver_entry["resolution"] = str(resolution)
        if duration_sec is not None:
            ver_entry["duration_sec"] = float(duration_sec)
        if sig:
            ver_entry["sig"] = str(sig)
        versions.append(ver_entry)
        if select or not rec.get("selected_version"):
            rec["selected_version"] = ver
        save_manifest(slug, data, projects_root)
        return ver_entry


def select_video_clip_version(
    slug: str,
    clip_id: str,
    version: str,
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Switch the active selected version (e.g. v1 vs v2) for a video segment (G5-02/G6-02)."""
    cleaned_id = str(clip_id or "").strip().strip("/")
    ver_clean = str(version or "").strip()
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        clips_map = data.get("video_clips") or {}
        rec = clips_map.get(cleaned_id)
        if not isinstance(rec, dict):
            raise ManifestError(f"未找到视频片段多版本记录：{cleaned_id}")
        match = next((v for v in (rec.get("versions") or []) if str(v.get("version")) == ver_clean), None)
        if not match:
            raise ManifestError(f"片段 {cleaned_id} 不存在版本 {ver_clean}")
        rec["selected_version"] = ver_clean
        save_manifest(slug, data, projects_root)
        return rec


def archive_trial_act(slug: str, *, projects_root: Path | None = None) -> dict[str, Any]:
    """Archive all act 00 trial shot units so they stop interfering with formal act gates."""
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        archived_ids: list[str] = []
        for uid, unit in (data.get("units") or {}).items():
            if unit.get("layer") == "shot" and normalize_act_id(unit.get("act")) == "00":
                if unit.get("trial_status") != "promoted":
                    unit["trial_status"] = "archived"
                archived_ids.append(uid)
        data.setdefault("trial_acts", {})["00"] = {
            "status": "archived",
            "archived_at": utcnow(),
            "units": sorted(archived_ids),
        }
        save_manifest(slug, data, projects_root)
        return data


def promote_trial_unit(
    slug: str,
    unit_id: str,
    target_act: str,
    *,
    new_unit_id: str | None = None,
    new_shot_id: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Promote an approved act 00 trial shot unit into a formal act without re-drawing."""
    norm_act = normalize_act_id(target_act)
    if not norm_act or norm_act == "00":
        raise ManifestError("转正目标幕次必须是正式幕（例如 01 / 02，不能为 00）")
    clean_src = validate_unit_id(unit_id)
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        units = data.setdefault("units", {})
        src = units.get(clean_src)
        if src is None:
            raise ManifestError(f"未找到试片镜头：{clean_src}")
        if src.get("layer") != "shot" or normalize_act_id(src.get("act")) != "00":
            raise ManifestError(f"镜头 {clean_src} 不属于试片幕（act=00），无法转正")
        if src.get("review_status") != "approved" or not src.get("approved_version"):
            raise ManifestError(f"试片镜头 {clean_src} 尚未定稿过审，无法转正")

        dest_id = validate_unit_id(
            new_unit_id
            or re.sub(r"^(?:ACT|EP)?00-", f"ACT{norm_act}-", clean_src, flags=re.IGNORECASE)
        )
        if dest_id == clean_src:
            dest_id = validate_unit_id(f"ACT{norm_act}-{clean_src}")

        dest_shot_id = str(
            new_shot_id
            or (re.sub(r"^(?:ACT|EP)?00-", f"ACT{norm_act}-", str(src.get("shot_id") or clean_src), flags=re.IGNORECASE))
        )
        cloned = deepcopy(src)
        cloned["id"] = dest_id
        cloned["act"] = norm_act
        cloned["shot_id"] = dest_shot_id
        cloned["shot_uid"] = dest_id
        cloned["promoted_from"] = clean_src
        cloned.pop("trial_status", None)
        cloned.pop("promoted_to", None)
        units[dest_id] = cloned

        src["trial_status"] = "promoted"
        src["promoted_to"] = dest_id
        data.setdefault("trial_acts", {}).setdefault("00", {})["last_promoted_at"] = utcnow()
        save_manifest(slug, data, projects_root)
        return data


def _script_digest_and_key(root: Path, script_path: Path) -> tuple[str, str]:
    resolved = script_path.resolve()
    root_res = root.resolve()
    if resolved != root_res and root_res not in resolved.parents:
        raise ManifestError("Video script path escapes project sandbox")
    if not resolved.is_file():
        raise ManifestError(f"Video script not found: {script_path}")
    digest = hashlib.sha256(resolved.read_bytes()).hexdigest()[:16]
    rel_key = resolved.relative_to(root_res).as_posix()
    return rel_key, digest


def set_video_blind_audit(
    slug: str,
    script_file: str,
    status: str,
    *,
    act: str | None = None,
    notes: str = "",
    reviewer: str = "independent-auditor",
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Record the independent read-only blind-audit verdict for a Stage-4 video script."""
    verdict = str(status or "").strip().upper()
    if verdict not in {"PASS", "FAIL"}:
        raise ManifestError(f"Invalid video blind audit verdict: {status!r} (expected PASS or FAIL)")
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        root = project_dir(slug, projects_root)
        raw_p = Path(script_file)
        target = raw_p if raw_p.is_absolute() else (root / str(script_file).replace("\\", "/"))
        rel_key, digest = _script_digest_and_key(root, target)
        audits = data.setdefault("video_blind_audits", {})
        audits[rel_key] = {
            "file": rel_key,
            "act": normalize_act_id(act) if act else None,
            "status": verdict,
            "script_sha256": digest,
            "notes": str(notes or "").strip(),
            "reviewer": str(reviewer or "independent-auditor").strip(),
            "audited_at": utcnow(),
        }
        save_manifest(slug, data, projects_root)
        return data


def get_video_blind_audit_status(
    data: dict[str, Any],
    script_path: Path,
    project_root: Path,
) -> tuple[str, dict[str, Any] | None]:
    """Return ('PASS'|'FAIL'|'UNRUN'|'STALE', record) for a Stage-4 video script."""
    rel_key, digest = _script_digest_and_key(project_root, script_path)
    record = (data.get("video_blind_audits") or {}).get(rel_key)
    if not isinstance(record, dict):
        return "UNRUN", None
    if record.get("script_sha256") != digest:
        return "STALE", record
    status = str(record.get("status") or "UNRUN").upper()
    return (status if status in {"PASS", "FAIL"} else "UNRUN"), record


def record_episode_delivery(
    slug: str,
    act: str,
    delivery_payload: dict[str, Any],
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Persist a formal Gate-4 sealed delivery receipt (supporting controlled revisions)."""
    norm_act = normalize_act_id(act) or "01"
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        deliveries = data.setdefault("deliveries", {})
        prev = deliveries.get(norm_act) if isinstance(deliveries.get(norm_act), dict) else None
        if prev and prev.get("status") == "delivered":
            raise ManifestError(
                f"第 {norm_act} 集已完成闸 4 封版交付，禁止直接覆盖；如需平台审核微调请先开启受控修订（reopen-delivery）。"
            )
        prev_rev = int((prev or {}).get("revision") or 0)
        history = list((prev or {}).get("history") or [])
        preserve_baseline = bool((prev or {}).get("preserve_continuity_baseline", False))
        prev_baseline = deepcopy((prev or {}).get("continuity_baseline"))

        entry = {
            "act": norm_act,
            "status": "delivered",
            "revision": prev_rev + 1,
            "delivered_at": utcnow(),
            "clip_count": int(delivery_payload.get("clip_count") or 0),
            "clips": list(delivery_payload.get("clips") or []),
            "master_mp4": delivery_payload.get("master_mp4"),
            "srt_file": delivery_payload.get("srt_file"),
            "music_spotting_sheet": delivery_payload.get("music_spotting_sheet"),
            "jianying_draft": deepcopy(delivery_payload.get("jianying_draft") or {}),
            "revision_reason": (prev or {}).get("revision_reason", ""),
            "continuity_baseline": prev_baseline if (preserve_baseline and prev_baseline) else delivery_payload.get("continuity_baseline"),
            "history": history,
        }
        deliveries[norm_act] = entry
        save_manifest(slug, data, projects_root)
        return entry


def open_delivery_revision(
    slug: str,
    act: str,
    reason: str,
    *,
    preserve_continuity_baseline: bool = True,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Reopen a sealed Gate-4 episode delivery into controlled revision without losing prior history."""
    norm_act = normalize_act_id(act) or "01"
    clean_reason = str(reason or "").strip()
    if not clean_reason:
        raise ManifestError("开启封版后受控修订必须填写修订原因（如平台审核微调/单镜补修）")
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        deliveries = data.setdefault("deliveries", {})
        cur = deliveries.get(norm_act)
        if not isinstance(cur, dict) or cur.get("status") != "delivered":
            raise ManifestError(f"第 {norm_act} 集尚未封版交付，无需开启受控修订")
        snapshot = {k: deepcopy(v) for k, v in cur.items() if k != "history"}
        history = list(cur.get("history") or [])
        history.append(snapshot)
        cur["history"] = history
        cur["status"] = "revising"
        cur["revision_reason"] = clean_reason
        cur["reopened_at"] = utcnow()
        cur["preserve_continuity_baseline"] = bool(preserve_continuity_baseline)
        save_manifest(slug, data, projects_root)
        return cur


def build_project_macros(manifest: dict[str, Any]) -> dict[str, str]:
    """Build project-level shared macros (@STYLE, @STYLE_CN, @STYLE_EN, @MOOD:<SPACE>, @CAST:<ACTOR>) from manifest SSOT."""
    macros: dict[str, str] = {}
    proj = manifest.get("project") or {}
    layers = proj.get("style_layers") if isinstance(proj.get("style_layers"), dict) else {}
    base_zh = str(layers.get("base_imaging_zh") or proj.get("fixed_style_sentence") or "").strip()
    base_en = str(layers.get("base_imaging_en") or "").strip()
    if base_en:
        macros["@STYLE"] = base_en
        macros["@STYLE_EN"] = base_en
    elif base_zh:
        macros["@STYLE"] = base_zh
    if base_zh:
        macros["@STYLE_CN"] = base_zh

    moods = layers.get("scene_moods") if isinstance(layers.get("scene_moods"), dict) else {}
    for space_key, mood_val in moods.items():
        clean_val = str(mood_val or "").strip()
        if not clean_val:
            continue
        k = str(space_key or "").strip()
        if k.lower() == "default":
            macros["@MOOD"] = clean_val
        elif k:
            macros[f"@MOOD:{k}"] = clean_val

    actors = (manifest.get("entities") or {}).get("actors") or {}
    for aid, ent in actors.items():
        if not isinstance(ent, dict):
            continue
        desc = str(ent.get("appearance_anchor") or ent.get("baseline_look") or ent.get("description") or "").strip()
        if not desc and ent.get("name"):
            desc = str(ent["name"]).strip()
        if desc:
            macros[f"@CAST:{aid}"] = desc
    return macros


def set_unit_qa_tags(
    slug: str,
    unit_id: str,
    version: str,
    tags: Iterable[str],
    *,
    note: str = "",
    verdict: str = "pass",
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Persist per-version Pixel QA tags and verdict onto a unit version record (G4-06)."""
    clean_verdict = str(verdict or "pass").strip().lower()
    if clean_verdict not in {"pass", "warn", "fail"}:
        raise ManifestError(f"Invalid QA verdict: {verdict!r} (expected pass, warn, or fail)")
    clean_tags = [str(t).strip() for t in tags if str(t).strip()]
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        unit = data.get("units", {}).get(unit_id)
        if not isinstance(unit, dict):
            raise ManifestError(f"Unknown unit: {unit_id}")
        versions = unit.get("versions") or []
        target_rec = next((v for v in versions if v.get("version") == version), None)
        if target_rec is None:
            raise ManifestError(f"Unknown version {version} for {unit_id}")
        target_rec["qa_tags"] = clean_tags
        target_rec["qa_verdict"] = clean_verdict
        target_rec["qa_note"] = str(note or "").strip()
        target_rec["qa_updated_at"] = utcnow()
        save_manifest(slug, data, projects_root)
        return target_rec


def save_video_qa(
    slug: str,
    clip_id: str,
    qa_result: dict[str, Any],
    *,
    qa_sheet: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Persist Stage-5 video math QA findings & QA sheet path into manifest['video_qa'] (G6-04)."""
    cleaned_id = str(clip_id or "").strip().strip("/")
    if not cleaned_id or not all(valid_component(part) for part in cleaned_id.split("/")):
        raise ManifestError(f"Invalid video clip id: {clip_id!r}")
    issues = list(qa_result.get("issues") or [])
    has_err = any(str(i.get("severity") or "").lower() == "error" for i in issues if isinstance(i, dict))
    has_warn = any(str(i.get("severity") or "").lower() == "warning" for i in issues if isinstance(i, dict))
    status = str(qa_result.get("status") or ("FAIL" if has_err else ("WARN" if has_warn else "PASS")))
    light = str(qa_result.get("traffic_light") or ("red" if has_err else ("yellow" if has_warn else "green")))
    record = {
        "clip_id": cleaned_id,
        "status": status,
        "traffic_light": light,
        "shot_type": str(qa_result.get("shot_type") or "normal"),
        "issues": issues,
        "metrics": dict(qa_result.get("metrics") or {}),
        "qa_sheet": str(qa_sheet or qa_result.get("qa_sheet_rel") or "").replace("\\", "/") or None,
        "updated_at": utcnow(),
    }
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        data.setdefault("video_qa", {})[cleaned_id] = record
        save_manifest(slug, data, projects_root)
        return record


def manage_unit_markup(
    slug: str,
    unit_id: str,
    rel_path: str,
    *,
    action: str = "toggle",
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Toggle enable/disable or delete an attached scribble markup on a unit (G4-06)."""
    clean_rel = str(rel_path or "").strip().replace("\\", "/")
    if not clean_rel:
        raise ManifestError("请指定要操作的涂鸦文件路径")
    clean_action = str(action or "toggle").strip().lower()
    if clean_action not in {"toggle", "enable", "disable", "delete"}:
        raise ManifestError(f"Unsupported markup action: {action}")
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        unit = data.get("units", {}).get(unit_id)
        if not isinstance(unit, dict):
            raise ManifestError(f"Unknown unit: {unit_id}")
        aux = list(unit.get("aux_inputs") or [])
        if clean_rel not in aux:
            raise ManifestError(f"涂鸦文件未挂载到 {unit_id}: {clean_rel}")
        disabled = [p for p in (unit.get("disabled_aux_inputs") or []) if p in aux]
        if clean_action == "delete":
            aux = [p for p in aux if p != clean_rel]
            disabled = [p for p in disabled if p != clean_rel]
            unit["aux_inputs"] = aux
            unit["disabled_aux_inputs"] = disabled
            root = project_dir(slug, projects_root)
            try:
                target = sandbox_path(root, clean_rel)
                if target.is_file():
                    target.unlink()
            except (ManifestError, OSError):
                pass
        else:
            is_disabled = clean_rel in disabled
            want_disable = (not is_disabled) if clean_action == "toggle" else (clean_action == "disable")
            if want_disable and clean_rel not in disabled:
                disabled.append(clean_rel)
            elif not want_disable and clean_rel in disabled:
                disabled.remove(clean_rel)
            unit["disabled_aux_inputs"] = disabled
        save_manifest(slug, data, projects_root)
        return {
            "unit": unit,
            "aux_inputs": unit.get("aux_inputs") or [],
            "disabled_aux_inputs": unit.get("disabled_aux_inputs") or [],
        }


def batch_approve_green_shots(
    slug: str,
    *,
    act: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """One-click batch approve low-risk non-key shots whose latest version has green Pixel QA (G4-S4)."""
    norm_act = normalize_act_id(act) if act else None
    approved_ids: list[str] = []
    skipped_key_ids: list[str] = []
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        for uid, unit in sorted((data.get("units") or {}).items()):
            if not isinstance(unit, dict) or unit.get("layer") != "shot":
                continue
            if norm_act and normalize_act_id(unit.get("act")) != norm_act:
                continue
            if unit.get("review_status") == "approved" and not unit.get("dirty"):
                continue
            versions = unit.get("versions") or []
            if not versions:
                continue
            latest = versions[-1]
            if str(latest.get("qa_verdict") or "").lower() != "pass":
                continue
            tier = str(unit.get("shot_tier") or "").strip().lower()
            if tier in {"key", "hero", "a"}:
                skipped_key_ids.append(uid)
                continue
            unit["approved_version"] = latest.get("version")
            unit["review_status"] = "approved"
            unit["dirty"] = False
            unit["dirty_reason"] = None
            approved_ids.append(uid)
        if approved_ids:
            save_manifest(slug, data, projects_root)
        return {
            "approved_ids": approved_ids,
            "skipped_key_ids": skipped_key_ids,
            "count": len(approved_ids),
            "act": norm_act,
        }


def batch_approve_green_video_clips(
    slug: str,
    clips_meta: list[dict[str, Any]],
    *,
    act: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """One-click batch approve silent/ambient video clips with green QA for serial drama throughput (G6-07)."""
    norm_act = normalize_act_id(act) if act else None
    approved_ids: list[str] = []
    skipped_dialogue_ids: list[str] = []
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        reviews = data.setdefault("video_reviews", {})
        video_qa = data.get("video_qa") or {}
        now = utcnow()
        for clip in clips_meta:
            cid = str(clip.get("clip_id") or clip.get("name") or "").strip().strip("/")
            if not cid:
                continue
            group = str(clip.get("group") or "")
            if norm_act and group and normalize_act_id(group) != norm_act:
                continue
            existing = reviews.get(cid) or {}
            if existing.get("status") == "approved" and existing.get("media_version") == clip.get("media_version"):
                continue
            qa_rec = clip.get("qa") or video_qa.get(cid) or video_qa.get(clip.get("name") or "") or {}
            qa_ok = (
                str(qa_rec.get("status") or "").upper() == "PASS"
                or str(qa_rec.get("verdict") or "").lower() == "pass"
                or qa_rec.get("passed") is True
            )
            if not qa_ok:
                continue
            dialogue = str(clip.get("dialogue") or "").strip()
            has_dialogue = bool(dialogue and dialogue not in {"无", "—", "-", "无对白", "none", "None"})
            if has_dialogue:
                skipped_dialogue_ids.append(cid)
                continue
            entry: dict[str, Any] = {
                "clip_id": cid,
                "status": "approved",
                "note": str(existing.get("note") or "无对白氛围/转场镜 · QA 全绿批量确认"),
                "updated_at": now,
                "batch_approved": True,
            }
            if clip.get("media_version"):
                entry["media_version"] = clip["media_version"]
            reviews[cid] = entry
            approved_ids.append(cid)
        if approved_ids:
            save_manifest(slug, data, projects_root)
        return {
            "approved_ids": approved_ids,
            "skipped_dialogue_ids": skipped_dialogue_ids,
            "count": len(approved_ids),
            "act": norm_act,
        }
