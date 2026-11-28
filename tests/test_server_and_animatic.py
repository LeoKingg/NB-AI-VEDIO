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

from engine.manifest import init_project, lock_script, sync_units
from engine.server import export_artifact, export_bundle, export_html, make_server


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

    @unittest.skipUnless(shutil.which("node"), "node is optional")
    def test_rendered_javascript_syntax_is_valid(self):
        live_html = self.request("/").read().decode("utf-8")
        offline_html = export_html("demo", self.projects).read_text(encoding="utf-8")
        for label, html in (("live", live_html), ("offline", offline_html)):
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
