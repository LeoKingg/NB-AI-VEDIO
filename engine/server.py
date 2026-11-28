from __future__ import annotations

import base64
import json
import mimetypes
import shutil
import socket
import subprocess
import tempfile
import zipfile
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
    extract_fixed_style_sentence,
    generate_project_slug,
    init_project,
    list_projects,
    load_manifest,
    lock_script,
    normalize_act_id,
    phase4_by_act,
    phase4_status,
    project_dir,
    save_manifest,
    set_review,
    set_video_review,
)
from .ref_intake import intake_reference
from .registry import REGISTRY_ROOT, load_models, load_platforms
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


def _catalog_meta(projects_root: Path | None, registry_root: Path | None) -> dict[str, Any]:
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
    return {
        "projects": list_projects(projects_root),
        "platforms": platform_list,
        "image_models": image_models,
    }


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}


def _read_script_pack(root: Path) -> dict[str, Any]:
    path = root / "01_script_pack.md"
    if not path.is_file():
        return {"exists": False, "file": "01_script_pack.md", "content": "", "has_body": False}
    content = path.read_text(encoding="utf-8")
    meaningful = [line for line in content.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return {
        "exists": True,
        "file": "01_script_pack.md",
        "content": content,
        "has_body": bool(meaningful),
    }


def _scan_reference_assets(root: Path) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, Any]]]:
    moodboard: list[dict[str, str]] = []
    mb_dir = root / "reference" / "moodboard"
    if mb_dir.is_dir():
        for path in sorted(mb_dir.iterdir()):
            if path.is_file() and not path.name.startswith(".") and path.suffix.lower() in IMAGE_EXTS:
                moodboard.append({"name": path.name, "file": path.relative_to(root).as_posix()})

    contact_sheets: list[dict[str, str]] = []
    contact_dir = root / "reference" / "contact"
    if contact_dir.is_dir():
        for path in sorted(contact_dir.glob("contact_sheet*.jpg")):
            if path.is_file():
                contact_sheets.append({"name": path.name, "file": path.relative_to(root).as_posix()})

    ref_videos: list[dict[str, Any]] = []
    ref_dir = root / "reference"
    if ref_dir.is_dir():
        for path in sorted(ref_dir.iterdir()):
            if path.is_file() and not path.name.startswith(".") and path.suffix.lower() in VIDEO_EXTS:
                ref_videos.append(
                    {
                        "name": path.name,
                        "file": path.relative_to(root).as_posix(),
                        "size_bytes": path.stat().st_size,
                    }
                )
    return moodboard, contact_sheets, ref_videos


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
            parsed = parse_video_document(path.read_text(encoding="utf-8"))
        except OSError:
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
    for path in sorted(out_dir.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel = path.relative_to(out_dir)
        if "old" in rel.parts or any(part.startswith("_") for part in rel.parts):
            continue
        rel_root = path.relative_to(root).as_posix()
        suffix = path.suffix.lower()
        if suffix in VIDEO_EXTS:
            group = rel.parts[0] if len(rel.parts) > 1 else ""
            clip_id = f"{group}/{path.stem}" if group else path.stem
            row = script_meta.get((group, path.stem)) or script_meta.get(("", path.stem)) or {}
            rev = reviews.get(clip_id) or reviews.get(path.stem) or {"clip_id": clip_id, "status": "pending", "note": ""}
            poster_file = row.get("poster_file") or _resolve_clip_poster(group, path.stem, row.get("first_frame"), root, manifest)
            entry = {
                "clip_id": clip_id,
                "group": group,
                "name": path.stem,
                "filename": path.name,
                "file": rel_root,
                "size_bytes": path.stat().st_size,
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
        catalog = _catalog_meta(projects_root, registry_root)
        moodboard, contact_sheets, ref_videos = _scan_reference_assets(root)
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
            "moodboard": moodboard,
            "contact_sheets": contact_sheets,
            "reference_videos": ref_videos,
            "videos": _scan_output_videos(root, manifest.get("video_reviews"), manifest=manifest),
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
        "videos": {"finals": [], "clips": [], "qa_sheets": []},
        "video_scripts": [],
        **catalog,
    }


def _extract_filename(query: dict[str, list[str]], headers: Any, default: str) -> str:
    from_query = query.get("filename", [None])[0]
    if from_query:
        return unquote(from_query)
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


def find_available_port(host: str, start_port: int, span: int = 25) -> int:
    if start_port == 0:
        return 0
    for port in range(start_port, start_port + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    return start_port


def _handler(default_slug: str | None, projects_root: Path | None, registry_root: Path | None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "NB-AI-VEDIO/1.0"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _json(self, data: Any, status: int = 200, head_only: bool = False) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _error(self, status: int, message: str, head_only: bool = False) -> None:
            self._json({"error": message}, status, head_only=head_only)

        def _body(self, allow_empty: bool = False, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ManifestError("Invalid Content-Length") from exc
            if allow_empty and length == 0:
                return b""
            if length <= 0 or length > max_bytes:
                limit_mib = max(1, max_bytes // (1024 * 1024))
                raise ManifestError(f"Body size must be between 1 byte and {limit_mib} MiB")
            return self.rfile.read(length)

        def _serve_project_file(self, slug: str, relative: str, head_only: bool = False) -> None:
            base = project_dir(slug, projects_root).resolve()
            target = (base / relative).resolve()
            if target != base and base not in target.parents:
                self._error(HTTPStatus.FORBIDDEN, "Path escapes project sandbox", head_only=head_only)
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
            if parsed.path == "/":
                body = render_workbench().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if not head_only:
                    self.wfile.write(body)
                return
            if parsed.path == "/api/projects":
                catalog = _catalog_meta(projects_root, registry_root)
                active = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                self._json({**catalog, "active_slug": active}, head_only=head_only)
                return
            if parsed.path == "/api/state":
                try:
                    target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        self._json(build_empty_state(projects_root, registry_root), head_only=head_only)
                        return
                    self._json(build_state(target_slug, projects_root, registry_root), head_only=head_only)
                except ManifestError as exc:
                    self._error(HTTPStatus.BAD_REQUEST, str(exc), head_only=head_only)
                return
            if parsed.path == "/api/export-bundle":
                try:
                    target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        self._error(HTTPStatus.BAD_REQUEST, "请先新建或选择一个剧目", head_only=head_only)
                        return
                    bundle_path = export_bundle(target_slug, projects_root, registry_root)
                    size = bundle_path.stat().st_size
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                    self.send_header("Content-Disposition", f'attachment; filename="{bundle_path.name}"')
                    self.send_header("Content-Length", str(size))
                    self.end_headers()
                    if not head_only:
                        with bundle_path.open("rb") as fh:
                            while True:
                                chunk = fh.read(65536)
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                except ManifestError as exc:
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
                if parsed.path == "/api/projects":
                    payload = json.loads(self._body().decode("utf-8"))
                    title = str(payload.get("title") or "").strip()
                    if not title:
                        raise ManifestError("请填写短片片名")
                    slug = str(payload.get("slug") or "").strip() or generate_project_slug(title, projects_root)
                    platform = str(payload.get("platform") or "douyin-9x16")
                    image_model = str(payload.get("image_model") or "seedream-5.5")
                    with MANIFEST_LOCK:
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
                        extracted_style = extract_fixed_style_sentence(content)
                        if extracted_style:
                            mdata = load_manifest(target_slug, projects_root)
                            if not mdata["project"].get("script_locked") or not mdata["project"].get("fixed_style_sentence"):
                                mdata["project"]["fixed_style_sentence"] = extracted_style
                                save_manifest(target_slug, mdata, projects_root)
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

                if parsed.path == "/api/upload-reference":
                    target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    raw_name = _extract_filename(query, self.headers, "reference.mp4")
                    safe_name = Path(raw_name.replace("\\", "/")).name.strip()
                    if not safe_name or safe_name in {".", ".."}:
                        safe_name = "reference.mp4"
                    suffix = Path(safe_name).suffix.lower()
                    if suffix not in VIDEO_EXTS:
                        raise ManifestError("仅支持上传 mp4 / mov / webm / mkv 格式对标视频")
                    body = self._body(max_bytes=MAX_REF_VIDEO_BYTES)
                    root = project_dir(target_slug, projects_root)
                    ref_dir = root / "reference"
                    ref_dir.mkdir(parents=True, exist_ok=True)
                    target_path = ref_dir / safe_name
                    target_path.write_bytes(body)
                    try:
                        intake_res = intake_reference(target_slug, target_path, projects_root=projects_root)
                    except ManifestError as exc:
                        intake_res = {"status": "error", "message": str(exc)}
                    self._json(
                        {
                            "file": target_path.relative_to(root).as_posix(),
                            "name": safe_name,
                            "size_bytes": len(body),
                            "intake": intake_res,
                        },
                        HTTPStatus.CREATED,
                    )
                    return

                if parsed.path == "/api/review":
                    content = self._body()
                    payload = json.loads(content.decode("utf-8"))
                    target_slug = _resolve_slug(payload.get("project"), default_slug, projects_root)
                    if not target_slug:
                        raise ManifestError("请先新建或选择一个剧目")
                    unit_id = str(payload.get("unit_id", ""))
                    data = set_review(
                        target_slug,
                        unit_id,
                        str(payload.get("status", "")),
                        version=payload.get("version"),
                        note=str(payload.get("note", "")),
                        fallback_route=payload.get("fallback_route"),
                        projects_root=projects_root,
                    )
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
                    data = set_video_review(
                        target_slug,
                        clip_id,
                        str(payload.get("status", "")),
                        note=str(payload.get("note", "")),
                        projects_root=projects_root,
                    )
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


def export_html(slug: str, projects_root: Path | None = None, registry_root: Path | None = None) -> Path:
    directory = project_dir(slug, projects_root)
    target = directory / "exports" / "workbench.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_workbench(build_state(slug, projects_root, registry_root), asset_prefix="../"), encoding="utf-8")
    return target


def _collect_bundle_files(root: Path, state: dict[str, Any]) -> list[str]:
    rels: set[str] = set()
    manifest = state.get("manifest") or {}
    for unit in (manifest.get("units") or {}).values():
        for ver in unit.get("versions") or []:
            if ver.get("file"):
                rels.add(str(ver["file"]))
            if ver.get("markup_file"):
                rels.add(str(ver["markup_file"]))
        for aux in unit.get("aux_inputs") or []:
            if aux:
                rels.add(str(aux))
    for group_key in ("moodboard", "contact_sheets", "reference_videos"):
        for item in state.get(group_key) or []:
            if item.get("file"):
                rels.add(str(item["file"]))
    videos = state.get("videos") or {}
    for group_key in ("finals", "clips", "qa_sheets"):
        for item in videos.get(group_key) or []:
            if item.get("file"):
                rels.add(str(item["file"]))
    out_dir = root / "out"
    if out_dir.is_dir():
        for srt in out_dir.glob("*.srt"):
            if srt.is_file():
                rels.add(srt.relative_to(root).as_posix())

    safe_rels: list[str] = []
    resolved_root = root.resolve()
    for rel in sorted(rels):
        candidate = (resolved_root / rel).resolve()
        if candidate == resolved_root or resolved_root not in candidate.parents:
            continue
        if candidate.is_file():
            safe_rels.append(candidate.relative_to(resolved_root).as_posix())
    return safe_rels


def export_bundle(slug: str, projects_root: Path | None = None, registry_root: Path | None = None) -> Path:
    directory = project_dir(slug, projects_root)
    state = build_state(slug, projects_root, registry_root)
    html = render_workbench(state, asset_prefix="./")
    exports_dir = directory / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    target = exports_dir / f"{slug}_review_bundle.zip"
    tmp = exports_dir / f".{slug}_review_bundle.zip.tmp"

    media_exts = IMAGE_EXTS | VIDEO_EXTS | {".zip", ".gz", ".mp3", ".aac", ".m4a"}
    with zipfile.ZipFile(tmp, "w") as zf:
        zf.writestr("index.html", html.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr(
            "README.txt",
            (
                f"NB-AI-VEDIO 离线审片包 · {state.get('manifest', {}).get('project', {}).get('title', slug)}\n"
                "使用方式：解压本压缩包后，直接双击打开 index.html 即可在电脑/手机浏览器完整离线审阅剧本、分镜图、预演与成片视频。\n"
            ).encode("utf-8"),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        for rel in _collect_bundle_files(directory, state):
            src = directory / rel
            compress = zipfile.ZIP_STORED if src.suffix.lower() in media_exts else zipfile.ZIP_DEFLATED
            zf.write(src, arcname=rel, compress_type=compress)
    tmp.replace(target)
    return target


def _encode_image_data_uri(src: Path, *, max_width: int = 960, ffmpeg_bin: str | None = None, tmp_dir: Path | None = None) -> str:
    raw = src.read_bytes()
    if ffmpeg_bin and tmp_dir and len(raw) > 45_000:
        out_jpg = tmp_dir / f"{src.stem}_{abs(hash(str(src))) % 100000}.jpg"
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-i",
                str(src),
                "-vf",
                f"scale='min({max_width},iw)':-2",
                "-q:v",
                "6",
                "-frames:v",
                "1",
                str(out_jpg),
            ],
            capture_output=True,
            check=False,
        )
        if proc.returncode == 0 and out_jpg.is_file() and out_jpg.stat().st_size < len(raw):
            b64 = base64.b64encode(out_jpg.read_bytes()).decode("ascii")
            return f"data:image/jpeg;base64,{b64}"
    mime = mimetypes.guess_type(src.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _encode_video_preview_data_uri(
    src: Path,
    *,
    max_width: int = 640,
    max_raw_bytes: int = 3_500_000,
    ffmpeg_bin: str | None = None,
    tmp_dir: Path | None = None,
) -> str | None:
    if ffmpeg_bin and tmp_dir:
        out_mp4 = tmp_dir / f"{src.stem}_preview.mp4"
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-i",
                str(src),
                "-vf",
                f"scale='min({max_width},iw)':-2",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "30",
                "-c:a",
                "aac",
                "-b:a",
                "48k",
                "-ac",
                "1",
                "-movflags",
                "+faststart",
                str(out_mp4),
            ],
            capture_output=True,
            check=False,
        )
        if proc.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size <= max_raw_bytes:
            return f"data:video/mp4;base64,{base64.b64encode(out_mp4.read_bytes()).decode('ascii')}"
    if src.stat().st_size <= max_raw_bytes:
        return f"data:video/mp4;base64,{base64.b64encode(src.read_bytes()).decode('ascii')}"
    return None


def export_artifact(
    slug: str,
    out_path: str | Path | None = None,
    *,
    include_final_video: bool = True,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Export a 100% self-contained interactive standalone Darkroom HTML (zero localhost required)."""
    directory = project_dir(slug, projects_root)
    resolved_root = directory.resolve()
    state = build_state(slug, projects_root, registry_root)
    ffmpeg_bin = shutil.which("ffmpeg")

    image_rels: dict[str, int] = {}
    manifest = state.get("manifest") or {}
    for unit in (manifest.get("units") or {}).values():
        for ver in unit.get("versions") or []:
            if ver.get("file"):
                image_rels[str(ver["file"])] = 960
            if ver.get("markup_file"):
                image_rels[str(ver["markup_file"])] = 960
        for aux in unit.get("aux_inputs") or []:
            if aux:
                image_rels[str(aux)] = 960
    for item in state.get("moodboard") or []:
        if item.get("file"):
            image_rels[str(item["file"])] = 960
    for item in state.get("contact_sheets") or []:
        if item.get("file"):
            image_rels[str(item["file"])] = 1280
    videos = state.get("videos") or {}
    for item in videos.get("qa_sheets") or []:
        if item.get("file"):
            image_rels[str(item["file"])] = 1280

    embedded_assets: dict[str, str] = {}
    embedded_videos = 0
    with tempfile.TemporaryDirectory(prefix="nb_artifact_") as tmp:
        tmp_dir = Path(tmp)
        for rel, max_w in sorted(image_rels.items()):
            cand = (resolved_root / rel).resolve()
            if cand == resolved_root or resolved_root not in cand.parents or not cand.is_file():
                continue
            embedded_assets[rel] = _encode_image_data_uri(cand, max_width=max_w, ffmpeg_bin=ffmpeg_bin, tmp_dir=tmp_dir)
        if include_final_video:
            for fin in (videos.get("finals") or [])[:1]:
                rel = str(fin.get("file") or "")
                if not rel:
                    continue
                cand = (resolved_root / rel).resolve()
                if cand == resolved_root or resolved_root not in cand.parents or not cand.is_file():
                    continue
                uri = _encode_video_preview_data_uri(cand, ffmpeg_bin=ffmpeg_bin, tmp_dir=tmp_dir)
                if uri:
                    embedded_assets[rel] = uri
                    embedded_videos += 1

    target = Path(out_path) if out_path else (directory / "exports" / f"{slug}_darkroom.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    html = render_workbench(state, asset_prefix="./", embedded_assets=embedded_assets)
    tmp_file = target.parent / f".{target.name}.tmp"
    tmp_file.write_text(html, encoding="utf-8")
    tmp_file.replace(target)
    return {
        "status": "exported",
        "file": str(target),
        "size_bytes": target.stat().st_size,
        "embedded_images": len(embedded_assets) - embedded_videos,
        "embedded_videos": embedded_videos,
    }


