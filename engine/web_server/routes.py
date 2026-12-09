from __future__ import annotations

import json
from http import HTTPStatus
from urllib.parse import parse_qs, unquote, urlparse
from ..ingest import attach_markup_bytes, ingest_bytes
from ..storage import (
    MANIFEST_LOCK,
    ManifestError,
    atomic_write_json,
    project_dir,
    sandbox_path,
)
from ..project_state import (
    delete_project,
    generate_project_slug,
    init_project,
    load_manifest,
    phase4_by_act,
    phase4_status,
    rename_project,
    set_review,
    batch_approve_green_shots,
    batch_approve_green_video_clips,
    manage_unit_markup,
    set_unit_qa_tags,
    set_video_review,
)
from ..media import project_inventory
from ..reference_breakdown import (
    MARKDOWN_EDIT_WARNING,
    build_agent_breakdown_handoff,
    confirm_breakdown_facts,
    is_markdown_diverged,
    load_breakdown,
    load_evidence,
    save_breakdown,
    save_breakdown_markdown,
)
from ..post_assembly import assemble_episode
from ..reference_replica import get_replica, replica_action
from ..services import (
    lock_project_script,
    run_and_persist_lint,
    run_and_persist_video_lint,
    save_manual_script,
)
from ..script_workshop import get_workshop, workshop_action
from ..treatments import request_treatment_rematch, select_treatment
from ..ui_template import render_workbench
from .media_ops import (
    MediaHandler,
    UPLOAD_TYPES,
    delete_asset,
    extract_filename,
    resolve_slug,
)
from .state_builder import (
    build_empty_state,
    build_state,
    canvas_layout,
    catalog_meta,
    fingerprint,
    collect_inventories,
    read_canvas_layout,
    read_script_pack,
    scan_output_videos,
    scan_video_scripts,
)


