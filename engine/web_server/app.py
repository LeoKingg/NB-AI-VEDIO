from __future__ import annotations

import os
import socket
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote
from ..storage import ManifestError, sandbox_path
from ..ui_template import WEB_ROOT
from .routes import WorkbenchHandler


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


class DarkroomHandler(WorkbenchHandler):
    def serve_static(self, request_path, head_only):
        relative = unquote(request_path.removeprefix("/static/"))
        mime = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
        try:
            path = sandbox_path(WEB_ROOT, relative)
            if path.suffix not in mime or not path.is_file():
                self._error(HTTPStatus.NOT_FOUND, "Not found", head_only=head_only)
                return
            body = path.read_bytes()
        except (ManifestError, OSError, ValueError):
            self._error(HTTPStatus.FORBIDDEN, "Invalid static path", head_only=head_only)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime[path.suffix])
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head_only:
            self.wfile.write(body)


def make_server(
    slug: str | None = None,
    host: str = "127.0.0.1",
    port: int = 8765,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
    auto_port: bool = False,
) -> ThreadingHTTPServer:
    chosen_port = find_available_port(host, port) if auto_port else port
    server = ThreadingHTTPServer((host, chosen_port), DarkroomHandler)
    server.default_slug = slug
    server.projects_root = projects_root
    server.registry_root = registry_root
    return server
