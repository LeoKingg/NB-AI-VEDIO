from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import mimetypes
import os
import re
import socket
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .ingest import attach_markup_bytes, ingest_bytes
from .linter import lint_manifest, summary as lint_summary
from .manifest import (
    MANIFEST_LOCK,
    ManifestError,
    atomic_write_json,
    bind_actor_audio,
    delete_project,
    extract_fixed_style_sentence,
    generate_project_slug,
    has_script_body,
    init_project,
    list_projects,
    load_manifest,
    lock_script,
    normalize_act_id,
    phase4_by_act,
    phase4_status,
    project_dir,
    project_directories,
    rename_project,
    sandbox_path,
    save_manifest,
    set_review,
    set_video_review,
)
from .media import AUDIO_EXTS, IMAGE_EXTS, VIDEO_EXTS, Inventory, project_inventory, valid_component, visible_output
from .reference_breakdown import (
    MARKDOWN_EDIT_WARNING,
    build_agent_breakdown_handoff,
    cleanup_breakdown,
    confirm_breakdown_facts,
    is_markdown_diverged,
    list_reference_breakdowns,
    load_breakdown,
    load_evidence,
    save_breakdown,
    save_breakdown_markdown,
)
from .reference_replica import cleanup_replica_for_source, get_replica, replica_action
from .registry import REGISTRY_ROOT, load_models, load_platforms
from .script_workshop import get_workshop, workshop_action
from .ui_template import render_workbench
from .video_linter import lint_video_file, parse_video_document, resolve_binding_target


MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MAX_REF_VIDEO_BYTES = 256 * 1024 * 1024


SLOT_ORDER = {"start": 0, "mid": 1, "end": 2}


def _slot_rank(slot: Any) -> tuple[int, str]:
    text = str(slot or "start").lower()
    return (SLOT_ORDER.get(text, 9), text)


