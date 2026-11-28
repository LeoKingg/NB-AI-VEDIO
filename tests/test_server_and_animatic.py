from __future__ import annotations

import io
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
import zipfile
from pathlib import Path

from engine.manifest import init_project, lock_script, sync_units, upsert_entity
from engine.server import export_artifact, export_bundle, export_html, make_server
from engine.ui_template import render_workbench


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
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def request(self, path, data=None, headers=None, method=None):
        return urllib.request.urlopen(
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

    def test_local_capabilities_and_gallery_milestones(self):
        from engine.server import build_empty_state

        for state in (build_empty_state(self.projects), json.load(self.request("/api/projects")),
                      json.load(self.request("/api/state?project=demo"))):
            for name in ("ffmpeg", "codex", "jimeng_cli"):
                self.assertIs(type(state["capabilities"][name]), bool)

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

    def test_saving_manual_script_from_outline_reopens_body(self):
        project = self.post_json("/api/projects", title="手写故事")["slug"]
        self.post_json("/api/script-workshop", project=project, action="set_step", step=2)
        self.post_json("/api/script", project=project, content="# 第 01 幕\n她把信放在窗台上。")
        state = json.load(self.request("/api/state?project=" + project))
        self.assertTrue(state["script_pack"]["has_body"])
        self.assertEqual(3, state["script_workshop"]["step"])

    def test_director_exports_the_same_available_reference_frames_as_the_live_view(self):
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
        with zipfile.ZipFile(export_bundle("cut", self.projects)) as bundle:
            self.assertEqual(b"frame", bundle.read(frame))
        result = export_artifact("cut", projects_root=self.projects)
        html = Path(result["file"]).read_text(encoding="utf-8")
        data_line = next(line for line in html.splitlines() if line.startswith("const EMBEDDED_ASSETS="))
        assets = json.loads(data_line.removeprefix("const EMBEDDED_ASSETS=").removesuffix(";"))
        self.assertTrue(assets[frame].startswith("data:image/png;"))

    def upload(self, kind, filename, body=b"media", **query):
        params = urllib.parse.urlencode({"project": "demo", "filename": filename, **query})
        with self.request(f"/api/{kind}?{params}", body, method="POST") as response:
            return json.load(response)

    def test_jimeng_status_is_local_and_accepts_no_command(self):
        from unittest.mock import patch

        route = "/api/jimeng-status"
        result = {"version": "1.0.12", "status": "logged_in"}
        with patch("engine.server.jimeng_connection", return_value=result) as check:
            self.assertEqual(result, self.post_json(route))
            for extra, data, code in (({"Host": "outside.invalid"}, {}, 403),
                                      ({"Sec-Fetch-Site": "cross-site"}, {}, 403),
                                      ({}, {"command": "login"}, 400)):
                with self.subTest(extra=extra, data=data), self.assertRaises(urllib.error.HTTPError) as error:
                    self.request(route, json.dumps(data).encode(), {"Content-Type": "application/json", **extra}, "POST")
                self.assertEqual(code, error.exception.code)
            check.assert_called_once_with()

    def test_reference_analysis_only_accepts_a_local_scoped_media_request(self):
        from unittest.mock import patch

        route = "/api/reference-analysis"
        fields = {"project": "demo", "file": "reference/原片.mp4"}
        with patch("engine.server.request_analysis", return_value={"status": "queued"}) as submit:
            self.assertEqual("queued", self.post_json(route, **fields)["status"])
            submit.assert_called_once_with("demo", fields["file"], self.projects)
            for headers, payload, code in (
                ({"Content-Type": "text/plain"}, fields, 415),
                ({"Content-Type": "application/json", "Host": "example.invalid"}, fields, 403),
                ({"Content-Type": "application/json", "Origin": "https://example.invalid"}, fields, 403),
                ({"Content-Type": "application/json"}, {**fields, "prompt": "自定义文本"}, 400),
            ):
                with self.subTest(code=code, headers=headers), self.assertRaises(urllib.error.HTTPError) as error:
                    self.request(route, json.dumps(payload).encode(), headers, "POST")
                self.assertEqual(code, error.exception.code)
            self.assertEqual(1, submit.call_count)
        record = {"status": "done", "report": "# 参考片分析"}
        with patch("engine.server.get_analysis", return_value=record) as read:
            self.assertEqual(record, json.load(self.request(route + "?" + urllib.parse.urlencode(fields))))
            read.assert_called_once_with("demo", fields["file"], self.projects)
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/p/demo/files/.reference-analysis/job/draft.md")
        self.assertEqual(403, error.exception.code)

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

    def test_media_uploads_cleanup_bindings_and_offline_audio(self):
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
        with zipfile.ZipFile(export_bundle("demo", self.projects)) as bundle:
            self.assertEqual(b"dry-voice", bundle.read(original))
        artifact = Path(self.temp.name) / "darkroom.html"
        export_artifact("demo", out_path=artifact, projects_root=self.projects)
        self.assertIn("ZHJ5LXZvaWNl", artifact.read_text(encoding="utf-8"))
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

        # Trigger live lint endpoint in plan mode and verify persisted last_lint while unit lint_status stays UNRUN.
        lint_res = json.load(self.request("/api/lint", json.dumps({"mode": "plan"}).encode(), {"Content-Type": "application/json"}, "POST"))
        self.assertEqual("PASS", lint_res["status"])
        refreshed = json.load(self.request("/api/state"))
        self.assertEqual("PASS", refreshed["manifest"]["last_lint"]["status"])
        self.assertEqual("UNRUN", refreshed["manifest"]["units"]["S1-START"]["lint_status"])

        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/files/%2e%2e/%2e%2e/etc/passwd")
        self.assertEqual(403, caught.exception.code)

    def test_upload_reference_video(self):
        html = self.request("/").read().decode("utf-8")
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

    def test_contact_intake_keeps_manual_files_and_discards_stale_jobs(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch

        root = self.projects / "demo"
        contact = root / "reference/contact"
        contact.mkdir()
        (contact / "contact_sheet.jpg").write_bytes(b"hand-made")
        (contact / "notes.md").write_text("manual notes", encoding="utf-8")
        entered, release = threading.Event(), threading.Event()

        def decode(slug, source, *, projects_root):
            content = source.read_bytes()
            if content == b"slow":
                entered.set()
                if not release.wait(4):
                    raise AssertionError("unrelated requests blocked during extraction")
            if content == b"bad":
                raise ValueError("decode failed")
            directory = projects_root / slug / "reference/contact"
            directory.mkdir(parents=True)
            rel = "reference/contact/contact_sheet.jpg"
            (directory / "contact_sheet.jpg").write_bytes(content)
            (directory / "frames_meta.json").write_text(json.dumps({
                "source_video": source.name, "frames": [], "contact_sheets": [rel]
            }), encoding="utf-8")
            return {"status": "ok", "contact_sheets": [rel], "contact_sheet": rel}

        with patch("engine.server.intake_reference", side_effect=decode), ThreadPoolExecutor(1) as pool:
            slow = pool.submit(self.upload, "upload-reference", "old.mp4", b"slow")
            try:
                self.assertTrue(entered.wait(2))
                self.assertTrue(json.load(self.request("/api/revision?project=demo"))["project_exists"])
                newer = self.upload("upload-reference", "latest.mp4", b"current")["intake"]
                self.assertEqual("ok", newer["status"])
            finally:
                release.set()
            self.assertEqual("error", slow.result()["intake"]["status"])
            self.assertEqual("error", self.upload("upload-reference", "bad.mp4", b"bad")["intake"]["status"])
            self.assertNotEqual("reference/contact/contact_sheet.jpg", newer["contact_sheet"])
            self.assertEqual(b"current", (root / newer["contact_sheet"]).read_bytes())
            self.assertEqual(b"hand-made", (contact / "contact_sheet.jpg").read_bytes())
            self.assertEqual("manual notes", (contact / "notes.md").read_text(encoding="utf-8"))
            self.post_json("/api/delete-asset", project="demo", file="reference/latest.mp4")
            self.post_json("/api/delete-asset", project="demo", file=newer["contact_sheet"])
            ledger = json.loads((contact / "frames_meta.json").read_text(encoding="utf-8"))
            self.assertIsNone(ledger["source_video"])
            self.assertEqual([], ledger["contact_sheets"])
            entered.clear()
            release.clear()
            stale = pool.submit(self.upload, "upload-reference", "stale.mp4", b"slow")
            try:
                self.assertTrue(entered.wait(2))
                self.post_json("/api/projects/delete", project="demo")
                self.post_json("/api/projects", slug="demo", title="重建")
            finally:
                release.set()
            self.assertEqual("error", stale.result()["intake"]["status"])
            self.assertFalse(contact.exists())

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
        with zipfile.ZipFile(export_bundle("demo", self.projects)) as archive:
            self.assertEqual(b"legacy-voice", archive.read(rel))
        (root / version).unlink()
        self.assertNotIn(version, json.load(self.request("/api/state"))["available_version_files"])

    def test_ui_and_offline_export_have_animatic_and_safe_zone(self):
        html = self.request("/").read().decode("utf-8")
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
        target = export_html("demo", self.projects)
        offline = target.read_text(encoding="utf-8")
        self.assertIn("EMBEDDED_STATE={", offline)
        self.assertIn("0积分预演", offline)
        self.assertIn('"right": 16', offline)
        self.assertIn('"bottom": 28', offline)

    def test_offline_embedded_values_remain_data_in_a_single_script(self):
        marker = "</sCrIpT><p>剧本原文</p>"
        state = {"script_pack": {"content": marker}}
        html = render_workbench(state, marker, {marker: marker})
        scripts = re.findall(r"<script>(.*?)</script>", html, re.IGNORECASE | re.DOTALL)
        self.assertEqual(1, len(scripts))
        self.assertNotIn(marker, html)
        for name, expected in (("EMBEDDED_STATE", state), ("OFFLINE_ASSET_PREFIX", marker),
                               ("EMBEDDED_ASSETS", {marker: marker})):
            line = next(line for line in scripts[0].splitlines() if line.startswith(f"const {name}="))
            self.assertEqual(expected, json.loads(line.removeprefix(f"const {name}=").removesuffix(";")))

    @unittest.skipUnless(shutil.which("node"), "node is optional")
    def test_rendered_javascript_syntax_is_valid(self):
        live_html = self.request("/").read().decode("utf-8")
        offline_html = export_html("demo", self.projects).read_text(encoding="utf-8")
        for label, html in (("live", live_html), ("offline", offline_html)):
            self.assertEqual(1, html.count("<script>"), label)
            self.assertEqual(1, html.count("</script>"), label)
            match = re.search(r"<script>(.*)</script>", html, re.DOTALL)
            self.assertIsNotNone(match, f"Missing script block in {label}")
            js_file = Path(self.temp.name) / f"{label}.js"
            js_file.write_text(match.group(1), encoding="utf-8")
            proc = subprocess.run([shutil.which("node"), "--check", str(js_file)], text=True, capture_output=True, check=False)
            self.assertEqual(0, proc.returncode, f"JS syntax error in {label}: {proc.stderr}")

    def test_multi_project_hub_empty_create_switch_and_scoped_files(self):
        empty_projects = Path(self.temp.name) / "empty_projects"
        empty_projects.mkdir()
        hub = make_server(None, port=0, projects_root=empty_projects)
        t = threading.Thread(target=hub.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{hub.server_address[1]}"
        try:
            empty_state = json.load(urllib.request.urlopen(base + "/api/state", timeout=3))
            self.assertTrue(empty_state["empty"])
            self.assertEqual([], empty_state["projects"])

            # Create a project with Chinese title and NO manual slug.
            req = urllib.request.Request(
                base + "/api/projects",
                data=json.dumps({"title": "夜雨出租车", "platform": "douyin-9x16", "image_model": "seedream-5.5"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            created = json.load(urllib.request.urlopen(req, timeout=3))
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
            loaded = json.load(urllib.request.urlopen(f"{base}/api/state?project={urllib.parse.quote(slug)}", timeout=3))
            self.assertFalse(loaded["empty"])
            self.assertEqual("夜雨出租车", loaded["manifest"]["project"]["title"])
            self.assertEqual(["reference/moodboard/mood01.png"], [m["file"] for m in loaded["moodboard"]])
            self.assertEqual(["reference/contact/contact_sheet_01.jpg"], [c["file"] for c in loaded["contact_sheets"]])

            fetched_mood = urllib.request.urlopen(
                f"{base}/p/{urllib.parse.quote(slug)}/files/reference/moodboard/mood01.png", timeout=3
            ).read()
            self.assertEqual(b"mood-png", fetched_mood)
            fetched_sheet = urllib.request.urlopen(
                f"{base}/p/{urllib.parse.quote(slug)}/files/reference/contact/contact_sheet_01.jpg", timeout=3
            ).read()
            self.assertEqual(b"sheet-jpg", fetched_sheet)

            sample_file = empty_projects / slug / "assets" / "generated" / "sample.png"
            sample_file.write_bytes(b"png-data")
            fetched = urllib.request.urlopen(f"{base}/p/{urllib.parse.quote(slug)}/files/assets/generated/sample.png", timeout=3).read()
            self.assertEqual(b"png-data", fetched)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(f"{base}/p/{urllib.parse.quote(slug)}/files/%2e%2e/%2e%2e/etc/passwd", timeout=3)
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

        html = self.request("/").read().decode("utf-8")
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

        # Save script via /api/script and lock via /api/lock-script.
        saved = json.load(
            self.request(
                "/api/script",
                json.dumps({"project": "yuanque_test", "content": "# 《圆缺》\n\n## 定调\n| 组 | 内容 |\n|---|---|\n| 01 | 红砖老巷 |\n"}).encode("utf-8"),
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
        with urllib.request.urlopen(head_req, timeout=3) as hresp:
            self.assertEqual(200, hresp.status)
            self.assertEqual("bytes", hresp.headers.get("Accept-Ranges"))
            self.assertEqual("16", hresp.headers.get("Content-Length"))
            self.assertEqual(b"", hresp.read())

        req = urllib.request.Request(
            f"{self.base}/p/yuanque_test/files/reference/ref_demo.mp4",
            headers={"Range": "bytes=2-7"},
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            self.assertEqual(206, resp.status)
            self.assertEqual("bytes", resp.headers.get("Accept-Ranges"))
            self.assertEqual("bytes 2-7/16", resp.headers.get("Content-Range"))
            self.assertEqual(b"234567", resp.read())

        # Verify Darkroom V1.0 UI controls (compare slider, keyboard fast-review, video safe-zone, bundle download).
        for token in (
            "compareModal",
            "openCompareModal",
            "applyCompareSplit",
            "fastReviewModal",
            "openFastReview",
            "fastReviewAction",
            "video-safe-overlay",
            "toggleSafeZone",
            "downloadOfflineBundle",
            "exportBundleBtn",
        ):
            self.assertIn(token, html)

        # Verify self-contained portable offline review ZIP bundle via HTTP GET & HEAD.
        (proj / "out" / "E01.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\n你好\n", encoding="utf-8")
        bhead = urllib.request.Request(f"{self.base}/api/export-bundle?project=yuanque_test", method="HEAD")
        with urllib.request.urlopen(bhead, timeout=5) as hresp:
            self.assertEqual(200, hresp.status)
            self.assertEqual("application/zip", hresp.headers.get("Content-Type"))
            self.assertEqual(b"", hresp.read())

        with urllib.request.urlopen(f"{self.base}/api/export-bundle?project=yuanque_test", timeout=5) as bresp:
            self.assertEqual(200, bresp.status)
            zip_bytes = bresp.read()
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("index.html", names)
            self.assertIn("README.txt", names)
            self.assertIn("out/E01.mp4", names)
            self.assertIn("out/E01/S01.mp4", names)
            self.assertIn("out/E01.seams.png", names)
            self.assertIn("out/E01.srt", names)
            self.assertIn("reference/ref_demo.mp4", names)
            self.assertNotIn("out/old/E01.1.mp4", names)
            bundled_html = zf.read("index.html").decode("utf-8")
            self.assertIn('OFFLINE_ASSET_PREFIX="./"', bundled_html)
            self.assertIn("EMBEDDED_STATE={", bundled_html)
        bundle_disk = export_bundle("yuanque_test", self.projects)
        self.assertTrue(bundle_disk.is_file())

        # Verify self-contained standalone HTML artifact (zero localhost).
        art_out = Path(self.temp.name) / "standalone_darkroom.html"
        art_info = export_artifact("yuanque_test", out_path=art_out, projects_root=self.projects)
        self.assertEqual("exported", art_info["status"])
        self.assertTrue(art_out.is_file())
        self.assertGreaterEqual(art_info["embedded_images"], 1)
        art_html = art_out.read_text(encoding="utf-8")
        self.assertIn("EMBEDDED_ASSETS={", art_html)
        self.assertIn("data:image/png;base64,", art_html)
        self.assertIn("hasPlayableVideo", art_html)
        self.assertIn("saveOfflineDraft", art_html)


if __name__ == "__main__":
    unittest.main()
