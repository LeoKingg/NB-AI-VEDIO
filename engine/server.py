from __future__ import annotations

import json
import mimetypes
import socket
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
    generate_project_slug,
    init_project,
    list_projects,
    load_manifest,
    lock_script,
    phase4_status,
    project_dir,
    save_manifest,
    set_review,
)
from .registry import REGISTRY_ROOT, load_models, load_platforms
from .ui_template import render_workbench


MAX_UPLOAD_BYTES = 32 * 1024 * 1024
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


def _scan_output_videos(root: Path) -> dict[str, list[dict[str, Any]]]:
    finals: list[dict[str, Any]] = []
    clips: list[dict[str, Any]] = []
    qa_sheets: list[dict[str, str]] = []
    out_dir = root / "out"
    if not out_dir.is_dir():
        return {"finals": finals, "clips": clips, "qa_sheets": qa_sheets}
    for path in sorted(out_dir.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel = path.relative_to(out_dir)
        if "old" in rel.parts:
            continue
        rel_root = path.relative_to(root).as_posix()
        suffix = path.suffix.lower()
        if suffix in VIDEO_EXTS:
            entry = {
                "name": path.stem,
                "filename": path.name,
                "file": rel_root,
                "size_bytes": path.stat().st_size,
            }
            if len(rel.parts) == 1:
                finals.append(entry)
            else:
                clips.append(entry)
        elif suffix in IMAGE_EXTS:
            qa_sheets.append({"name": path.name, "file": rel_root})
    return {"finals": finals, "clips": clips, "qa_sheets": qa_sheets}


def build_state(slug: str, projects_root: Path | None = None, registry_root: Path | None = None) -> dict[str, Any]:
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        root = project_dir(slug, projects_root)
        ready, blockers = phase4_status(manifest, project_root=root)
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
            "storyboard": storyboard,
            "breathing_warnings": _compute_breathing_warnings(storyboard),
            "script_pack": _read_script_pack(root),
            "moodboard": moodboard,
            "contact_sheets": contact_sheets,
            "reference_videos": ref_videos,
            "videos": _scan_output_videos(root),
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
        "storyboard": [],
        "breathing_warnings": {},
        "script_pack": {"exists": False, "file": "01_script_pack.md", "content": "", "has_body": False},
        "moodboard": [],
        "contact_sheets": [],
        "reference_videos": [],
        "videos": {"finals": [], "clips": [], "qa_sheets": []},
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

        def _json(self, data: Any, status: int = 200) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status: int, message: str) -> None:
            self._json({"error": message}, status)

        def _body(self, allow_empty: bool = False) -> bytes:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ManifestError("Invalid Content-Length") from exc
            if allow_empty and length == 0:
                return b""
            if length <= 0 or length > MAX_UPLOAD_BYTES:
                raise ManifestError("Body size must be between 1 byte and 32 MiB")
            return self.rfile.read(length)

        def _serve_project_file(self, slug: str, relative: str) -> None:
            base = project_dir(slug, projects_root).resolve()
            target = (base / relative).resolve()
            if target != base and base not in target.parents:
                self._error(HTTPStatus.FORBIDDEN, "Path escapes project sandbox")
                return
            if not target.is_file():
                self._error(HTTPStatus.NOT_FOUND, "File not found")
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
            with target.open("rb") as fh:
                while True:
                    chunk = fh.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if parsed.path == "/":
                body = render_workbench().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/api/projects":
                catalog = _catalog_meta(projects_root, registry_root)
                active = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                self._json({**catalog, "active_slug": active})
                return
            if parsed.path == "/api/state":
                try:
                    target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                    if not target_slug:
                        self._json(build_empty_state(projects_root, registry_root))
                        return
                    self._json(build_state(target_slug, projects_root, registry_root))
                except ManifestError as exc:
                    self._error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            if parsed.path.startswith("/p/"):
                rest = parsed.path[len("/p/"):]
                if "/files/" in rest:
                    raw_slug, raw_rel = rest.split("/files/", 1)
                    try:
                        self._serve_project_file(unquote(raw_slug), unquote(raw_rel))
                    except ManifestError as exc:
                        self._error(HTTPStatus.FORBIDDEN, str(exc))
                    return
            if parsed.path.startswith("/files/"):
                target_slug = _resolve_slug(query.get("project", [None])[0], default_slug, projects_root)
                if not target_slug:
                    self._error(HTTPStatus.NOT_FOUND, "No active project")
                    return
                relative = unquote(parsed.path[len("/files/"):])
                try:
                    self._serve_project_file(target_slug, relative)
                except ManifestError as exc:
                    self._error(HTTPStatus.FORBIDDEN, str(exc))
                return
            self._error(HTTPStatus.NOT_FOUND, "Not found")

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
                    data = set_review(
                        target_slug,
                        unit_id,
                        str(payload.get("status", "")),
                        version=payload.get("version"),
                        note=str(payload.get("note", "")),
                        fallback_route=payload.get("fallback_route"),
                        projects_root=projects_root,
                    )
                    ready, blockers = phase4_status(data, project_root=project_dir(target_slug, projects_root))
                    self._json({"unit": data["units"][unit_id], "phase4_ready": ready, "phase4_blockers": blockers})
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
                        p0_by_unit = {f.unit_id for f in findings if f.level == "P0" and f.unit_id}
                        for uid, unit in data.get("units", {}).items():
                            unit["lint_status"] = "FAIL" if uid in p0_by_unit else "PASS"
                        data["last_lint"] = {"mode": mode, **result}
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
    target.write_text(render_workbench(build_state(slug, projects_root, registry_root)), encoding="utf-8")
    return target