def _compute_breathing_warnings(storyboard: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Detect runs of >=3 consecutive dialogue shots within each act."""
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


def _catalog_meta(projects_root: Path | None, registry_root: Path | None, *, inventories: dict[str, Inventory] | None = None) -> dict[str, Any]:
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
        inventories = _inventories(None, projects_root)
    return {
        "revision": _fingerprint(inventories),
        "projects": list_projects(projects_root, inventories=inventories),
        "platforms": platform_list,
        "image_models": image_models,
    }


def _inventories(slug: str | None, projects_root: Path | None) -> dict[str, Inventory]:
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


def _fingerprint(inventories: dict[str, Inventory], slug: str | None = None) -> str:
    """Hash names, mtimes and sizes. In a workbench only its own media are relevant."""
    digest = hashlib.blake2b(digest_size=16)
    for project, files in sorted(inventories.items()):
        for rel, (mtime, size) in sorted(files.items()):
            if slug is None or project == slug or rel == "manifest.json":
                digest.update(f"{project}/{rel}\0{mtime}:{size}\0".encode("utf-8"))
    return digest.hexdigest()


def _canvas_layout(value: Any) -> dict[str, dict[str, float]]:
    if not isinstance(value, dict):
        raise ManifestError("画布坐标格式无效")
    for key, point in value.items():
        if (not key or not isinstance(point, dict) or set(point) != {"x", "y"}
                or not all(type(n) in (int, float) and -1e12 <= n <= 1e12 and math.isfinite(n)
                           for n in point.values())):
            raise ManifestError("画布节点需要有效的横纵坐标")
    return value


def _read_canvas_layout(root: Path) -> dict[str, dict[str, float]]:
    file = sandbox_path(root, ".canvas_layout.json")
    if not file.exists():
        return {}
    return _canvas_layout(json.loads(file.read_text(encoding="utf-8")))


def _read_script_pack(root: Path) -> dict[str, Any]:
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


def _scan_video_scripts(root: Path) -> list[str]:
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


def _scan_output_videos(
    root: Path,
    inventory: Inventory,
    video_reviews: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    finals: list[dict[str, Any]] = []
    clips_with_keys: list[tuple[tuple[str, int, int, str], dict[str, Any]]] = []
    qa_sheets: list[dict[str, str]] = []
    reviews = video_reviews or {}
    script_meta = _load_video_script_meta(root, manifest=manifest)
    out_dir = root / "out"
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
        inventories = _inventories(None, projects_root)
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
        catalog = _catalog_meta(projects_root, registry_root, inventories=inventories)
        ref_videos = _media_rows(files, "reference", VIDEO_EXTS)
        replica = get_replica(slug, projects_root)
        for shot in (replica or {}).get("shot_map", []):
            frame = shot.get("frame_file")
            if not isinstance(frame, str) or frame not in files or Path(frame).suffix.lower() not in IMAGE_EXTS:
                shot["frame_file"] = ""
        videos = _scan_output_videos(root, files, manifest.get("video_reviews"), manifest=manifest)
        return {
            "empty": False,
            "manifest": manifest,
            "platform": platforms.get(manifest["project"].get("platform")),
            "models": _public_models(registry_root),
            "phase4_ready": ready,
            "phase4_blockers": blockers,
            "phase4_by_act": by_act,
            "storyboard": storyboard,
            "breathing_warnings": _compute_breathing_warnings(storyboard),
            "script_pack": _read_script_pack(root),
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
            "revision": _fingerprint(inventories, slug),
            "canvas_layout": _read_canvas_layout(root),
            "videos": videos,
            "video_scripts": _scan_video_scripts(root),
            "projects": catalog["projects"],
            "platforms": catalog["platforms"],
            "image_models": catalog["image_models"],
        }


def build_empty_state(projects_root: Path | None = None, registry_root: Path | None = None) -> dict[str, Any]:
    catalog = _catalog_meta(projects_root, registry_root)
    return {
        "empty": True,
        "manifest": None,
        "platform": None,
        "models": _public_models(registry_root),
        "phase4_ready": False,
        "phase4_blockers": [],
        "phase4_by_act": {},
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
        **catalog,
    }


def _extract_filename(query: dict[str, list[str]], headers: Any, default: str) -> str:
    from_query = query.get("filename", [None])[0]
    if from_query:
        return from_query
    raw_header = headers.get("X-Filename")
    if raw_header:
        return unquote(raw_header)
    return default


def _resolve_slug(requested: str | None, default_slug: str | None, projects_root: Path | None) -> str | None:
    if requested:
        return requested
    if default_slug:
        return default_slug
    existing = list_projects(projects_root)
    return existing[0]["slug"] if existing else None


UPLOAD_TYPES = {
    "upload-moodboard": ("reference/moodboard", IMAGE_EXTS, "moodboard.png", MAX_UPLOAD_BYTES),
    "upload-audio": ("assets/audio", AUDIO_EXTS, "voice.wav", MAX_UPLOAD_BYTES),
    "upload-video": ("out", VIDEO_EXTS, "video.mp4", MAX_REF_VIDEO_BYTES),
    "upload-reference": ("reference", VIDEO_EXTS, "reference.mp4", MAX_REF_VIDEO_BYTES),
}


def _delete_asset(slug: str, relative: str, projects_root: Path | None) -> None:
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        root = project_dir(slug, projects_root)
        if not isinstance(relative, str) or not relative.startswith(("reference/", "assets/audio/", "out/")):
            raise ManifestError("仅支持清理对标素材、角色干声与输出文件")
        parts = relative.split("/")
        if not all(valid_component(part) for part in parts):
            raise ManifestError("素材路径无效")
        target = sandbox_path(root, relative)
        if not target.is_file():
            raise ManifestError("找不到要删除的素材文件")
        changed = False
        for actor in data["entities"]["actors"].values():
            voice = actor.get("voice_profile") or {}
            if os.path.normcase(voice.get("ref_audio_path") or "") == os.path.normcase(relative):
                voice["ref_audio_path"] = None
                changed = True
        for unit in data["units"].values():
            aux = unit.get("aux_inputs") or []
            kept = [item for item in aux if os.path.normcase(item) != os.path.normcase(relative)]
            if len(kept) != len(aux):
                unit["aux_inputs"] = kept
                changed = True
        if parts[0] == "out" and target.suffix.lower() in VIDEO_EXTS:
            clip_id = f"{parts[1]}/{target.stem}" if len(parts) > 2 else target.stem
            reviews = data.get("video_reviews", {})
            if reviews.pop(clip_id, None) is not None:
                changed = True
            # Older projects keyed reviews by stem alone.
            if target.stem in reviews and not any(
                p != target and p.stem == target.stem and p.suffix.lower() in VIDEO_EXTS
                for p in (root / "out").rglob("*") if p.is_file()
            ):
                del reviews[target.stem]
                changed = True
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".delete-") as staging:
            hidden = Path(staging) / target.name
            target.rename(hidden)
            try:
                if changed:
                    save_manifest(slug, data, projects_root)
            except OSError:
                hidden.rename(target)
                raise
        if len(parts) == 2 and parts[0] == "reference" and target.suffix.lower() in VIDEO_EXTS:
            cleanup_breakdown(root, relative)
            cleanup_replica_for_source(root, relative)


def find_available_port(host: str, start_port: int, span: int = 25) -> int:
    if start_port == 0:
        return 0
    for port in range(start_port, start_port + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            # Windows allows a second SO_REUSEADDR listener on a live darkroom's port.
            option = socket.SO_EXCLUSIVEADDRUSE if os.name == "nt" else socket.SO_REUSEADDR
            sock.setsockopt(socket.SOL_SOCKET, option, 1)
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    return 0


def _handler(default_slug: str | None, projects_root: Path | None, registry_root: Path | None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "NB-AI-VEDIO/2.0"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _json(self, data: Any, status: int = 200, head_only: bool = False) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _error(self, status: int, message: str, head_only: bool = False) -> None:
            self._json({"error": message}, status, head_only=head_only)

        def _body_length(self, allow_empty: bool = False, max_bytes: int = MAX_UPLOAD_BYTES) -> int:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ManifestError("Invalid Content-Length") from exc
            if allow_empty and length == 0:
                return 0
            if length <= 0 or length > max_bytes:
                limit_mib = max(1, max_bytes // (1024 * 1024))
                raise ManifestError(f"Body size must be between 1 byte and {limit_mib} MiB")
            return length

        def _body(self, allow_empty: bool = False, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
            length = self._body_length(allow_empty, max_bytes)
            data = self.rfile.read(length)
            if len(data) != length:
                raise ManifestError("上传中断，请重新选择文件")
            return data

        def _upload_media(self, kind: str, query: dict[str, list[str]]) -> None:
            slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
            if not slug:
                raise ManifestError("请先新建或选择一个剧目")
            directory, extensions, default_name, limit = UPLOAD_TYPES[kind]
            name = _extract_filename(query, self.headers, default_name)
            if not valid_component(name) or Path(name).suffix.lower() not in extensions:
                raise ManifestError("文件名或格式无效，支持 " + " / ".join(sorted(extensions)))
            group = query.get("group", [""])[0] if kind == "upload-video" else ""
            if group:
                if not valid_component(group) or not visible_output(Path(group)):
                    raise ManifestError("视频分组名称无效")
                directory += "/" + group
            if kind == "upload-video" and not visible_output(Path(name)):
                raise ManifestError("视频文件名不可使用归档前缀")
            length = self._body_length(max_bytes=limit)
            root = project_dir(slug, projects_root)
            with MANIFEST_LOCK:
                manifest = load_manifest(slug, projects_root)
                created = manifest["project"].get("created_at")
                actor_id = query.get("actor_id", [""])[0] if kind == "upload-audio" else ""
                if actor_id and actor_id not in manifest["entities"]["actors"]:
                    raise ManifestError("未找到要绑定干声的角色")

            # Stage on the same filesystem as the project, without holding the lock while
            # the browser transfers a large video or exposing a partial file to the gallery.
            with tempfile.TemporaryDirectory(prefix=".upload-", dir=root.parent) as staging:
                staged = Path(staging) / "upload"
                with staged.open("wb") as dest:
                    remaining = length
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ManifestError("上传中断，请重新选择文件")
                        dest.write(chunk)
                        remaining -= len(chunk)
                with MANIFEST_LOCK:
                    current = load_manifest(slug, projects_root)["project"]
                    if current.get("created_at") != created:
                        raise ManifestError("上传期间剧目已更换，请重新进入剧目")
                    folder = sandbox_path(root, directory)
                    folder.mkdir(parents=True, exist_ok=True)
                    taken = {p.name.casefold() for p in folder.iterdir()}
                    taken_clips = {Path(n).stem for n in taken if Path(n).suffix in VIDEO_EXTS}
                    base = Path(name)
                    index = 2
                    while name.casefold() in taken or (kind == "upload-video" and Path(name).stem.casefold() in taken_clips):
                        name = f"{base.stem}_{index}{base.suffix}"
                        index += 1
                    relative = f"{directory}/{name}"
                    target = sandbox_path(root, relative)
                    staged.replace(target)
                    result = {"file": relative, "name": name, "size_bytes": length}
                    if actor_id:
                        try:
                            bind_actor_audio(slug, actor_id, relative, projects_root)
                        except (ManifestError, OSError):
                            target.unlink()
                            raise
            self._json(result, HTTPStatus.CREATED)

        def _local_cli_access(self) -> bool:
            # These endpoints use the local user's CLI installations.
            # Check both the peer and the Host used by the browser (DNS rebinding).
            try:
                host = urlparse("//" + self.headers.get("Host", "")).hostname
                return ipaddress.ip_address(self.client_address[0]).is_loopback and (
                    host == "localhost" or ipaddress.ip_address(host or "").is_loopback
                )
            except ValueError:
                return False

        def _serve_project_file(self, slug: str, relative: str, head_only: bool = False) -> None:
            base = project_dir(slug, projects_root).resolve()
            target = (base / relative).resolve()
            if target != base and base not in target.parents:
                self._error(HTTPStatus.FORBIDDEN, "Path escapes project sandbox", head_only=head_only)
                return
            if any(part.startswith(".") for part in target.relative_to(base).parts):
                self._error(HTTPStatus.FORBIDDEN, "请通过工作台查看制作记录", head_only=head_only)
                return
            if not target.is_file():
                self._error(HTTPStatus.NOT_FOUND, "File not found", head_only=head_only)
                return
            size = target.stat().st_size
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            range_hdr = self.headers.get("Range")
            if range_hdr and range_hdr.startswith("bytes=") and size > 0:
                spec = range_hdr[len("bytes="):].split(",", 1)[0].strip()
                raw_start, _, raw_end = spec.partition("-")
                try:
                    if raw_start == "":
                        suffix_len = int(raw_end)
                        start = max(0, size - suffix_len)
                        end = size - 1
                    else:
                        start = int(raw_start)
                        end = int(raw_end) if raw_end else size - 1
                except ValueError:
                    start, end = 0, size - 1
                if start < 0 or start >= size or end < start:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                end = min(end, size - 1)
                length = end - start + 1
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                if head_only:
                    return
                with target.open("rb") as fh:
                    fh.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = fh.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                return

            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            if head_only:
                return
            with target.open("rb") as fh:
                while True:
                    chunk = fh.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

        def _handle_read(self, head_only: bool = False) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if parsed.path in {"/api/script-workshop", "/api/reference-replica", "/api/reference-breakdown"}:
                try:
                    if not self._local_cli_access():
                        self._error(HTTPStatus.FORBIDDEN, "请在本机暗房查看制作数据", head_only=head_only)
                        return
                    slug = query.get("project", [""])[0]
                    if parsed.path == "/api/script-workshop":
                        result = get_workshop(slug, projects_root)
                    elif parsed.path == "/api/reference-replica":
                        result = get_replica(slug, projects_root) or {"enabled": False}
                    else:
                        ref_file = query.get("file", [""])[0]
                        root = project_dir(slug, projects_root)
                        manifest = load_manifest(slug, projects_root)
                        bd, md = load_breakdown(root, ref_file)
                        ev = load_evidence(root, ref_file)
                        diverged = is_markdown_diverged(bd, md)
                        result = {
                            "markdown_diverged": diverged,
                            "warning": MARKDOWN_EDIT_WARNING if diverged else "",
                            "status": "done" if bd else "idle",
                            "breakdown": bd,
                            "report": md,
                            "evidence": ev,
                            "handoff_prompt": build_agent_breakdown_handoff(
                                slug, manifest["project"].get("title", slug), ref_file, ev
                            ),
                        }
                    self._json(result, head_only=head_only)
                except (ValueError, OSError) as exc:
                    self._error(HTTPStatus.BAD_REQUEST, str(exc), head_only=head_only)
                return
            if parsed.path in {"/", "/favicon.ico"}:
                if parsed.path == "/favicon.ico":
                    body = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                            b'<rect width="32" height="32" rx="7" fill="#16191e"/>'
                            b'<path d="M6 11h20v13H6z" fill="#dce0e4"/>'
                            b'<path d="m6 9 19-5 1 4-19 5z" fill="#88a9bd"/></svg>')
                    content_type = "image/svg+xml"
                else:
                    body = render_workbench().encode("utf-8")
                    content_type = "text/html; charset=utf-8"
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if not head_only:
                    self.wfile.write(body)
                return
            if parsed.path == "/api/projects":
                with MANIFEST_LOCK:
                    catalog = _catalog_meta(projects_root, registry_root)
                active = query.get("project", [None])[0] or default_slug
                if not active and catalog["projects"]:
                    active = catalog["projects"][0]["slug"]
                self._json({**catalog, "active_slug": active}, head_only=head_only)
                return
            if parsed.path == "/api/revision":
                try:
                    slug = query.get("project", [None])[0]
                    with MANIFEST_LOCK:
                        exists = (sandbox_path(project_dir(slug, projects_root), "manifest.json").is_file()
                                  if slug else None)
                        result = {"revision": _fingerprint(_inventories(slug, projects_root), slug), "project_exists": exists}
                    self._json(result, head_only=head_only)
                except (ValueError, OSError) as exc:
                    self._error(HTTPStatus.BAD_REQUEST, str(exc), head_only=head_only)
                return
            if parsed.path == "/api/state":
                try:
                    target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        self._json(build_empty_state(projects_root, registry_root), head_only=head_only)
                        return
                    self._json(build_state(target_slug, projects_root, registry_root), head_only=head_only)
                except (ValueError, OSError) as exc:
                    self._error(HTTPStatus.BAD_REQUEST, str(exc), head_only=head_only)
                return
            if parsed.path.startswith("/p/"):
                rest = parsed.path[len("/p/"):]
                if "/files/" in rest:
                    raw_slug, raw_rel = rest.split("/files/", 1)
                    try:
                        self._serve_project_file(unquote(raw_slug), unquote(raw_rel), head_only=head_only)
                    except ManifestError as exc:
                        self._error(HTTPStatus.FORBIDDEN, str(exc), head_only=head_only)
                    return
            if parsed.path.startswith("/files/"):
                target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                if not target_slug:
                    self._error(HTTPStatus.NOT_FOUND, "No active project", head_only=head_only)
                    return
                relative = unquote(parsed.path[len("/files/"):])
                try:
                    self._serve_project_file(target_slug, relative, head_only=head_only)
                except ManifestError as exc:
                    self._error(HTTPStatus.FORBIDDEN, str(exc), head_only=head_only)
                return
            self._error(HTTPStatus.NOT_FOUND, "Not found", head_only=head_only)

        def do_GET(self) -> None:
            self._handle_read(head_only=False)

        def do_HEAD(self) -> None:
            self._handle_read(head_only=True)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            try:
                origin = self.headers.get("Origin")
                if origin and urlparse(origin).netloc != self.headers.get("Host"):
                    self._error(HTTPStatus.FORBIDDEN, "请从本机暗房页面提交修改")
                    return
                if parsed.path == "/api/reference-breakdown-save":
                    if not self._local_cli_access() or self.headers.get("Sec-Fetch-Site") == "cross-site":
                        self._error(HTTPStatus.FORBIDDEN, "请在本机暗房保存拉片修改")
                        return
                    if self.headers.get_content_type() != "application/json":
                        self._error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "请求格式无效")
                        return
                    payload = json.loads(self._body(max_bytes=512 * 1024))
                    if not isinstance(payload, dict) or not isinstance(payload.get("project"), str) or not isinstance(payload.get("file"), str):
                        raise ManifestError("保存拉片请求无效")
                    if payload.get("action") == "confirm_facts":
                        result = confirm_breakdown_facts(payload["project"], payload["file"], str(payload.get("supplement_note") or ""), projects_root=projects_root, resolve_plot_conflict=bool(payload.get("resolve_plot_conflict", False)), mark_confirmed=bool(payload.get("mark_confirmed", True)))
                    elif isinstance(payload.get("breakdown"), dict):
                        result = save_breakdown(
                            payload["project"],
                            payload["file"],
                            payload["breakdown"],
                            projects_root=projects_root,
                            review_status=payload.get("review_status") if isinstance(payload.get("review_status"), str) else None,
                        )
                    elif isinstance(payload.get("markdown"), str):
                        result = save_breakdown_markdown(
                            payload["project"],
                            payload["file"],
                            payload["markdown"],
                            projects_root=projects_root,
                        )
                    else:
                        raise ManifestError("请提供结构化拉片数据或 Markdown 正文")
                    self._json(result)
                    return
                if parsed.path == "/api/script-workshop":
                    if not self._local_cli_access() or self.headers.get("Sec-Fetch-Site") == "cross-site":
                        self._error(HTTPStatus.FORBIDDEN, "请在本机暗房操作剧本工坊")
                        return
                    if self.headers.get_content_type() != "application/json":
                        self._error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "请求格式无效")
                        return
                    payload = json.loads(self._body(max_bytes=512 * 1024))
                    result = workshop_action(payload, projects_root)
                    active_status = (result.get("active_job") or {}).get("status") if isinstance(result, dict) else None
                    self._json(result, HTTPStatus.ACCEPTED if active_status in ("queued", "running") else HTTPStatus.OK)
                    return
                if parsed.path == "/api/reference-replica":
                    if not self._local_cli_access() or self.headers.get("Sec-Fetch-Site") == "cross-site":
                        self._error(HTTPStatus.FORBIDDEN, "请在本机暗房操作原片复刻")
                        return
                    if self.headers.get_content_type() != "application/json":
                        self._error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "请求格式无效")
                        return
                    payload = json.loads(self._body(max_bytes=128 * 1024))
                    result = replica_action(payload, projects_root, registry_root)
                    self._json(result, HTTPStatus.ACCEPTED if result.get("status") == "running" else HTTPStatus.OK)
                    return
                if parsed.path == "/api/projects":
                    payload = json.loads(self._body().decode("utf-8"))
                    title = str(payload.get("title") or "").strip()
                    if not title:
                        raise ManifestError("请填写短片片名")
                    platform = str(payload.get("platform") or "douyin-9x16")
                    image_model = str(payload.get("image_model") or "seedream-5.5")
                    with MANIFEST_LOCK:
                        slug = str(payload.get("slug") or "").strip() or generate_project_slug(title, projects_root)
                        data = init_project(
                            slug,
                            title,
                            platform=platform,
                            image_model=image_model,
                            projects_root=projects_root,
                            registry_root=registry_root,
                        )
                    self._json({"slug": slug, "project": data["project"]}, HTTPStatus.CREATED)
                    return

                if parsed.path in {"/api/projects/rename", "/api/projects/delete", "/api/delete-asset", "/api/canvas-layout"}:
                    payload = json.loads(self._body().decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise ManifestError("请求内容无效")
                    slug = payload.get("project") or payload.get("slug") or query.get("project", [None])[0]
                    if not slug and parsed.path in {"/api/delete-asset", "/api/canvas-layout"}:
                        slug = default_slug
                    if not slug:
                        raise ManifestError("请选择要操作的剧目")
                    if parsed.path == "/api/projects/rename":
                        data = rename_project(slug, payload.get("title"), projects_root)
                        result = {"slug": slug, "project": data["project"]}
                    elif parsed.path == "/api/projects/delete":
                        delete_project(slug, projects_root)
                        result = {"deleted": True, "slug": slug}
                    elif parsed.path == "/api/delete-asset":
                        relative = payload.get("file")
                        _delete_asset(slug, relative, projects_root)
                        result = {"deleted": True, "file": relative}
                    else:
                        with MANIFEST_LOCK:
                            load_manifest(slug, projects_root)
                            root = project_dir(slug, projects_root)
                            if "layout" in payload:
                                layout = _canvas_layout(payload["layout"])
                                atomic_write_json(sandbox_path(root, ".canvas_layout.json"), layout)
                            else:
                                layout = _read_canvas_layout(root)
                            result = {"canvas_layout": layout}
                    self._json(result)
                    return

                if parsed.path.removeprefix("/api/") in UPLOAD_TYPES and parsed.path.startswith("/api/"):
                    self._upload_media(parsed.path.removeprefix("/api/"), query)
                    return

                if parsed.path == "/api/script":
                    payload = json.loads(self._body().decode("utf-8"))
                    target_slug = _resolve_slug(payload.get("project") or query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    content = str(payload.get("content") or "")
                    if not content.strip():
                        raise ManifestError("剧本内容不能为空")
                    with MANIFEST_LOCK:
                        root = project_dir(target_slug, projects_root)
                        script_path = root / "01_script_pack.md"
                        tmp = root / "01_script_pack.md.tmp"
                        tmp.write_text(content, encoding="utf-8")
                        tmp.replace(script_path)
                        mdata = load_manifest(target_slug, projects_root)
                        extracted_style = extract_fixed_style_sentence(content)
                        if extracted_style:
                            if not mdata["project"].get("script_locked") or not mdata["project"].get("fixed_style_sentence"):
                                mdata["project"]["fixed_style_sentence"] = extracted_style
                                save_manifest(target_slug, mdata, projects_root)
                        from .script_workshop import _read_state, _record_version, _save_state, validate_script_pack
                        ws_state = _read_state(root, mdata, content)
                        ws_state["step"] = 3
                        qa = validate_script_pack(content)
                        _record_version(root, ws_state, content, source="manual", summary="手动编辑保存", qa=qa)
                        _save_state(root, ws_state)
                        info = _read_script_pack(root)
                    self._json({"saved": True, "script_pack": info})
                    return

                if parsed.path == "/api/lock-script":
                    raw = self._body(allow_empty=True)
                    payload = json.loads(raw.decode("utf-8")) if raw else {}
                    target_slug = _resolve_slug(payload.get("project") or query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    data = lock_script(target_slug, projects_root)
                    self._json(
                        {
                            "locked": True,
                            "locked_at": data["project"].get("script_locked_at"),
                            "project": data["project"],
                        }
                    )
                    return

                if parsed.path == "/api/upload":
                    target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    unit_id = query.get("unit_id", [""])[0]
                    filename = _extract_filename(query, self.headers, "upload.png")
                    body = self._body()
                    result = ingest_bytes(
                        target_slug,
                        unit_id,
                        body,
                        filename,
                        parent_version=query.get("parent_version", [None])[0],
                        model=query.get("model", [None])[0],
                        markup_file=query.get("markup_file", [None])[0],
                        projects_root=projects_root,
                    )
                    self._json(result, HTTPStatus.CREATED if not result.get("duplicate") else HTTPStatus.OK)
                    return

                if parsed.path == "/api/upload-markup":
                    target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    unit_id = query.get("unit_id", [""])[0]
                    filename = _extract_filename(query, self.headers, "markup.png")
                    body = self._body()
                    relative = attach_markup_bytes(target_slug, unit_id, body, filename, projects_root)
                    self._json({"file": relative}, HTTPStatus.CREATED)
                    return

                if parsed.path == "/api/review":
                    content = self._body()
                    payload = json.loads(content.decode("utf-8"))
                    target_slug = _resolve_slug(payload.get("project"), default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    unit_id = str(payload.get("unit_id", ""))
                    with MANIFEST_LOCK:
                        data = set_review(target_slug, unit_id, str(payload.get("status", "")),
                                          version=payload.get("version"), note=str(payload.get("note", "")),
                                          fallback_route=payload.get("fallback_route"), projects_root=projects_root)
                    root_dir = project_dir(target_slug, projects_root)
                    ready, blockers = phase4_status(data, project_root=root_dir)
                    self._json(
                        {
                            "unit": data["units"][unit_id],
                            "phase4_ready": ready,
                            "phase4_blockers": blockers,
                            "phase4_by_act": phase4_by_act(data, project_root=root_dir),
                        }
                    )
                    return

                if parsed.path == "/api/video-review":
                    content = self._body()
                    payload = json.loads(content.decode("utf-8"))
                    target_slug = _resolve_slug(payload.get("project") or query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    clip_id = str(payload.get("clip_id", "")).strip().strip("/")
                    with MANIFEST_LOCK:
                        version = payload.get("media_version")
                        if version is not None:
                            root = project_dir(target_slug, projects_root)
                            videos = _scan_output_videos(root, project_inventory(root))
                            if not any(c["clip_id"] == clip_id and c["media_version"] == version
                                       for c in videos["clips"] + videos["finals"]):
                                self._json({"changed": True, "message": "视频已有更新，请重新播放后确认。"})
                                return
                        data = set_video_review(target_slug, clip_id, str(payload.get("status", "")),
                                                note=str(payload.get("note", "")), projects_root=projects_root, media_version=version)
                    self._json({"review": data["video_reviews"][clip_id], "video_reviews": data["video_reviews"]})
                    return

                if parsed.path == "/api/lint":
                    raw = self._body(allow_empty=True)
                    payload = json.loads(raw.decode("utf-8")) if raw else {}
                    target_slug = _resolve_slug(payload.get("project") or query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    mode = str(payload.get("mode") or "ready")
                    with MANIFEST_LOCK:
                        data = load_manifest(target_slug, projects_root)
                        findings = lint_manifest(
                            data,
                            registry_root=registry_root,
                            project_root=project_dir(target_slug, projects_root),
                            mode=mode,
                        )
                        result = lint_summary(findings)
                        has_global_p0 = any(f.level == "P0" and not f.unit_id for f in findings)
                        p0_by_unit = {f.unit_id for f in findings if f.level == "P0" and f.unit_id}
                        for uid, unit in data.get("units", {}).items():
                            if mode == "ready":
                                unit["lint_status"] = "FAIL" if (has_global_p0 or uid in p0_by_unit) else "PASS"
                            elif has_global_p0 or uid in p0_by_unit:
                                # Planning mode never promotes lint_status to PASS (prevents bypassing phase4_ready).
                                unit["lint_status"] = "FAIL"
                        data["last_lint"] = {"mode": mode, **result}
                        save_manifest(target_slug, data, projects_root)
                    self._json(result)
                    return

                if parsed.path == "/api/lint-video":
                    raw = self._body(allow_empty=True)
                    payload = json.loads(raw.decode("utf-8")) if raw else {}
                    target_slug = _resolve_slug(payload.get("project") or query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    root = project_dir(target_slug, projects_root).resolve()
                    req_file = str(payload.get("file") or "").strip()
                    if req_file:
                        target_file = (root / req_file).resolve()
                        if target_file != root and root not in target_file.parents:
                            raise ManifestError("Video script path escapes project sandbox")
                    else:
                        scripts = _scan_video_scripts(root)
                        if not scripts:
                            raise ManifestError("本项目尚未生成 shots/*.md 视频分镜提示词文件")
                        target_file = (root / scripts[0]).resolve()
                    model_id = str(payload.get("model") or "").strip() or None
                    act_id = str(payload.get("act") or "").strip() or None
                    with MANIFEST_LOCK:
                        data = load_manifest(target_slug, projects_root)
                        result = lint_video_file(
                            target_file,
                            model_id=model_id,
                            project_root=root,
                            manifest=data,
                            registry_root=registry_root,
                            act=act_id,
                        )
                        data["last_video_lint"] = result
                        data.setdefault("video_lint_by_file", {})[result.get("file", target_file.name)] = result
                        save_manifest(target_slug, data, projects_root)
                    self._json(result)
                    return

                self._error(HTTPStatus.NOT_FOUND, "Not found")
            except (ManifestError, ValueError, OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))

    return Handler


def make_server(
    slug: str | None = None,
    host: str = "127.0.0.1",
    port: int = 8765,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
    auto_port: bool = False,
) -> ThreadingHTTPServer:
    chosen_port = find_available_port(host, port) if auto_port else port
    return ThreadingHTTPServer((host, chosen_port), _handler(slug, projects_root, registry_root))


