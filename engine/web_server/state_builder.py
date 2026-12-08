from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any
from ..storage import MANIFEST_LOCK, ManifestError, project_dir, sandbox_path
from ..project_state import (
    has_script_body,
    list_projects,
    load_manifest,
    normalize_act_id,
    phase4_by_act,
    phase4_status,
    project_directories,
)
from ..media import (
    AUDIO_EXTS,
    IMAGE_EXTS,
    Inventory,
    VIDEO_EXTS,
    project_inventory,
    visible_output,
)
from ..reference_breakdown import list_reference_breakdowns
from ..reference_replica import get_replica
from ..registry import REGISTRY_ROOT, load_models, load_platforms, load_treatment_archetypes
from ..script_workshop import get_workshop
from ..video_linter import parse_video_document, resolve_binding_target


SLOT_ORDER = {"start": 0, "mid": 1, "end": 2}


def _slot_rank(slot: Any) -> tuple[int, str]:
    text = str(slot or "start").lower()
    return (SLOT_ORDER.get(text, 9), text)


def _compute_breathing_warnings(storyboard: list[dict[str, Any]], *, manifest: dict[str, Any] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Detect runs of >=3 consecutive dialogue shots within each act (suppressed for serial_drama/comic, G3-02)."""
    proj = (manifest or {}).get("project") or {}
    if str(proj.get("genre_track") or "boutique_short").strip().lower() == "serial_drama":
        return {}
    if str(proj.get("style_mode") or "realistic").strip().lower() == "comic":
        return {}
    by_act: dict[str, list[dict[str, Any]]] = {}
    seen_shots: set[tuple[str, str]] = set()
    for unit in storyboard:
        act = str(unit.get("act") or "01")
        shot_key = str(unit.get("shot_id") or unit.get("id"))
        dedup = (act, shot_key)
        if dedup in seen_shots:
            continue
        seen_shots.add(dedup)
        by_act.setdefault(act, []).append(unit)

    warnings: dict[str, list[dict[str, Any]]] = {}
    for act, shots in by_act.items():
        run: list[str] = []
        act_warnings: list[dict[str, Any]] = []
        for shot in shots:
            fn = str(shot.get("shot_function") or "").lower()
            if fn == "dialogue":
                run.append(str(shot.get("shot_id") or shot.get("id")))
            else:
                if len(run) >= 3:
                    act_warnings.append(
                        {
                            "shots": list(run),
                            "message": f"连续 {len(run)} 镜为纯对白镜头（{' → '.join(run)}），建议评估插入听者反应镜或 0.8–2s 氛围/细节呼吸空镜",
                        }
                    )
                run = []
        if len(run) >= 3:
            act_warnings.append(
                {
                    "shots": list(run),
                    "message": f"连续 {len(run)} 镜为纯对白镜头（{' → '.join(run)}），建议评估插入听者反应镜或 0.8–2s 氛围/细节呼吸空镜",
                }
            )
        if act_warnings:
            warnings[act] = act_warnings
    return warnings


def _public_models(registry_root: Path | None) -> dict[str, dict[str, Any]]:
    raw = load_models(registry_root or REGISTRY_ROOT)
    sanitized: dict[str, dict[str, Any]] = {}
    for model_id, card in raw.items():
        sanitized[model_id] = {k: v for k, v in card.items() if k not in {"_path", "guide"}}
    return sanitized


def catalog_meta(projects_root: Path | None, registry_root: Path | None, *, inventories: dict[str, Inventory] | None = None) -> dict[str, Any]:
    platforms = load_platforms(registry_root or REGISTRY_ROOT)
    models = _public_models(registry_root)
    image_models = [
        {"id": mid, "name": card.get("name", mid), "role": card.get("role", "primary")}
        for mid, card in models.items()
        if card.get("category") == "image" and card.get("status") == "active"
    ]
    platform_list = [
        {"id": pid, "name": card.get("name", pid), "aspect_ratio": card.get("aspect_ratio", "")}
        for pid, card in platforms.items()
    ]
    if inventories is None:
        inventories = collect_inventories(None, projects_root)
    return {
        "revision": fingerprint(inventories),
        "projects": list_projects(projects_root, inventories=inventories),
        "platforms": platform_list,
        "image_models": image_models,
    }


def collect_inventories(slug: str | None, projects_root: Path | None) -> dict[str, Inventory]:
    inventories = {}
    for root in project_directories(projects_root):
        if slug is None or root.name == slug:
            files = project_inventory(root)
        else:
            try:
                info = (root / "manifest.json").stat()
            except FileNotFoundError:
                continue
            files = {"manifest.json": (info.st_mtime_ns, info.st_size)}
        inventories[root.name] = files
    return inventories


def fingerprint(inventories: dict[str, Inventory], slug: str | None = None) -> str:
    """Hash names, mtimes and sizes. In a workbench only its own media are relevant."""
    digest = hashlib.blake2b(digest_size=16)
    for project, files in sorted(inventories.items()):
        for rel, (mtime, size) in sorted(files.items()):
            if slug is None or project == slug or rel == "manifest.json":
                digest.update(f"{project}/{rel}\0{mtime}:{size}\0".encode("utf-8"))
    return digest.hexdigest()


def canvas_layout(value: Any) -> dict[str, dict[str, float]]:
    if not isinstance(value, dict):
        raise ManifestError("画布坐标格式无效")
    for key, point in value.items():
        if (not key or not isinstance(point, dict) or set(point) != {"x", "y"}
                or not all(type(n) in (int, float) and -1e12 <= n <= 1e12 and math.isfinite(n)
                           for n in point.values())):
            raise ManifestError("画布节点需要有效的横纵坐标")
    return value


def read_canvas_layout(root: Path) -> dict[str, dict[str, float]]:
    file = sandbox_path(root, ".canvas_layout.json")
    if not file.exists():
        return {}
    return canvas_layout(json.loads(file.read_text(encoding="utf-8")))


def read_script_pack(root: Path) -> dict[str, Any]:
    path = sandbox_path(root, "01_script_pack.md")
    if not path.is_file():
        return {"exists": False, "file": "01_script_pack.md", "content": "", "has_body": False}
    content = path.read_text(encoding="utf-8-sig")
    return {
        "exists": True,
        "file": "01_script_pack.md",
        "content": content,
        "has_body": has_script_body(content.splitlines()),
    }


def _media_rows(files: Inventory, folder: str, extensions: set[str], prefix: str = "", *, recursive: bool = False) -> list[dict[str, Any]]:
    rows = []
    for rel, (_, size) in sorted(files.items()):
        if not rel.startswith(folder + "/"):
            continue
        path = Path(rel)
        if (recursive or path.parent.as_posix() == folder) and path.name.startswith(prefix) and path.suffix.lower() in extensions:
            rows.append({"name": path.name, "file": rel, "size_bytes": size})
    return rows


def scan_video_scripts(root: Path) -> list[str]:
    shots_dir = root / "shots"
    if not shots_dir.is_dir():
        return []
    return [
        path.relative_to(root).as_posix()
        for path in sorted(shots_dir.glob("*.md"))
        if path.is_file() and not path.name.startswith(".")
    ]


def _resolve_clip_poster(
    group: str,
    stem: str,
    first_frame: str | None,
    root: Path,
    manifest: dict[str, Any] | None,
) -> str | None:
    if first_frame:
        _, rel, err = resolve_binding_target(first_frame, root, manifest)
        if err is None and rel:
            return rel
    if not manifest:
        return None
    group_act = normalize_act_id(group) if group else None
    units = list((manifest.get("units") or {}).values())

    def _pick_file(u: dict[str, Any]) -> str | None:
        approved = u.get("approved_version")
        if approved:
            rec = next((v for v in (u.get("versions") or []) if v.get("version") == approved), None)
            if rec and rec.get("file"):
                return str(rec["file"])
        vers = u.get("versions") or []
        return str(vers[-1]["file"]) if vers and vers[-1].get("file") else None

    matches: list[dict[str, Any]] = []
    for u in units:
        uid = str(u.get("id") or "")
        sid = str(u.get("shot_id") or "")
        u_act = normalize_act_id(u.get("act")) if u.get("act") else None
        if uid == stem or sid == stem:
            matches.append(u)
        elif uid == f"{stem}-START" or uid.endswith(f"-{stem}-START"):
            if not group_act or not u_act or u_act == group_act:
                matches.append(u)
        elif sid.endswith(f"-{stem}") or uid.endswith(f"-{stem}"):
            if not group_act or not u_act or u_act == group_act:
                matches.append(u)
    matches.sort(key=lambda u: _slot_rank(u.get("keyframe_slot")))
    for u in matches:
        found = _pick_file(u)
        if found:
            return found
    return None


def _load_video_script_meta(root: Path, manifest: dict[str, Any] | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    meta: dict[tuple[str, str], dict[str, Any]] = {}
    shots_dir = root / "shots"
    if not shots_dir.is_dir():
        return meta
    for path in sorted(shots_dir.glob("*.md")):
        if not path.is_file() or path.name.startswith("."):
            continue
        try:
            path = sandbox_path(root, path.relative_to(root).as_posix())
            parsed = parse_video_document(path.read_text(encoding="utf-8"))
        except (OSError, ManifestError):
            continue
        ep = path.stem
        table = parsed.get("table") or {}
        bindings = parsed.get("bindings") or {}
        ordered_ids = [seg["id"] for seg in (parsed.get("segments") or [])]
        for seg_id in table:
            if seg_id not in ordered_ids:
                ordered_ids.append(seg_id)
        for idx, seg_id in enumerate(ordered_ids):
            row = dict(table.get(seg_id) or {})
            row["script_order"] = idx
            binding = bindings.get(seg_id) or {}
            row["first_frame"] = binding.get("first_frame")
            row["last_frame"] = binding.get("last_frame")
            row["poster_file"] = _resolve_clip_poster(ep, seg_id, binding.get("first_frame"), root, manifest)
            meta[(ep, seg_id)] = row
            meta.setdefault(("", seg_id), row)
    return meta


def _clip_sort_key(entry: dict[str, Any], script_order: int | None) -> tuple[str, int, int, str]:
    group = str(entry.get("group", ""))
    name = str(entry.get("name", ""))
    upper = name.upper()
    if script_order is not None:
        return (group, 1, script_order, name)
    if upper.startswith("T00") or upper.startswith("00_"):
        return (group, 0, 0, name)
    if upper.startswith("T99") or "END" in upper or "OUTRO" in upper:
        return (group, 3, 0, name)
    return (group, 2, 0, name)


def _compute_lint_summary_by_act(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Aggregate real-time unit lint_status across acts & Stage 0 base so single-unit lint never masks failures (G4-07)."""
    buckets: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for uid, unit in (manifest.get("units") or {}).items():
        if not isinstance(unit, dict) or uid.startswith("TREAT-"):
            continue
        if unit.get("trial_status") in {"archived", "promoted"}:
            continue
        layer = str(unit.get("layer") or "shot")
        if layer in {"entity", "hero"}:
            act_key = "00_base"
        else:
            act_key = normalize_act_id(unit.get("act")) or "01"
        buckets.setdefault(act_key, []).append((uid, unit))

    result: dict[str, dict[str, Any]] = {}
    for act_key, items in sorted(buckets.items()):
        passed_ids = sorted(uid for uid, u in items if u.get("lint_status") == "PASS" and not u.get("dirty"))
        failed_ids = sorted(uid for uid, u in items if u.get("lint_status") == "FAIL")
        dirty_ids = sorted(uid for uid, u in items if u.get("dirty"))
        unlinted_ids = sorted(uid for uid, u in items if u.get("lint_status") not in {"PASS", "FAIL"})
        if failed_ids:
            agg_status = "FAIL"
        elif unlinted_ids or dirty_ids:
            agg_status = "PENDING"
        else:
            agg_status = "PASS"
        result[act_key] = {
            "status": agg_status,
            "total": len(items),
            "passed": len(passed_ids),
            "failed": len(failed_ids),
            "dirty": len(dirty_ids),
            "unlinted": len(unlinted_ids),
            "failed_units": failed_ids,
            "dirty_units": dirty_ids,
            "unlinted_units": unlinted_ids,
        }
    return result


def scan_output_videos(
    root: Path,
    inventory: Inventory,
    video_reviews: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    finals: list[dict[str, Any]] = []
    clips_with_keys: list[tuple[tuple[str, int, int, str], dict[str, Any]]] = []
    qa_sheets: list[dict[str, str]] = []
    reviews = video_reviews or {}
    video_qa_map = (manifest or {}).get("video_qa") or {}
    script_meta = _load_video_script_meta(root, manifest=manifest)
    out_dir = root / "out"
    for rel_root, (_, _) in sorted(inventory.items()):
        if rel_root.startswith("exports/") and Path(rel_root).suffix.lower() in IMAGE_EXTS and "_qa" in Path(rel_root).stem.lower():
            qa_sheets.append({"name": Path(rel_root).name, "file": rel_root})
    if not out_dir.is_dir():
        return {"finals": finals, "clips": [], "qa_sheets": qa_sheets}
    for rel_root, (mtime, size) in sorted(inventory.items()):
        if not rel_root.startswith("out/"):
            continue
        path = root / rel_root
        rel = path.relative_to(out_dir)
        if not visible_output(rel):
            continue
        suffix = path.suffix.lower()
        if suffix in VIDEO_EXTS:
            group = rel.parts[0] if len(rel.parts) > 1 else ""
            clip_id = f"{group}/{path.stem}" if group else path.stem
            row = script_meta.get((group, path.stem)) or script_meta.get(("", path.stem)) or {}
            media_version = f"{rel_root}:{mtime}:{size}"
            rev = reviews.get(clip_id) or reviews.get(path.stem) or {}
            if not rev or rev.get("media_version", media_version) != media_version:
                rev = {"clip_id": clip_id, "status": "pending", "note": ""}
            poster_file = row.get("poster_file") or _resolve_clip_poster(group, path.stem, row.get("first_frame"), root, manifest)
            qa_rec = video_qa_map.get(clip_id) or video_qa_map.get(path.stem) or None
            entry = {
                "clip_id": clip_id,
                "media_version": media_version,
                "group": group,
                "name": path.stem,
                "filename": path.name,
                "file": rel_root,
                "size_bytes": size,
                "duration_sec": row.get("duration_sec"),
                "camera_move": row.get("camera_move", ""),
                "dialogue": row.get("dialogue", ""),
                "first_frame": row.get("first_frame"),
                "last_frame": row.get("last_frame"),
                "poster_file": poster_file,
                "review": rev,
                "qa": qa_rec,
            }
            if len(rel.parts) == 1:
                finals.append(entry)
            else:
                clips_with_keys.append((_clip_sort_key(entry, row.get("script_order")), entry))
        elif suffix in IMAGE_EXTS:
            qa_sheets.append({"name": path.name, "file": rel_root})
    clips_with_keys.sort(key=lambda pair: pair[0])
    return {"finals": finals, "clips": [entry for _, entry in clips_with_keys], "qa_sheets": qa_sheets}


def build_state(slug: str, projects_root: Path | None = None, registry_root: Path | None = None) -> dict[str, Any]:
    with MANIFEST_LOCK:
        inventories = collect_inventories(None, projects_root)
        files = inventories.get(slug, {})
        manifest = load_manifest(slug, projects_root)
        root = project_dir(slug, projects_root)
        ready, blockers = phase4_status(manifest, project_root=root)
        by_act = phase4_by_act(manifest, project_root=root)
        storyboard = sorted(
            (unit for unit in manifest.get("units", {}).values() if unit.get("layer") == "shot"),
            key=lambda unit: (
                str(unit.get("act", "")),
                int(unit.get("shot_order", 999999)),
                _slot_rank(unit.get("keyframe_slot")),
                str(unit.get("id", "")),
            ),
        )
        platforms = load_platforms(registry_root or REGISTRY_ROOT)
        catalog = catalog_meta(projects_root, registry_root, inventories=inventories)
        ref_videos = _media_rows(files, "reference", VIDEO_EXTS)
        replica = get_replica(slug, projects_root)
        for shot in (replica or {}).get("shot_map", []):
            frame = shot.get("frame_file")
            if not isinstance(frame, str) or frame not in files or Path(frame).suffix.lower() not in IMAGE_EXTS:
                shot["frame_file"] = ""
        videos = scan_output_videos(root, files, manifest.get("video_reviews"), manifest=manifest)
        return {
            "empty": False,
            "manifest": manifest,
            "platform": platforms.get(manifest["project"].get("platform")),
            "models": _public_models(registry_root),
            "phase4_ready": ready,
            "phase4_blockers": blockers,
            "phase4_by_act": by_act,
            "lint_summary_by_act": _compute_lint_summary_by_act(manifest),
            "storyboard": storyboard,
            "breathing_warnings": _compute_breathing_warnings(storyboard, manifest=manifest),
            "script_pack": read_script_pack(root),
            "moodboard": _media_rows(files, "reference/moodboard", IMAGE_EXTS),
            "contact_sheets": _media_rows(files, "reference/contact", IMAGE_EXTS, "contact_sheet"),
            "reference_videos": ref_videos,
            "reference_breakdowns": list_reference_breakdowns(root, ref_videos),
            "reference_replica": replica,
            "script_workshop": get_workshop(slug, projects_root),
            "audio_assets": _media_rows(files, "assets/audio", AUDIO_EXTS, recursive=True),
            "available_version_files": sorted({
                record["file"] for unit in manifest["units"].values() for record in unit.get("versions", [])
                if record.get("file") in files
            }),
            "revision": fingerprint(inventories, slug),
            "canvas_layout": read_canvas_layout(root),
            "videos": videos,
            "video_scripts": scan_video_scripts(root),
            "projects": catalog["projects"],
            "platforms": catalog["platforms"],
            "image_models": catalog["image_models"],
            "treatment_archetypes": load_treatment_archetypes(registry_root or REGISTRY_ROOT),
        }


def build_empty_state(projects_root: Path | None = None, registry_root: Path | None = None) -> dict[str, Any]:
    catalog = catalog_meta(projects_root, registry_root)
    return {
        "empty": True,
        "manifest": None,
        "platform": None,
        "models": _public_models(registry_root),
        "phase4_ready": False,
        "phase4_blockers": [],
        "phase4_by_act": {},
        "lint_summary_by_act": {},
        "storyboard": [],
        "breathing_warnings": {},
        "script_pack": {"exists": False, "file": "01_script_pack.md", "content": "", "has_body": False},
        "moodboard": [],
        "contact_sheets": [],
        "reference_videos": [],
        "reference_breakdowns": {},
        "reference_replica": None,
        "script_workshop": None,
        "audio_assets": [],
        "available_version_files": [],
        "canvas_layout": {},
        "videos": {"finals": [], "clips": [], "qa_sheets": []},
        "video_scripts": [],
        "treatment_archetypes": load_treatment_archetypes(registry_root or REGISTRY_ROOT),
        **catalog,
    }