class WorkbenchHandler(MediaHandler):
    def _require_local_json(self):
        if not self._local_cli_access() or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self._error(HTTPStatus.FORBIDDEN, "请从本机暗房提交修改")
            return False
        if self.headers.get_content_type() != "application/json":
            self._error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "请求格式无效")
            return False
        return True

    def _project_slug(self, payload, query):
        slug = resolve_slug(payload.get("project") or query.get("project", [None])[0],
                             self.server.default_slug, self.server.projects_root)
        if not slug:
            raise ManifestError("请先新建或选择一个剧目")
        return slug

    def get_script_workshop(self, parsed, query, head_only):
        slug = query.get("project", [""])[0]
        self._json(get_workshop(slug, self.server.projects_root), head_only=head_only)

    def get_reference_replica(self, parsed, query, head_only):
        slug = query.get("project", [""])[0]
        self._json(get_replica(slug, self.server.projects_root) or {"enabled": False}, head_only=head_only)

    def get_reference_breakdown(self, parsed, query, head_only):
        slug = query.get("project", [""])[0]
        ref_file = query.get("file", [""])[0]
        root = project_dir(slug, self.server.projects_root)
        manifest = load_manifest(slug, self.server.projects_root)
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

    def get_shell(self, parsed, query, head_only):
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

    def get_projects(self, parsed, query, head_only):
        with MANIFEST_LOCK:
            catalog = catalog_meta(self.server.projects_root, self.server.registry_root)
        active = query.get("project", [None])[0] or self.server.default_slug
        if not active and catalog["projects"]:
            active = catalog["projects"][0]["slug"]
        self._json({**catalog, "active_slug": active}, head_only=head_only)

    def get_revision(self, parsed, query, head_only):
        try:
            slug = query.get("project", [None])[0]
            with MANIFEST_LOCK:
                exists = (sandbox_path(project_dir(slug, self.server.projects_root), "manifest.json").is_file()
                          if slug else None)
                result = {"revision": fingerprint(collect_inventories(slug, self.server.projects_root), slug), "project_exists": exists}
            self._json(result, head_only=head_only)
        except (ValueError, OSError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc), head_only=head_only)

    def get_state(self, parsed, query, head_only):
        try:
            target_slug = resolve_slug(query.get("project", [None])[0], self.server.default_slug, self.server.projects_root)
            if not target_slug:
                self._json(build_empty_state(self.server.projects_root, self.server.registry_root), head_only=head_only)
                return
            self._json(build_state(target_slug, self.server.projects_root, self.server.registry_root), head_only=head_only)
        except (ValueError, OSError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc), head_only=head_only)

    def get_project_file(self, parsed, query, head_only):
        rest = parsed.path[len("/p/"):]
        if "/files/" in rest:
            raw_slug, raw_rel = rest.split("/files/", 1)
            try:
                self._serve_project_file(unquote(raw_slug), unquote(raw_rel), head_only=head_only)
            except ManifestError as exc:
                self._error(HTTPStatus.FORBIDDEN, str(exc), head_only=head_only)
            return
        else:
            self._error(HTTPStatus.NOT_FOUND, "Not found", head_only=head_only)

    def get_active_file(self, parsed, query, head_only):
        target_slug = resolve_slug(query.get("project", [None])[0], self.server.default_slug, self.server.projects_root)
        if not target_slug:
            self._error(HTTPStatus.NOT_FOUND, "No active project", head_only=head_only)
            return
        relative = unquote(parsed.path[len("/files/"):])
        try:
            self._serve_project_file(target_slug, relative, head_only=head_only)
        except ManifestError as exc:
            self._error(HTTPStatus.FORBIDDEN, str(exc), head_only=head_only)

    def post_reference_breakdown_save(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=512 * 1024))
        if not isinstance(payload, dict) or not isinstance(payload.get("project"), str) or not isinstance(payload.get("file"), str):
            raise ManifestError("保存拉片请求无效")
        if payload.get("action") == "confirm_facts":
            result = confirm_breakdown_facts(payload["project"], payload["file"], str(payload.get("supplement_note") or ""), projects_root=self.server.projects_root, resolve_plot_conflict=bool(payload.get("resolve_plot_conflict", False)), mark_confirmed=bool(payload.get("mark_confirmed", True)))
        elif isinstance(payload.get("breakdown"), dict):
            result = save_breakdown(
                payload["project"],
                payload["file"],
                payload["breakdown"],
                projects_root=self.server.projects_root,
                review_status=payload.get("review_status") if isinstance(payload.get("review_status"), str) else None,
            )
        elif isinstance(payload.get("markdown"), str):
            result = save_breakdown_markdown(
                payload["project"],
                payload["file"],
                payload["markdown"],
                projects_root=self.server.projects_root,
            )
        else:
            raise ManifestError("请提供结构化拉片数据或 Markdown 正文")
        self._json(result)

    def post_script_workshop(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=512 * 1024))
        result = workshop_action(payload, self.server.projects_root)
        self._json(result)

    def post_reference_replica(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=128 * 1024))
        result = replica_action(payload, self.server.projects_root, self.server.registry_root)
        self._json(result)

    def post_projects(self, parsed, query):
        payload = json.loads(self._body().decode("utf-8"))
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ManifestError("请填写短片片名")
        platform = str(payload.get("platform") or "douyin-9x16")
        raw_img_model = payload.get("image_model")
        image_model = str(raw_img_model).strip() if raw_img_model else None
        budget_track = str(payload.get("budget_track") or "free_preview")
        genre_track = str(payload.get("genre_track") or "boutique_short")
        style_mode = str(payload.get("style_mode") or "realistic")
        inherit_from = str(payload.get("inherit_from") or "").strip() or None
        with MANIFEST_LOCK:
            slug = str(payload.get("slug") or "").strip() or generate_project_slug(title, self.server.projects_root)
            data = init_project(
                slug,
                title,
                platform=platform,
                image_model=image_model,
                projects_root=self.server.projects_root,
                registry_root=self.server.registry_root,
                budget_track=budget_track,
                genre_track=genre_track,
                style_mode=style_mode,
                inherit_from=inherit_from,
            )
        self._json({"slug": slug, "project": data["project"]}, HTTPStatus.CREATED)

    def _project_request(self, query, *, use_default=False):
        payload = json.loads(self._body().decode("utf-8"))
        if not isinstance(payload, dict):
            raise ManifestError("请求内容无效")
        slug = payload.get("project") or payload.get("slug") or query.get("project", [None])[0]
        if not slug and use_default:
            slug = self.server.default_slug
        if not slug:
            raise ManifestError("请选择要操作的剧目")
        return slug, payload

    def post_projects_rename(self, parsed, query):
        slug, payload = self._project_request(query)
        data = rename_project(slug, payload.get("title"), self.server.projects_root)
        self._json({"slug": slug, "project": data["project"]})

    def post_projects_delete(self, parsed, query):
        slug, _ = self._project_request(query)
        delete_project(slug, self.server.projects_root)
        self._json({"deleted": True, "slug": slug})

    def post_delete_asset(self, parsed, query):
        slug, payload = self._project_request(query, use_default=True)
        relative = payload.get("file")
        delete_asset(slug, relative, self.server.projects_root)
        self._json({"deleted": True, "file": relative})

    def post_canvas_layout(self, parsed, query):
        slug, payload = self._project_request(query, use_default=True)
        with MANIFEST_LOCK:
            load_manifest(slug, self.server.projects_root)
            root = project_dir(slug, self.server.projects_root)
            if "layout" in payload:
                layout = canvas_layout(payload["layout"])
                atomic_write_json(sandbox_path(root, ".canvas_layout.json"), layout)
            else:
                layout = read_canvas_layout(root)
        self._json({"canvas_layout": layout})

    def post_upload_media_kind(self, parsed, query):
        self._upload_media(parsed.path.removeprefix("/api/"), query)

    def post_script(self, parsed, query):
        payload = json.loads(self._body().decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        content = str(payload.get("content") or "")
        with MANIFEST_LOCK:
            save_manual_script(target_slug, content, self.server.projects_root)
            info = read_script_pack(project_dir(target_slug, self.server.projects_root))
        self._json({"saved": True, "script_pack": info})

    def post_lock_script(self, parsed, query):
        raw = self._body(allow_empty=True)
        payload = json.loads(raw.decode("utf-8")) if raw else {}
        target_slug = self._project_slug(payload, query)
        data = lock_project_script(target_slug, self.server.projects_root)
        self._json(
            {
                "locked": True,
                "locked_at": data["project"].get("script_locked_at"),
                "project": data["project"],
            }
        )

    def post_upload(self, parsed, query):
        target_slug = resolve_slug(query.get("project", [None])[0], self.server.default_slug, self.server.projects_root)
        if not target_slug:
            raise ManifestError("请先新建或选择一个剧目")
        unit_id = query.get("unit_id", [""])[0]
        filename = extract_filename(query, self.headers, "upload.png")
        body = self._body()
        result = ingest_bytes(
            target_slug,
            unit_id,
            body,
            filename,
            parent_version=query.get("parent_version", [None])[0],
            model=query.get("model", [None])[0],
            markup_file=query.get("markup_file", [None])[0],
            projects_root=self.server.projects_root,
        )
        self._json(result, HTTPStatus.CREATED if not result.get("duplicate") else HTTPStatus.OK)

    def post_upload_markup(self, parsed, query):
        target_slug = resolve_slug(query.get("project", [None])[0], self.server.default_slug, self.server.projects_root)
        if not target_slug:
            raise ManifestError("请先新建或选择一个剧目")
        unit_id = query.get("unit_id", [""])[0]
        filename = extract_filename(query, self.headers, "markup.png")
        body = self._body()
        relative = attach_markup_bytes(target_slug, unit_id, body, filename, self.server.projects_root)
        self._json({"file": relative}, HTTPStatus.CREATED)

    def post_review(self, parsed, query):
        content = self._body()
        payload = json.loads(content.decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        unit_id = str(payload.get("unit_id", ""))
        with MANIFEST_LOCK:
            data = set_review(target_slug, unit_id, str(payload.get("status", "")),
                              version=payload.get("version"), note=str(payload.get("note", "")),
                              fallback_route=payload.get("fallback_route"), projects_root=self.server.projects_root)
        root_dir = project_dir(target_slug, self.server.projects_root)
        ready, blockers = phase4_status(data, project_root=root_dir)
        self._json(
            {
                "unit": data["units"][unit_id],
                "phase4_ready": ready,
                "phase4_blockers": blockers,
                "phase4_by_act": phase4_by_act(data, project_root=root_dir),
            }
        )

    def post_video_review(self, parsed, query):
        content = self._body()
        payload = json.loads(content.decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        clip_id = str(payload.get("clip_id", "")).strip().strip("/")
        with MANIFEST_LOCK:
            version = payload.get("media_version")
            if version is not None:
                root = project_dir(target_slug, self.server.projects_root)
                videos = scan_output_videos(root, project_inventory(root))
                if not any(c["clip_id"] == clip_id and c["media_version"] == version
                           for c in videos["clips"] + videos["finals"]):
                    self._json({"changed": True, "message": "视频已有更新，请重新播放后确认。"})
                    return
            raw_ts = payload.get("trim_start")
            raw_te = payload.get("trim_end")
            trim_start = float(raw_ts) if raw_ts not in (None, "") else None
            trim_end = float(raw_te) if raw_te not in (None, "") else None
            data = set_video_review(
                target_slug,
                clip_id,
                str(payload.get("status", "")),
                note=str(payload.get("note", "")),
                projects_root=self.server.projects_root,
                media_version=version,
                trim_start=trim_start,
                trim_end=trim_end,
            )
        self._json({"review": data["video_reviews"][clip_id], "video_reviews": data["video_reviews"]})

    def post_lint(self, parsed, query):
        raw = self._body(allow_empty=True)
        payload = json.loads(raw.decode("utf-8")) if raw else {}
        target_slug = self._project_slug(payload, query)
        mode = str(payload.get("mode") or "ready")
        light = bool(payload.get("light", False))
        act = str(payload.get("act") or "").strip() or None
        unit_id = str(payload.get("unit_id") or "").strip() or None
        result = run_and_persist_lint(
            target_slug,
            mode=mode,
            unit_id=unit_id,
            light=light,
            act=act,
            projects_root=self.server.projects_root,
            registry_root=self.server.registry_root,
        )
        self._json(result)

    def post_qa_tags(self, parsed, query):
        raw = self._body()
        payload = json.loads(raw.decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        unit_id = str(payload.get("unit_id") or "").strip()
        version = str(payload.get("version") or "").strip()
        tags = payload.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        verdict = str(payload.get("verdict") or "pass").strip()
        note = str(payload.get("note") or "")
        rec = set_unit_qa_tags(
            target_slug,
            unit_id,
            version,
            tags,
            note=note,
            verdict=verdict,
            projects_root=self.server.projects_root,
        )
        self._json({"status": "updated", "unit_id": unit_id, "record": rec})

    def post_lint_video(self, parsed, query):
        raw = self._body(allow_empty=True)
        payload = json.loads(raw.decode("utf-8")) if raw else {}
        target_slug = self._project_slug(payload, query)
        root = project_dir(target_slug, self.server.projects_root).resolve()
        req_file = str(payload.get("file") or "").strip()
        if req_file:
            target_file = (root / req_file).resolve()
            if target_file != root and root not in target_file.parents:
                raise ManifestError("Video script path escapes project sandbox")
        else:
            scripts = scan_video_scripts(root)
            if not scripts:
                raise ManifestError("本项目尚未生成 shots/*.md 视频分镜提示词文件")
            target_file = (root / scripts[0]).resolve()
        model_id = str(payload.get("model") or "").strip() or None
        act_id = str(payload.get("act") or "").strip() or None
        result = run_and_persist_video_lint(target_slug, target_file, model_id=model_id, act=act_id,
                                            projects_root=self.server.projects_root, registry_root=self.server.registry_root)
        self._json(result)

    def post_treatments_select(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=64 * 1024).decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        selected_id = str(payload.get("selected_id") or "")
        mix_note = str(payload.get("mix_note") or "")
        res = select_treatment(target_slug, selected_id, mix_note=mix_note, projects_root=self.server.projects_root)
        self._json(res)


    def post_unit_markup(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=32 * 1024).decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        unit_id = str(payload.get("unit_id") or "").strip()
        rel_path = str(payload.get("file") or "").strip()
        action = str(payload.get("action") or "toggle").strip()
        res = manage_unit_markup(target_slug, unit_id, rel_path, action=action, projects_root=self.server.projects_root)
        self._json(res)

    def post_review_batch_approve(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=32 * 1024).decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        act = str(payload.get("act") or "").strip() or None
        res = batch_approve_green_shots(target_slug, act=act, projects_root=self.server.projects_root)
        self._json(res)

    def post_video_review_batch_approve(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=32 * 1024).decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        act = str(payload.get("act") or "").strip() or None
        root = project_dir(target_slug, self.server.projects_root)
        with MANIFEST_LOCK:
            manifest = load_manifest(target_slug, self.server.projects_root)
            videos = scan_output_videos(root, project_inventory(root), manifest.get("video_reviews"), manifest=manifest)
        res = batch_approve_green_video_clips(target_slug, videos.get("clips") or [], act=act, projects_root=self.server.projects_root)
        self._json(res)

    def post_treatments_rematch(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=64 * 1024).decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        mix_note = str(payload.get("mix_note") or "")
        base_id = str(payload.get("base_id") or "").strip() or None
        res = request_treatment_rematch(target_slug, mix_note, base_id=base_id, projects_root=self.server.projects_root)
        self._json(res)

    def post_post_assemble(self, parsed, query):
        if not self._require_local_json():
            return
        payload = json.loads(self._body(max_bytes=64 * 1024).decode("utf-8"))
        target_slug = self._project_slug(payload, query)
        act = str(payload.get("act") or "01")
        bgm_path = str(payload.get("bgm_path") or "").strip() or None
        ending_card = str(payload.get("ending_card") or "")
        ending_subtext = str(payload.get("ending_subtext") or "")
        burn_subtitles = bool(payload.get("burn_subtitles", False))
        export_jy = bool(payload.get("export_jianying", True))
        draft_name = str(payload.get("draft_name") or "").strip() or None
        allow_overwrite_draft = bool(payload.get("allow_overwrite_draft", False))
        allow_draft_preview = bool(payload.get("allow_draft_preview", False))
        res = assemble_episode(
            target_slug,
            act=act,
            bgm_path=bgm_path,
            ending_card=ending_card,
            ending_subtext=ending_subtext,
            burn_subtitles=burn_subtitles,
            export_jianying=export_jy,
            draft_name=draft_name,
            allow_overwrite_draft=allow_overwrite_draft,
            allow_draft_preview=allow_draft_preview,
            projects_root=self.server.projects_root,
        )
        self._json(res)


    def _handle_read(self, head_only=False):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/static/"):
            self.serve_static(parsed.path, head_only)
            return
        route = GET_ROUTES.get(parsed.path)
        if parsed.path.startswith("/p/"):
            route = WorkbenchHandler.get_project_file
        elif parsed.path.startswith("/files/"):
            route = WorkbenchHandler.get_active_file
        if not route:
            self._error(HTTPStatus.NOT_FOUND, "Not found", head_only=head_only)
            return
        if parsed.path in LOCAL_READ_ROUTES and not self._local_cli_access():
            self._error(HTTPStatus.FORBIDDEN, "请在本机暗房查看制作数据", head_only=head_only)
            return
        try:
            route(self, parsed, parse_qs(parsed.query), head_only)
        except (ValueError, OSError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc), head_only=head_only)

    def do_GET(self):
        self._handle_read()

    def do_HEAD(self):
        self._handle_read(head_only=True)

    def do_POST(self):
        parsed = urlparse(self.path)
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            self._error(HTTPStatus.FORBIDDEN, "请从本机暗房页面提交修改")
            return
        route = POST_ROUTES.get(parsed.path)
        if not route:
            self._error(HTTPStatus.NOT_FOUND, "Not found")
            return
        try:
            route(self, parsed, parse_qs(parsed.query))
        except (ManifestError, ValueError, OSError, UnicodeDecodeError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))


LOCAL_READ_ROUTES = {"/api/script-workshop", "/api/reference-replica", "/api/reference-breakdown"}

GET_ROUTES = {
    "/api/script-workshop": WorkbenchHandler.get_script_workshop,
    "/api/reference-replica": WorkbenchHandler.get_reference_replica,
    "/api/reference-breakdown": WorkbenchHandler.get_reference_breakdown,
    "/": WorkbenchHandler.get_shell,
    "/favicon.ico": WorkbenchHandler.get_shell,
    "/api/projects": WorkbenchHandler.get_projects,
    "/api/revision": WorkbenchHandler.get_revision,
    "/api/state": WorkbenchHandler.get_state,
}


POST_ROUTES = {
    "/api/reference-breakdown-save": WorkbenchHandler.post_reference_breakdown_save,
    "/api/script-workshop": WorkbenchHandler.post_script_workshop,
    "/api/reference-replica": WorkbenchHandler.post_reference_replica,
    "/api/projects": WorkbenchHandler.post_projects,
    "/api/projects/rename": WorkbenchHandler.post_projects_rename,
    "/api/projects/delete": WorkbenchHandler.post_projects_delete,
    "/api/delete-asset": WorkbenchHandler.post_delete_asset,
    "/api/canvas-layout": WorkbenchHandler.post_canvas_layout,
    "/api/script": WorkbenchHandler.post_script,
    "/api/lock-script": WorkbenchHandler.post_lock_script,
    "/api/upload": WorkbenchHandler.post_upload,
    "/api/upload-markup": WorkbenchHandler.post_upload_markup,
    "/api/review": WorkbenchHandler.post_review,
    "/api/qa-tags": WorkbenchHandler.post_qa_tags,
    "/api/video-review": WorkbenchHandler.post_video_review,
    "/api/lint": WorkbenchHandler.post_lint,
    "/api/lint-video": WorkbenchHandler.post_lint_video,
    "/api/treatments/select": WorkbenchHandler.post_treatments_select,
    "/api/treatments/rematch": WorkbenchHandler.post_treatments_rematch,
    "/api/unit-markup": WorkbenchHandler.post_unit_markup,
    "/api/review/batch-approve": WorkbenchHandler.post_review_batch_approve,
    "/api/video-review/batch-approve": WorkbenchHandler.post_video_review_batch_approve,
    "/api/post/assemble": WorkbenchHandler.post_post_assemble,
    **{"/api/" + kind: WorkbenchHandler.post_upload_media_kind for kind in UPLOAD_TYPES},
}
