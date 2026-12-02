from __future__ import annotations

import ipaddress
import json
import mimetypes
import os
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from ..storage import MANIFEST_LOCK, ManifestError, project_dir, sandbox_path
from ..project_state import bind_actor_audio, list_projects, load_manifest, save_manifest
from ..media import AUDIO_EXTS, IMAGE_EXTS, VIDEO_EXTS, valid_component, visible_output
from ..reference_breakdown import cleanup_breakdown
from ..reference_replica import cleanup_replica_for_source


MAX_UPLOAD_BYTES = 32 * 1024 * 1024


MAX_REF_VIDEO_BYTES = 256 * 1024 * 1024


def extract_filename(query: dict[str, list[str]], headers: Any, default: str) -> str:
    from_query = query.get("filename", [None])[0]
    if from_query:
        return from_query
    raw_header = headers.get("X-Filename")
    if raw_header:
        return unquote(raw_header)
    return default


def resolve_slug(requested: str | None, default_slug: str | None, projects_root: Path | None) -> str | None:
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


def delete_asset(slug: str, relative: str, projects_root: Path | None) -> None:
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


class MediaHandler(BaseHTTPRequestHandler):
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
        slug = resolve_slug(query.get("project", [None])[0], self.server.default_slug, self.server.projects_root)
        if not slug:
            raise ManifestError("请先新建或选择一个剧目")
        directory, extensions, default_name, limit = UPLOAD_TYPES[kind]
        name = extract_filename(query, self.headers, default_name)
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
        root = project_dir(slug, self.server.projects_root)
        with MANIFEST_LOCK:
            manifest = load_manifest(slug, self.server.projects_root)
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
                current = load_manifest(slug, self.server.projects_root)["project"]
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
                        bind_actor_audio(slug, actor_id, relative, self.server.projects_root)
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
        base = project_dir(slug, self.server.projects_root).resolve()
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
