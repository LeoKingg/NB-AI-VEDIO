from __future__ import annotations

import json
import mimetypes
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
    load_manifest,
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
        sanitized[model_id] = {
            k: v for k, v in card.items() if k not in {"_path", "guide"}
        }
    return sanitized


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
        return {
            "manifest": manifest,
            "platform": platforms.get(manifest["project"].get("platform")),
            "models": _public_models(registry_root),
            "phase4_ready": ready,
            "phase4_blockers": blockers,
            "storyboard": storyboard,
            "breathing_warnings": _compute_breathing_warnings(storyboard),
        }


def _extract_filename(query: dict[str, list[str]], headers: Any, default: str) -> str:
    from_query = query.get("filename", [None])[0]
    if from_query:
        return unquote(from_query)
    raw_header = headers.get("X-Filename")
    if raw_header:
        return unquote(raw_header)
    return default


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
                try:
                    self._json(build_state(slug, projects_root, registry_root))
                except ManifestError as exc:
                    self._error(HTTPStatus.BAD_REQUEST, str(exc))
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
                    filename = _extract_filename(query, self.headers, "upload.png")
                    body = self._body()
                    result = ingest_bytes(
                        slug,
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
                    unit_id = query.get("unit_id", [""])[0]
                    filename = _extract_filename(query, self.headers, "markup.png")
                    body = self._body()
                    relative = attach_markup_bytes(slug, unit_id, body, filename, projects_root)
                    self._json({"file": relative}, HTTPStatus.CREATED)
                    return
                if parsed.path == "/api/review":
                    content = self._body()
                    payload = json.loads(content.decode("utf-8"))
                    unit_id = str(payload.get("unit_id", ""))
                    data = set_review(
                        slug,
                        unit_id,
                        str(payload.get("status", "")),
                        version=payload.get("version"),
                        note=str(payload.get("note", "")),
                        fallback_route=payload.get("fallback_route"),
                        projects_root=projects_root,
                    )
                    ready, blockers = phase4_status(data, project_root=project_dir(slug, projects_root))
                    self._json({"unit": data["units"][unit_id], "phase4_ready": ready, "phase4_blockers": blockers})
                    return
                if parsed.path == "/api/lint":
                    raw = self._body(allow_empty=True)
                    payload = json.loads(raw.decode("utf-8")) if raw else {}
                    mode = str(payload.get("mode") or "ready")
                    with MANIFEST_LOCK:
                        data = load_manifest(slug, projects_root)
                        findings = lint_manifest(
                            data,
                            registry_root=registry_root,
                            project_root=project_dir(slug, projects_root),
                            mode=mode,
                        )
                        result = lint_summary(findings)
                        p0_by_unit = {f.unit_id for f in findings if f.level == "P0" and f.unit_id}
                        for uid, unit in data.get("units", {}).items():
                            unit["lint_status"] = "FAIL" if uid in p0_by_unit else "PASS"
                        data["last_lint"] = {"mode": mode, **result}
                        save_manifest(slug, data, projects_root)
                    self._json(result)
                    return
                self._error(HTTPStatus.NOT_FOUND, "Not found")
            except (ManifestError, ValueError, OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))

    return Handler


def make_server(
    slug: str,
    host: str = "127.0.0.1",
    port: int = 8765,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), _handler(slug, projects_root, registry_root))


def export_html(slug: str, projects_root: Path | None = None, registry_root: Path | None = None) -> Path:
    directory = project_dir(slug, projects_root)
    target = directory / "exports" / "workbench.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_workbench(build_state(slug, projects_root, registry_root)), encoding="utf-8")
    return target
