from __future__ import annotations

import graphlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from engine.manifest import init_project, lock_script, sync_units, upsert_entity
from engine.server import make_server


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("demo", "Demo", projects_root=self.projects)
        (self.projects / "demo" / "01_script_pack.md").write_text("# Demo\nScene\n", encoding="utf-8")
        lock_script("demo", self.projects)
        sync_units(
            "demo",
            [
                {"id": "HERO-LOOKDEV", "layer": "hero", "kind": "image", "model": "seedream-5.5", "prompt": "雨夜车厢质感定调"},
                {"id": "S1-END", "layer": "shot", "kind": "image", "act": "01", "shot_id": "S1", "shot_order": 1, "keyframe_slot": "end", "shot_function": "dialogue", "model": "seedream-5.5", "prompt": "尾帧", "est_duration_sec": 2.0},
                {"id": "S1-START", "layer": "shot", "kind": "image", "act": "01", "shot_id": "S1", "shot_order": 1, "keyframe_slot": "start", "shot_function": "dialogue", "model": "seedream-5.5", "prompt": "首帧", "est_duration_sec": 3.0},
                {"id": "S1-MID", "layer": "shot", "kind": "image", "act": "01", "shot_id": "S1", "shot_order": 1, "keyframe_slot": "mid", "shot_function": "dialogue", "model": "seedream-5.5", "prompt": "中帧", "est_duration_sec": 1.0},
                {"id": "S2-START", "layer": "shot", "kind": "image", "act": "01", "shot_id": "S2", "shot_order": 2, "keyframe_slot": "start", "shot_function": "dialogue", "model": "seedream-5.5", "prompt": "对白镜2", "est_duration_sec": 3.0},
                {"id": "S3-START", "layer": "shot", "kind": "image", "act": "01", "shot_id": "S3", "shot_order": 3, "keyframe_slot": "start", "shot_function": "dialogue", "model": "seedream-5.5", "prompt": "对白镜3", "est_duration_sec": 3.0},
            ],
            {"01": ["起势：冷青压暗", "余韵：拉远留白"]},
            self.projects,
        )
        self.server = make_server("demo", port=0, projects_root=self.projects)
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def request(self, path, data=None, headers=None, method=None):
        return self.opener.open(
            urllib.request.Request(self.base + path, data=data, headers=headers or {}, method=method),
            timeout=3,
        )

    def post_json(self, route, **payload):
        with self.request(route, json.dumps(payload).encode(), {"Content-Type": "application/json"}, "POST") as response:
            return json.load(response)

    def test_browser_icon_supports_get_and_head(self):
        with self.request("/favicon.ico") as response:
            self.assertEqual(200, response.status)
            self.assertEqual("image/svg+xml", response.headers.get_content_type())
            icon = response.read()
            self.assertIn(b"<svg", icon)
        with self.request("/favicon.ico", method="HEAD") as response:
            self.assertEqual(str(len(icon)), response.headers["Content-Length"])
            self.assertEqual(b"", response.read())

    def test_gallery_milestones_and_script_body_detection(self):
        def card():
            return json.load(self.request("/api/projects"))["projects"][0]

        self.assertTrue(card()["has_script_body"])
        self.assertFalse(card()["hero_approved"])
        record = self.upload("upload", "hero.png", unit_id="HERO-LOOKDEV")["record"]
        self.post_json("/api/review", project="demo", unit_id="HERO-LOOKDEV", status="approved", version=record["version"])
        self.assertTrue(card()["hero_approved"])
        (self.projects / "demo" / record["file"]).unlink()
        self.assertFalse(card()["hero_approved"])

        init_project("legacy", "旧剧目", projects_root=self.projects)
        legacy_script = self.projects / "legacy" / "01_script_pack.md"
        legacy_script.write_text("# 只有标题\n", encoding="utf-8-sig")
        self.assertFalse(json.load(self.request("/api/state?project=legacy"))["script_pack"]["has_body"])
        with self.assertRaisesRegex(ValueError, "no script content"):
            lock_script("legacy", self.projects)
        legacy_script.write_bytes(b"\xff\x00")
        cards = {p["slug"]: p for p in json.load(self.request("/api/projects"))["projects"]}
        self.assertFalse(cards["legacy"]["has_script_body"])
        self.assertTrue(cards["demo"]["has_script_body"])

    def test_manual_save_to_unknown_project_leaves_no_directory(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post_json("/api/script", project="unused", content="# 草稿")
        self.assertEqual(400, caught.exception.code)
        self.assertFalse((self.projects / "unused").exists())

    def test_saving_manual_script_from_outline_reopens_body(self):
        project = self.post_json("/api/projects", title="手写故事")["slug"]
        self.post_json("/api/script-workshop", project=project, action="set_step", step=2)
        self.post_json("/api/script", project=project, content="# 第 01 幕\n她把信放在窗台上。")
        state = json.load(self.request("/api/state?project=" + project))
        self.assertTrue(state["script_pack"]["has_body"])
        self.assertEqual(3, state["script_workshop"]["step"])

    def test_live_view_exposes_only_existing_reference_frames(self):
        from copy import deepcopy
        from engine.reference_breakdown import save_breakdown
        from engine.reference_replica import create_replica
        from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_JSON

        init_project("cut", "逐镜对照", projects_root=self.projects)
        root = self.projects / "cut"
        source = "reference/原片.mp4"
        (root / source).write_bytes(b"reference")
        frame = "reference/contact/首镜.png"
        (root / frame).parent.mkdir(exist_ok=True)
        (root / frame).write_bytes(b"frame")
        report = deepcopy(SAMPLE_BREAKDOWN_JSON)
        report["shots"][0]["frame_file"] = frame
        report["shots"][1]["frame_file"] = "reference/contact/missing.png"
        save_breakdown("cut", source, report, projects_root=self.projects)
        create_replica("cut", source, projects_root=self.projects)

        state = json.load(self.request("/api/state?project=cut"))
        shots = state["reference_replica"]["shot_map"]
        self.assertEqual(frame, shots[0]["frame_file"])
        self.assertFalse(shots[1]["frame_file"])

    def upload(self, kind, filename, body=b"media", **query):
        params = urllib.parse.urlencode({"project": "demo", "filename": filename, **query})
        with self.request(f"/api/{kind}?{params}", body, method="POST") as response:
            return json.load(response)

    def test_reference_breakdown_read_endpoint_is_local_only_and_deleted_routes_return_404(self):
        q = urllib.parse.urlencode({"project": "demo", "file": "reference/原片.mp4"})
        data = json.load(self.request(f"/api/reference-breakdown?{q}"))
        self.assertEqual("idle", data["status"])
        self.assertIsNone(data["breakdown"])
        self.assertIn("save-breakdown", data["handoff_prompt"])

        for headers in ({"Host": "example.invalid"}, {"Host": "evil.local:8765"}):
            with self.subTest(headers=headers):
                with self.assertRaises(urllib.error.HTTPError) as err:
                    self.request(f"/api/reference-breakdown?{q}", headers=headers)
                self.assertEqual(403, err.exception.code)

        for dead_route in ("/api/export-bundle", "/api/export-html", "/api/rough-cut", "/api/jimeng-status", "/api/reference-analysis"):
            with self.subTest(route=dead_route), self.assertRaises(urllib.error.HTTPError) as err:
                self.request(dead_route)
            self.assertEqual(404, err.exception.code)

    def test_gallery_progress_and_cover_priority(self):
        def card():
            return json.load(self.request("/api/projects"))["projects"][0]

        initial = card()
        self.assertEqual(3, initial["shot_count"])  # S1 has three keyframes.
        self.assertEqual(0, initial["approved_shots"])
        self.assertFalse(initial["phase4_ready"])
        self.assertTrue(initial["updated_at"])
        self.assertIsNone(initial["cover_file"])
        contact = self.projects / "demo" / "reference" / "contact"
        contact.mkdir(exist_ok=True)
        (contact / "contact_sheet_01.jpg").write_bytes(b"contact")
        self.assertEqual("reference/contact/contact_sheet_01.jpg", card()["cover_file"])
        mood = self.upload("upload-moodboard", "look.png")["file"]
        self.assertEqual(mood, card()["cover_file"])
        shot = self.upload("upload", "frame.png", unit_id="S2-START")["record"]["file"]
        self.assertEqual(shot, card()["cover_file"])
        self.post_json("/api/review", unit_id="S2-START", status="approved", version="v1")
        hero = self.upload("upload", "hero.png", unit_id="HERO-LOOKDEV")["record"]["file"]
        self.assertEqual(shot, card()["cover_file"])
        self.post_json("/api/review", unit_id="HERO-LOOKDEV", status="approved", version="v1")
        self.upload("upload", "new.png", unit_id="S3-START")
        self.assertEqual(hero, card()["cover_file"])
        self.assertEqual(1, card()["approved_shots"])
        (self.projects / "demo" / hero).unlink()
        self.assertEqual(shot, card()["cover_file"])

    def test_revision_tracks_catalog_and_production_files(self):
        def rev(query=""):
            return json.load(self.request("/api/revision" + query))["revision"]

        previous = rev("?project=demo")
        self.assertEqual(previous, json.load(self.request("/api/state?project=demo"))["revision"])
        self.assertEqual(rev(), json.load(self.request("/api/projects"))["revision"])
        for rel in ["01_script_pack.md", "reference/ref.mp4", "assets/audio/a.wav", "shots/E01.md", "out/end.mp4"]:
            with self.subTest(file=rel):
                (self.projects / "demo" / rel).write_bytes(b"Agent changed production files")
                current = rev("?project=demo")
                self.assertNotEqual(previous, current)
                self.assertEqual(current, rev("?project=demo"))
                previous = current
        self.post_json("/api/projects", slug="other", title="初版")
        self.assertNotEqual(previous, rev("?project=demo"))
        gallery = rev()
        self.assertEqual("改名之后", self.post_json("/api/projects/rename", project="other", title="改名之后")["project"]["title"])
        self.assertNotEqual(gallery, rev())
        self.assertEqual("other", json.load(self.request("/api/state?project=other"))["manifest"]["project"]["slug"])
        gallery = rev()
        self.assertTrue(self.post_json("/api/projects/delete", project="other")["deleted"])
        self.assertNotEqual(gallery, rev())
        self.assertFalse(json.load(self.request("/api/revision?project=other"))["project_exists"])
        self.assertEqual(["demo"], [p["slug"] for p in json.load(self.request("/api/projects"))["projects"]])
        self.assertFalse((self.projects / "other").exists())

    def test_canvas_layout_roundtrip_and_manifest_isolation(self):
        manifest = self.projects / "demo" / "manifest.json"
        before = manifest.read_bytes()
        layout = {"S1-START": {"x": -24.25, "y": 18}, "@video:out/E01/S01.mp4": {"x": 200, "y": 332}}
        self.assertEqual({}, self.post_json("/api/canvas-layout", project="demo")["canvas_layout"])
        self.assertEqual(layout, self.post_json("/api/canvas-layout", project="demo", layout=layout)["canvas_layout"])
        self.assertEqual(layout, json.loads((manifest.parent / ".canvas_layout.json").read_text(encoding="utf-8")))
        for bad in [{"node": {"x": "12", "y": 0}}, {"node": {"x": 1}}, {"node": {"x": True, "y": 1}}, []]:
            with self.subTest(layout=bad), self.assertRaises(urllib.error.HTTPError):
                self.post_json("/api/canvas-layout", project="demo", layout=bad)
        self.assertEqual(layout, json.load(self.request("/api/state?project=demo"))["canvas_layout"])
        self.assertEqual({}, self.post_json("/api/canvas-layout", project="demo", layout={})["canvas_layout"])
        self.assertEqual(before, manifest.read_bytes())

    def test_media_uploads_cleanup_and_bindings(self):
        upsert_entity("demo", "actors", "lead", {"name": "主角"}, self.projects)
        root = self.projects / "demo"
        original = self.upload("upload-audio", "对白.wav", b"dry-voice", actor_id="lead")["file"]
        extra = self.upload("upload-audio", "对白.wav", b"second-voice")["file"]
        self.assertNotEqual(original, extra)
        self.assertEqual(b"dry-voice", (root / original).read_bytes())
        self.assertEqual(b"second-voice", (root / extra).read_bytes())
        for extension in ("mp3", "m4a", "aac", "flac", "ogg"):
            with self.subTest(extension=extension):
                sound = self.upload("upload-audio", "测试." + extension)["file"]
                self.assertTrue((root / sound).is_file())
        mood = self.upload("upload-moodboard", "定调.webp")["file"]
        reference = self.upload("upload-reference", "ref.mp4")["file"]
        final = self.upload("upload-video", "整片.mp4")["file"]
        clip = self.upload("upload-video", "S01.mp4", group="E01")["file"]
        another = self.upload("upload-video", "S01.mov", group="E01")["file"]
        self.assertNotEqual(Path(clip).stem, Path(another).stem)
        self.assertEqual("out/E01/S01.mp4", clip)
        self.assertEqual("out/整片.mp4", final)
        self.post_json("/api/video-review", project="demo", clip_id="E01/S01", status="revise", note="重新混音")
        state = json.load(self.request("/api/state"))
        self.assertEqual(original, state["manifest"]["entities"]["actors"]["lead"]["voice_profile"]["ref_audio_path"])
        self.assertIn(original, [r["file"] for r in state["audio_assets"]])
        self.assertEqual([mood], [r["file"] for r in state["moodboard"]])
        self.assertEqual(3, state["projects"][0]["video_count"])
        self.assertEqual(1, state["projects"][0]["ref_video_count"])
        for file in (original, mood, reference, clip):
            self.assertTrue(self.post_json("/api/delete-asset", project="demo", file=file)["deleted"])
            self.assertFalse((root / file).exists())
        state = json.load(self.request("/api/state"))
        self.assertFalse(state["manifest"]["entities"]["actors"]["lead"]["voice_profile"]["ref_audio_path"])
        self.assertNotIn("E01/S01", state["manifest"]["video_reviews"])
        self.assertTrue((root / extra).is_file())
        self.assertEqual(2, state["projects"][0]["video_count"])
        self.assertEqual(0, state["projects"][0]["ref_video_count"])

    def test_media_and_project_validation_preserves_existing_files(self):
        root = self.projects / "demo"
        original = (root / "manifest.json").read_bytes()
        for route, params in [
            ("projects/rename", {"project": "demo", "title": "  "}),
            ("projects/delete", {"project": "../demo"}),
            ("canvas-layout", {"project": "../demo", "layout": {}}),
            ("delete-asset", {"project": "demo", "file": "01_script_pack.md"}),
            ("delete-asset", {"project": "demo", "file": "assets/generated/test.png"}),
            ("delete-asset", {"project": "demo", "file": "reference/../manifest.json"}),
            ("delete-asset", {"project": "demo", "file": "assets/audio"}),
        ]:
            with self.subTest(route=route, params=params), self.assertRaises(urllib.error.HTTPError):
                self.post_json("/api/" + route, **params)
        for endpoint, filename, query in [
            ("upload-moodboard", "note.txt", {}),
            ("upload-moodboard", "../frame.png", {}),
            ("upload-audio", "voice.wav", {"actor_id": "unknown"}),
            ("upload-video", "film.mp4", {"group": "../out"}),
        ]:
            with self.subTest(endpoint=endpoint, filename=filename), self.assertRaises(urllib.error.HTTPError):
                self.upload(endpoint, filename, **query)
        with self.assertRaises(urllib.error.HTTPError):
            self.request("/api/upload-video?filename=large.mp4", b"", {"Content-Length": str(256 * 1024**2 + 1)}, "POST")
        self.assertListEqual([], list((root / "out").iterdir()))
        self.assertListEqual([], list((root / "assets/audio").iterdir()))
        self.assertEqual(original, (root / "manifest.json").read_bytes())

    def test_state_upload_chinese_filename_markup_review_lint_and_path_security(self):
        state = json.load(self.request("/api/state"))
        self.assertEqual("demo", state["manifest"]["project"]["slug"])
        # Verify start -> mid -> end slot order (NOT alphabetical end -> mid -> start!).
        s1_slots = [u["keyframe_slot"] for u in state["storyboard"] if u.get("shot_id") == "S1"]
        self.assertEqual(["start", "mid", "end"], s1_slots)
        # Verify 3 consecutive dialogue shots trigger breathing warning.
        self.assertIn("01", state["breathing_warnings"])

        # Upload Chinese filename safely via URL query param.
        cn_name = urllib.parse.quote("即梦_林晚_特写.png")
        upload1 = json.load(self.request(f"/api/upload?unit_id=S1-START&filename={cn_name}", b"image-v1", {}, "POST"))
        self.assertEqual("v1", upload1["record"]["version"])
        self.assertEqual("即梦_林晚_特写.png", upload1["record"]["original_filename"])

        markup = json.load(self.request(f"/api/upload-markup?unit_id=S1-START&filename={urllib.parse.quote('涂鸦定框.png')}", b"markup", {}, "POST"))
        self.assertIn("assets/markups", markup["file"])

        upload2 = json.load(
            self.request(
                f"/api/upload?unit_id=S1-START&filename=shot2.png&parent_version=v1&markup_file={urllib.parse.quote(markup['file'])}",
                b"image-v2",
                {},
                "POST",
            )
        )
        self.assertEqual("v2", upload2["record"]["version"])
        self.assertEqual(markup["file"], upload2["record"]["markup_file"])

        # Pick older version v1 explicitly, then revise with note, then fallback bridge.
        reviewed_v1 = json.load(
            self.request("/api/review", json.dumps({"unit_id": "S1-START", "status": "approved", "version": "v1"}).encode(), {"Content-Type": "application/json"}, "POST")
        )
        self.assertEqual("v1", reviewed_v1["unit"]["approved_version"])

        revised = json.load(
            self.request("/api/review", json.dumps({"unit_id": "S1-START", "status": "revise", "note": "眼神向左微移"}).encode(), {"Content-Type": "application/json"}, "POST")
        )
        self.assertEqual("眼神向左微移", revised["unit"]["review_note"])

        fb = json.load(
            self.request("/api/review", json.dumps({"unit_id": "S1-START", "status": "fallback", "fallback_route": "bridge-to-seedream", "note": "先用GPT定站位再回流"}).encode(), {"Content-Type": "application/json"}, "POST")
        )
        self.assertEqual("bridge-to-seedream", fb["unit"]["fallback_route"])

        # Trigger live lint endpoint in plan mode: strictly memory-read-only, never mutates last_lint or lint_status.
        plan_res = json.load(self.request("/api/lint", json.dumps({"mode": "plan"}).encode(), {"Content-Type": "application/json"}, "POST"))
        self.assertEqual("PASS", plan_res["status"])
        refreshed = json.load(self.request("/api/state"))
        self.assertIsNone(refreshed["manifest"].get("last_lint"))
        self.assertEqual("UNRUN", refreshed["manifest"]["units"]["S1-START"]["lint_status"])

        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/files/%2e%2e/%2e%2e/etc/passwd")
        self.assertEqual(403, caught.exception.code)

    def test_upload_reference_video(self):
        html = self.workbench_sources()
        self.assertIn("refVideoDropzone", html)
        self.assertIn("uploadReferenceVideo", html)

        # Reject non-video extensions.
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/api/upload-reference?filename=bad.txt", b"not-a-video", {}, "POST")
        self.assertEqual(400, caught.exception.code)

        # Upload a reference video (Chinese filename) and verify it appears in state.
        ref_name = urllib.parse.quote("对标_参考片.mp4")
        uploaded = json.load(self.request(f"/api/upload-reference?filename={ref_name}", b"fake-mp4-bytes", {}, "POST"))
        self.assertEqual("reference/对标_参考片.mp4", uploaded["file"])
        self.assertEqual("对标_参考片.mp4", uploaded["name"])
        self.assertTrue((self.projects / "demo" / "reference" / "对标_参考片.mp4").is_file())

        state = json.load(self.request("/api/state"))
        names = [v["name"] for v in state["reference_videos"]]
        self.assertIn("对标_参考片.mp4", names)

    def test_nested_voice_and_real_version_paths_round_trip(self):
        root = self.projects / "demo"
        rel = "assets/audio/lead/take.wav"
        (root / rel).parent.mkdir()
        (root / rel).write_bytes(b"legacy-voice")
        upsert_entity("demo", "actors", "lead", {"name": "主角", "ref_audio_path": rel}, self.projects)
        version = self.upload("upload", "one.png", b"static", unit_id="S1-START")["record"]["file"]
        state = json.load(self.request("/api/state"))
        self.assertIn(rel, [voice["file"] for voice in state["audio_assets"]])
        self.assertIn(version, state["available_version_files"])
        (root / version).unlink()
        self.assertNotIn(version, json.load(self.request("/api/state"))["available_version_files"])

    def test_ui_has_animatic_and_safe_zone(self):
        html = self.workbench_sources()
        for token in (
            "Animatic",
            "safeToggle",
            "dropzone",
            "speedSelect",
            "bridge-to-seedream",
            "copyAgentSummary",
            "moodboardBox",
            "scribbleModal",
            "scribbleCanvas",
            "openScribble",
        ):
            self.assertIn(token, html)


    def workbench_sources(self):
        with self.request("/") as response:
            shell = response.read().decode()
        self.assertIn('<script type="module" src="/static/main.js"></script>', shell)
        self.assertIn('href="/static/styles.css"', shell)
        graph = {}
        sources = [shell]
        pending = ["/static/main.js"]
        while pending:
            url = pending.pop()
            if url in graph:
                continue
            with self.request(url) as response:
                self.assertEqual(200, response.status)
                self.assertEqual("text/javascript; charset=utf-8", response.headers["Content-Type"])
                self.assertEqual("no-store", response.headers["Cache-Control"])
                source = response.read().decode()
            sources.append(source)
            dependencies = re.findall(r"""(?:from\s+|^import\s+)['"](\.[^'"]+)['"]""", source, re.MULTILINE)
            graph[url] = [urllib.parse.urljoin(url, item) for item in dependencies]
            pending.extend(graph[url])
        list(graphlib.TopologicalSorter(graph).static_order())
        web = Path(__file__).resolve().parents[1] / "engine/web"
        self.assertEqual({"/static/" + f.relative_to(web).as_posix() for f in web.rglob("*.js")}, set(graph))
        with self.request("/static/styles.css") as response:
            self.assertEqual("text/css; charset=utf-8", response.headers["Content-Type"])
            sources.append(response.read().decode())
        return "\n".join(sources)

    def test_static_files_and_traversal(self):
        self.workbench_sources()
        for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/index.html",
                     "/static/js/%2e%2e/main.js", "/static/%5c..%5cserver.py"):
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as caught:
                self.request(path)
            self.assertIn(caught.exception.code, (403, 404))

    @unittest.skipUnless(shutil.which("node"), "node is optional")
    def test_rendered_javascript_syntax_is_valid(self):
        web = Path(__file__).resolve().parents[1] / "engine/web"
        scripts = sorted(str(p) for p in web.rglob("*.js"))
        self.assertGreater(len(scripts), 0)
        node_bin = shutil.which("node")
        batch_js = (
            "import vm from 'node:vm'; import fs from 'node:fs';"
            "for (const f of JSON.parse(process.argv[1])) {"
            "  new vm.SourceTextModule(fs.readFileSync(f, 'utf8'), { identifier: f });"
            "}"
        )
        result = subprocess.run(
            [node_bin, "--no-warnings", "--experimental-vm-modules", "--input-type=module", "-e", batch_js, json.dumps(scripts)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0 and "SourceTextModule is not a constructor" in (result.stderr or ""):
            for script in scripts:
                with self.subTest(script=script):
                    fallback = subprocess.run([node_bin, "--check", script], capture_output=True, text=True)
                    self.assertEqual(0, fallback.returncode, fallback.stderr)
        else:
            self.assertEqual(0, result.returncode, result.stderr)

    def test_multi_project_hub_empty_create_switch_and_scoped_files(self):
        empty_projects = Path(self.temp.name) / "empty_projects"
        empty_projects.mkdir()
        hub = make_server(None, port=0, projects_root=empty_projects)
        t = threading.Thread(target=lambda: hub.serve_forever(poll_interval=0.01), daemon=True)
        t.start()
        base = f"http://127.0.0.1:{hub.server_address[1]}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            empty_state = json.load(opener.open(base + "/api/state", timeout=3))
            self.assertTrue(empty_state["empty"])
            self.assertEqual([], empty_state["projects"])

            # Create a project with Chinese title and NO manual slug.
            req = urllib.request.Request(
                base + "/api/projects",
                data=json.dumps({"title": "夜雨出租车", "platform": "douyin-9x16", "image_model": "seedream-5.5"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            created = json.load(opener.open(req, timeout=3))
            slug = created["slug"]
            self.assertTrue(slug.startswith("film_"))
            self.assertEqual("夜雨出租车", created["project"]["title"])

            # Populate moodboard & contact sheets and verify /api/state + /p/<slug>/files/.
            mood_file = empty_projects / slug / "reference" / "moodboard" / "mood01.png"
            mood_file.parent.mkdir(parents=True, exist_ok=True)
            mood_file.write_bytes(b"mood-png")
            contact_file = empty_projects / slug / "reference" / "contact" / "contact_sheet_01.jpg"
            contact_file.parent.mkdir(parents=True, exist_ok=True)
            contact_file.write_bytes(b"sheet-jpg")

            # Query switched state and scoped project file route.
            loaded = json.load(opener.open(f"{base}/api/state?project={urllib.parse.quote(slug)}", timeout=3))
            self.assertFalse(loaded["empty"])
            self.assertEqual("夜雨出租车", loaded["manifest"]["project"]["title"])
            self.assertEqual(["reference/moodboard/mood01.png"], [m["file"] for m in loaded["moodboard"]])
            self.assertEqual(["reference/contact/contact_sheet_01.jpg"], [c["file"] for c in loaded["contact_sheets"]])

            fetched_mood = opener.open(
                f"{base}/p/{urllib.parse.quote(slug)}/files/reference/moodboard/mood01.png", timeout=3
            ).read()
            self.assertEqual(b"mood-png", fetched_mood)
            fetched_sheet = opener.open(
                f"{base}/p/{urllib.parse.quote(slug)}/files/reference/contact/contact_sheet_01.jpg", timeout=3
            ).read()
            self.assertEqual(b"sheet-jpg", fetched_sheet)

            sample_file = empty_projects / slug / "assets" / "generated" / "sample.png"
            sample_file.write_bytes(b"png-data")
            fetched = opener.open(f"{base}/p/{urllib.parse.quote(slug)}/files/assets/generated/sample.png", timeout=3).read()
            self.assertEqual(b"png-data", fetched)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                opener.open(f"{base}/p/{urllib.parse.quote(slug)}/files/%2e%2e/%2e%2e/etc/passwd", timeout=3)
            self.assertEqual(403, caught.exception.code)
        finally:
            hub.shutdown()
            hub.server_close()
            t.join(timeout=2)

    def test_script_edit_lock_video_scan_and_range_streaming(self):
        # Create an unlocked project and test /api/script, /api/lock-script, video scanning, and HTTP Range 206.
        init_project("yuanque_test", "圆缺测试", platform="cinema-16x9", projects_root=self.projects)
        proj = self.projects / "yuanque_test"
        (proj / "reference" / "ref_demo.mp4").write_bytes(b"0123456789abcdef")
        (proj / "out" / "E01").mkdir(parents=True, exist_ok=True)
        (proj / "out" / "old").mkdir(parents=True, exist_ok=True)
        (proj / "out" / "E01.mp4").write_bytes(b"FINAL-VIDEO-BYTES")
        (proj / "out" / "E01" / "S01.mp4").write_bytes(b"CLIP-S01")
        (proj / "out" / "old" / "E01.1.mp4").write_bytes(b"IGNORED-OLD")
        (proj / "out" / "E01.seams.png").write_bytes(b"SEAMS-PNG")

        html = self.workbench_sources()
        for token in (
            "tabScript",
            "nextActionBar",
            "createBlankOutline",
            "lockConfirmDialog",
            "tabVideos",
            "lockProjectScript",
            "renderMarkdown",
            "videosFinalBox",
            "videosToolbar",
            "submitVideoReview",
            "runVideoLint",
            "copyVideoSummary",
            "buildVideoAgentSummary",
        ):
            self.assertIn(token, html)

        # Save script via /api/script and lock via /api/lock-script (Batch 1 G1-07 enforces P0 completeness).
        valid_yuanque_script = (
            "# 《圆缺》\n\n"
            "## 1. 定调\n"
            "- **全片固定风格句**：写实胶片风格。\n"
            "- **纯灰底资产风格句**：纯灰底写实影视定妆质感。\n\n"
            "## 2. 人物与空间\n"
            "| 组 | 内容 |\n|---|---|\n| ACT-01 | 红砖老巷主角 |\n| SPC-01 | 红砖老巷 |\n\n"
            "## 3. 分段拍摄剧本\n"
            "### 第 01 幕：空巷\n"
            "红砖老巷寂静无声。\n"
        )
        saved = json.load(
            self.request(
                "/api/script",
                json.dumps({"project": "yuanque_test", "content": valid_yuanque_script}).encode("utf-8"),
                {"Content-Type": "application/json"},
                "POST",
            )
        )
        self.assertTrue(saved["saved"])
        self.assertTrue(saved["script_pack"]["has_body"])

        locked = json.load(
            self.request(
                "/api/lock-script",
                json.dumps({"project": "yuanque_test"}).encode("utf-8"),
                {"Content-Type": "application/json"},
                "POST",
            )
        )
        self.assertTrue(locked["locked"])
        self.assertTrue(locked["project"]["script_locked"])

        # Sync & approve HERO-LOOKDEV + ACT01-S01-START via unified manifest SSOT, then run /api/lint-video and /api/video-review.
        sync_units(
            "yuanque_test",
            [
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "kind": "image", "model": "seedream-5.5", "prompt": "写实胶片风格。"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "keyframe_slot": "start", "kind": "image", "model": "seedream-5.5", "prompt": "写实胶片风格。空巷静帧。"},
            ],
            projects_root=self.projects,
        )
        self.request("/api/upload?project=yuanque_test&unit_id=HERO-LOOKDEV&filename=hero.png", b"hero-png", {}, "POST")
        self.request("/api/review", json.dumps({"project": "yuanque_test", "unit_id": "HERO-LOOKDEV", "status": "approved", "version": "v1"}).encode("utf-8"), {"Content-Type": "application/json"}, "POST")
        self.request("/api/upload?project=yuanque_test&unit_id=ACT01-S01-START&filename=s01.png", b"s01-png", {}, "POST")
        self.request("/api/review", json.dumps({"project": "yuanque_test", "unit_id": "ACT01-S01-START", "status": "approved", "version": "v1"}).encode("utf-8"), {"Content-Type": "application/json"}, "POST")
        ready_lint = json.load(
            self.request("/api/lint", json.dumps({"project": "yuanque_test", "mode": "ready"}).encode("utf-8"), {"Content-Type": "application/json"}, "POST")
        )
        self.assertEqual("PASS", ready_lint["status"])

        (proj / "shots" / "E01.md").write_text(
            "# 《圆缺测试》E01（Seedance 2.0 Fast VIP）\n\n"
            "| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |\n|---|---|---|---|---|---|---|\n"
            "| S01 | 4s | 空镜 | 固定 | 无人 | 老巷 | 无 |\n\n"
            "<!-- 生成参考\nS01: first-frame=unit:ACT01-S01-START\n-->\n\n"
            "## S01\n\n基础视觉风格：写实胶片风格。\n"
            "分镜1：4秒：固定机位空巷。画面中无人出场，全程静默无任何台词。\n"
            "声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n",
            encoding="utf-8",
        )

        vlint = json.load(
            self.request(
                "/api/lint-video",
                json.dumps({"project": "yuanque_test", "act": "01"}).encode("utf-8"),
                {"Content-Type": "application/json"},
                "POST",
            )
        )
        self.assertEqual("PASS", vlint["status"], vlint)

        # Verify leading/trailing slashes on clip_id do not raise KeyError.
        vrev = json.load(
            self.request(
                "/api/video-review",
                json.dumps({"project": "yuanque_test", "clip_id": "/E01/S01/", "status": "revise", "note": "00:02.1 微调裁切"}).encode("utf-8"),
                {"Content-Type": "application/json"},
                "POST",
            )
        )
        self.assertEqual("revise", vrev["review"]["status"])

        st = json.load(self.request("/api/state?project=yuanque_test"))
        self.assertIn("红砖老巷", st["script_pack"]["content"])
        self.assertTrue(st["phase4_by_act"]["01"]["ready"])
        self.assertEqual(["reference/ref_demo.mp4"], [v["file"] for v in st["reference_videos"]])
        self.assertEqual(["out/E01.mp4"], [v["file"] for v in st["videos"]["finals"]])
        self.assertEqual(["out/E01/S01.mp4"], [v["file"] for v in st["videos"]["clips"]])
        self.assertEqual("assets/generated/ACT01-S01-START_v1.png", st["videos"]["clips"][0]["poster_file"])
        self.assertEqual("revise", st["videos"]["clips"][0]["review"]["status"])
        self.assertEqual("00:02.1 微调裁切", st["videos"]["clips"][0]["review"]["note"])
        self.assertEqual("PASS", st["manifest"]["last_video_lint"]["status"])
        self.assertEqual(["shots/E01.md"], st["video_scripts"])
        self.assertEqual(["out/E01.seams.png"], [q["file"] for q in st["videos"]["qa_sheets"]])

        # Verify HTTP HEAD support and HTTP 206 Partial Content Range streaming.
        head_req = urllib.request.Request(f"{self.base}/p/yuanque_test/files/reference/ref_demo.mp4", method="HEAD")
        with self.opener.open(head_req, timeout=3) as hresp:
            self.assertEqual(200, hresp.status)
            self.assertEqual("bytes", hresp.headers.get("Accept-Ranges"))
            self.assertEqual("16", hresp.headers.get("Content-Length"))
            self.assertEqual(b"", hresp.read())

        req = urllib.request.Request(
            f"{self.base}/p/yuanque_test/files/reference/ref_demo.mp4",
            headers={"Range": "bytes=2-7"},
        )
        with self.opener.open(req, timeout=3) as resp:
            self.assertEqual(206, resp.status)
            self.assertEqual("bytes", resp.headers.get("Accept-Ranges"))
            self.assertEqual("bytes 2-7/16", resp.headers.get("Content-Range"))
            self.assertEqual(b"234567", resp.read())

        # Verify Darkroom UI controls (compare slider, keyboard fast-review, video safe-zone).
        for token in (
            "compareModal",
            "openCompareModal",
            "applyCompareSplit",
            "fastReviewModal",
            "openFastReview",
            "fastReviewAction",
            "video-safe-overlay",
            "toggleSafeZone",
        ):
            self.assertIn(token, html)

    def test_entry_a_v21_darkroom_ui_and_http_workflow(self):
        from copy import deepcopy
        from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_V21_JSON

        html = self.workbench_sources()
        for token in (
            "bd-table-section",
            "bdEvidenceCard",
            "bdFactConfirmForm",
            "confirmBreakdownFactsUi",
            "jumpToShotInBreakdown",
            "bdMdDivergedBanner",
            "replicaLinkageBox",
            "applyReferenceDirection",
            "saveReplicaConfig",
            "updateDecisionField",
            "confirmReplicaBtn",
            "saveReplicaDraftBtn",
            "wsStalenessBanner",
            "wsBlueprintConfirmBar",
            "confirmOutlineUi",
            "confirmOutlineBtn",
            "wsSemanticReviewBox",
            "renderSemanticReviewPanel",
            ".adapt-dir-grid",
            ".ws-bp-gate",
            ".ws-semantic-grid",
        ):
            self.assertIn(token, html)

        created = self.post_json("/api/projects", slug="entry_a_http", title="入口A端到端测试", genre_track="serial_drama")
        self.assertEqual("entry_a_http", created["slug"])
        q_up = urllib.parse.urlencode({"project": "entry_a_http", "filename": "ref_v21.mp4"})
        with self.request(f"/api/upload-reference?{q_up}", b"fake-video-v21", method="POST") as resp:
            uploaded = json.load(resp)
        ref_file = uploaded["file"]

        # 1) Save V2.1 breakdown with missing core evidence -> must degrade honestly.
        bd_missing = deepcopy(SAMPLE_BREAKDOWN_V21_JSON)
        bd_missing["core_diagnosis"]["evidence_coverage"]["audio_listened"] = "no"
        bd_missing["core_diagnosis"]["evidence_coverage"]["missing_affects_core_plot"] = True
        bd_missing["core_diagnosis"]["evidence_coverage"]["unconfirmed_items"] = ["00:18 关键台词待核对"]
        saved_bd = self.post_json("/api/reference-breakdown-save", project="entry_a_http", file=ref_file, breakdown=bd_missing)
        self.assertEqual("needs_evidence", saved_bd["breakdown"]["review_status"])
        self.assertFalse(saved_bd["validation"]["evidence_complete"])

        # 2) Direct Markdown edit triggers divergence warning without mutating JSON.
        md_res = self.post_json(
            "/api/reference-breakdown-save",
            project="entry_a_http",
            file=ref_file,
            markdown="# 手工改写的 Markdown 笔记\n\n仅用于阅读，不反向同步 JSON。\n",
        )
        self.assertTrue(md_res["markdown_diverged"])
        self.assertTrue(md_res["warning"])
        q_bd = urllib.parse.urlencode({"project": "entry_a_http", "file": ref_file})
        read_bd = json.load(self.request(f"/api/reference-breakdown?{q_bd}"))
        self.assertTrue(read_bd["markdown_diverged"])
        self.assertTrue(read_bd["warning"])

        # 3) Explicit creator fact confirmation restores evidence_complete & re-syncs markdown.
        confirmed_bd = self.post_json(
            "/api/reference-breakdown-save",
            project="entry_a_http",
            file=ref_file,
            action="confirm_facts",
            supplement_note="已亲耳核对原片 00:18 关键台词为“先拍你们的吧”。",
            mark_confirmed=True,
        )
        self.assertTrue(confirmed_bd["breakdown"]["core_diagnosis"]["evidence_coverage"]["creator_fact_confirmed"])
        self.assertTrue(confirmed_bd["validation"]["evidence_complete"])
        self.assertFalse(confirmed_bd["markdown_diverged"])

        # 4) Apply direction preserves custom decision unless overwrite_custom=True.
        first_dir_id = confirmed_bd["breakdown"]["adaptation_blueprint"]["directions"][0]["id"]
        first_dec_id = confirmed_bd["breakdown"]["adaptation_blueprint"]["decision_menu"][0]["decision_id"]
        applied = self.post_json(
            "/api/reference-replica",
            project="entry_a_http",
            action="apply_direction",
            reference=ref_file,
            direction_id=first_dir_id,
            decision_selections={
                first_dec_id: {"action": "custom", "selected_option_id": "", "custom_value": "我的原创自定义设定", "note": ""}
            },
            overwrite_custom=False,
        )
        self.assertIn(first_dec_id, applied["preserved_custom_ids"])
        self.assertEqual("我的原创自定义设定", applied["decision_selections"][first_dec_id]["custom_value"])

        # 5) Save config (unconfirmed) then explicitly confirm -> routes to Step 2 blueprint.
        cfg_saved = self.post_json(
            "/api/reference-replica",
            project="entry_a_http",
            action="save_config",
            reference=ref_file,
            profile="reskin",
            selected_direction_id=first_dir_id,
            decision_selections=applied["decision_selections"],
            note="保留克制离席节奏，全员换职场夜班设定",
        )
        self.assertEqual("configured", cfg_saved["status"])
        self.assertFalse(cfg_saved["replica"]["creator_confirmed"])

        cfg_confirmed = self.post_json(
            "/api/reference-replica",
            project="entry_a_http",
            action="confirm",
            reference=ref_file,
            profile="reskin",
            selected_direction_id=first_dir_id,
            decision_selections=applied["decision_selections"],
            note="保留克制离席节奏，全员换职场夜班设定",
        )
        self.assertEqual("confirmed", cfg_confirmed["status"])
        self.assertEqual(2, cfg_confirmed["next_step"])
        self.assertTrue(cfg_confirmed["replica"]["is_confirmed_current"])

        # 6) Step 3 bypass before blueprint confirmation is blocked (HTTP 400).
        with self.assertRaises(urllib.error.HTTPError) as blocked_step3:
            self.post_json("/api/script-workshop", project="entry_a_http", action="set_step", step=3)
        self.assertEqual(400, blocked_step3.exception.code)

        # 7) Save & explicitly confirm Step 2 outline, then move to Step 3 and persist semantic review.
        self.post_json(
            "/api/script-workshop",
            project="entry_a_http",
            action="save_outline",
            outline={
                "logline": "夜班值守老工程师三次被挤出庆功合影，第四次独自关灯离开。",
                "fixed_style_sentence": "写实都市冷青暗部配暖白台灯电影感。",
                "asset_style_sentence": "纯灰底写实影视定妆质感。",
                "actors": [{"id": "ACT-01", "name": "周工", "baseline_look": "深蓝工装", "voice_anchor": "低沉平稳"}],
                "spaces": [{"id": "SPC-01", "name": "夜班机房", "topology_and_lights": "长桌与机柜冷光"}],
                "props": [{"id": "PRP-01", "name": "旧工牌", "s0": "挂在胸前", "s1": "反扣在控制台"}],
                "acts": [{"act_id": "01", "title": "第 01 幕", "hook_3s": "相机倒计时嘀声", "ending": "空工位微光", "beats": [{"beat_id": "B01", "phase": "起势", "summary": "庆功合影被挤出画框"}]}],
            },
        )
        confirmed_ws = self.post_json("/api/script-workshop", project="entry_a_http", action="confirm_outline")
        self.assertTrue(confirmed_ws["outline_confirmation"]["is_current"])
        step3_ws = self.post_json("/api/script-workshop", project="entry_a_http", action="set_step", step=3)
        self.assertEqual(3, step3_ws["step"])

        valid_script = (
            "# 《夜班合影》\n\n"
            "## 1. 定调卡\n"
            "- **全片固定风格句：** 写实都市冷青暗部配暖白台灯电影感。\n"
            "- **纯灰底资产风格句：** 纯灰底写实影视定妆质感。\n\n"
            "## 2. 人物、空间与道具\n"
            "| 编号 | 名称 | 说明 |\n|---|---|---|\n"
            "| ACT-01 | 周工 | 深蓝工装，低沉平稳声线 |\n"
            "| SPC-01 | 夜班机房 | 独立单空间，冷青机柜与暖白台灯 |\n"
            "| PRP-01 | 旧工牌 | S0 挂胸前，S1 反扣控制台 |\n\n"
            "## 3. 分段拍摄剧本\n"
            "### 第 01 幕：空位\n"
            "黄金 3 秒钩子：倒计时嘀声响起，周工端着热茶被推到画面边缘。\n\n"
            "## 4. 参考视频改编对照与确认记录\n"
            f"已落实改编项 {first_dec_id}，保留期待落空节奏并彻底原创职场夜班设定。\n"
        )
        self.post_json("/api/script", project="entry_a_http", content=valid_script)
        reviewed_ws = self.post_json(
            "/api/script-workshop",
            project="entry_a_http",
            action="save_semantic_review",
            review={
                "overall_verdict": "pass",
                "summary": "原创职场母题成立，情感弧光与道具回收自洽。",
                "dimensions": [
                    {"id": "story_completeness", "verdict": "pass", "analysis": "起承转合清晰，旧工牌回收自然。", "evidence_refs": ["第 01 幕", "PRP-01"]},
                ],
            },
        )
        self.assertEqual("pass", reviewed_ws["semantic_review"]["overall_verdict"])

        # 8) Upstream breakdown edit marks downstream staleness without overwriting saved script.
        bd_updated = deepcopy(confirmed_bd["breakdown"])
        bd_updated["core_diagnosis"]["one_liner"] = "更新后的原片一句话片核用于触发下游过期提醒。"
        self.post_json("/api/reference-breakdown-save", project="entry_a_http", file=ref_file, breakdown=bd_updated)
        st = json.load(self.request("/api/state?project=entry_a_http"))
        self.assertTrue(st["script_workshop"]["staleness"]["has_stale"])
        self.assertIn("《夜班合影》", st["script_pack"]["content"])


if __name__ == "__main__":
    unittest.main()
