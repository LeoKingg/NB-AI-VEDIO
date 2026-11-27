from __future__ import annotations

import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .ingest import attach_markup_bytes, ingest_bytes
from .manifest import MANIFEST_LOCK, ManifestError, load_manifest, phase4_status, project_dir, set_review
from .registry import REGISTRY_ROOT, load_models, load_platforms
from .ui_template import render_workbench


MAX_UPLOAD_BYTES = 32 * 1024 * 1024


def build_state(slug: str, projects_root: Path | None = None, registry_root: Path | None = None) -> dict[str, Any]:
    manifest = load_manifest(slug, projects_root)
    ready, blockers = phase4_status(manifest)
    storyboard = sorted(
        (unit for unit in manifest.get("units", {}).values() if unit.get("layer") == "shot"),
        key=lambda unit: (str(unit.get("act", "")), int(unit.get("shot_order", 999999)), str(unit.get("keyframe_slot", ""))),
    )
    platforms = load_platforms(registry_root or REGISTRY_ROOT)
    return {
        "manifest": manifest,
        "platform": platforms.get(manifest["project"].get("platform")),
        "models": load_models(registry_root or REGISTRY_ROOT),
        "phase4_ready": ready,
        "phase4_blockers": blockers,
        "storyboard": storyboard,
    }


def _handler(slug: str, projects_root: Path | None, registry_root: Path | None):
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

        def _body(self) -> bytes:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ManifestError("Invalid Content-Length") from exc
            if length <= 0 or length > MAX_UPLOAD_BYTES:
                raise ManifestError("Body size must be between 1 byte and 32 MiB")
            return self.rfile.read(length)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/":
                body = render_workbench().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/api/state":
                self._json(build_state(slug, projects_root, registry_root))
                return
            if parsed.path.startswith("/files/"):
                base = project_dir(slug, projects_root).resolve()
                relative = unquote(parsed.path[len("/files/"):])
                target = (base / relative).resolve()
                if target != base and base not in target.parents:
                    self._error(HTTPStatus.FORBIDDEN, "Path escapes project sandbox")
                    return
                if not target.is_file():
                    self._error(HTTPStatus.NOT_FOUND, "File not found")
                    return
                body = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self._error(HTTPStatus.NOT_FOUND, "Not found")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            try:
                if parsed.path == "/api/upload":
                    unit_id = query.get("unit_id", [""])[0]
                    filename = self.headers.get("X-Filename", "upload.png")
                    body = self._body()
                    with MANIFEST_LOCK:
                        result = ingest_bytes(
                            slug, unit_id, body, filename,
                            parent_version=query.get("parent_version", [None])[0],
                            model=query.get("model", [None])[0],
                            markup_file=query.get("markup_file", [None])[0],
                            projects_root=projects_root,
                        )
                    self._json(result, HTTPStatus.CREATED if not result.get("duplicate") else HTTPStatus.OK)
                    return
                if parsed.path == "/api/upload-markup":
                    unit_id = query.get("unit_id", [""])[0]
                    filename = self.headers.get("X-Filename", "markup.png")
                    body = self._body()
                    with MANIFEST_LOCK:
                        relative = attach_markup_bytes(slug, unit_id, body, filename, projects_root)
                    self._json({"file": relative}, HTTPStatus.CREATED)
                    return
                if parsed.path == "/api/review":
                    content = self._body()
                    payload = json.loads(content.decode("utf-8"))
                    with MANIFEST_LOCK:
                        data = set_review(
                            slug, str(payload.get("unit_id", "")), str(payload.get("status", "")),
                            version=payload.get("version"), note=str(payload.get("note", "")),
                            fallback_route=payload.get("fallback_route"), projects_root=projects_root,
                        )
                    self._json({"unit": data["units"][payload["unit_id"]]})
                    return
                self._error(HTTPStatus.NOT_FOUND, "Not found")
            except (ManifestError, OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))

    return Handler


def make_server(slug: str, host: str = "127.0.0.1", port: int = 8765, projects_root: Path | None = None, registry_root: Path | None = None) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), _handler(slug, projects_root, registry_root))


def export_html(slug: str, projects_root: Path | None = None, registry_root: Path | None = None) -> Path:
    directory = project_dir(slug, projects_root)
    target = directory / "exports" / "workbench.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_workbench(build_state(slug, projects_root, registry_root)), encoding="utf-8")
    return target

