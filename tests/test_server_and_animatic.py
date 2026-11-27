from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from engine.manifest import init_project, lock_script, sync_units
from engine.server import export_html, make_server


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("demo", "Demo", projects_root=self.projects)
        (self.projects / "demo" / "01_script_pack.md").write_text("# Demo\nScene\n", encoding="utf-8")
        lock_script("demo", self.projects)
        sync_units("demo", [
            {"id": "HERO-LOOKDEV", "layer": "hero", "kind": "image", "model": "seedream-5.5", "prompt": "定调"},
            {"id": "S1", "layer": "shot", "kind": "image", "act": "01", "shot_order": 1, "model": "seedream-5.5", "prompt": "镜头", "est_duration_sec": 0.1},
        ], {"01": ["起势", "余韵"]}, self.projects)
        self.server = make_server("demo", port=0, projects_root=self.projects)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=2)
        self.temp.cleanup()

    def request(self, path, data=None, headers=None, method=None):
        return urllib.request.urlopen(urllib.request.Request(self.base + path, data=data, headers=headers or {}, method=method), timeout=3)

    def test_state_upload_markup_review_and_path_security(self):
        state = json.load(self.request("/api/state"))
        self.assertEqual("demo", state["manifest"]["project"]["slug"])
        upload = json.load(self.request("/api/upload?unit_id=S1", b"image", {"X-Filename": "shot.png"}, "POST"))
        self.assertEqual("v1", upload["record"]["version"])
        markup = json.load(self.request("/api/upload-markup?unit_id=S1", b"markup", {"X-Filename": "mark.png"}, "POST"))
        self.assertIn("assets/markups", markup["file"])
        payload = json.dumps({"unit_id": "S1", "status": "approved", "version": "v1"}).encode()
        reviewed = json.load(self.request("/api/review", payload, {"Content-Type": "application/json"}, "POST"))
        self.assertEqual("approved", reviewed["unit"]["review_status"])
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/files/%2e%2e/%2e%2e/etc/passwd")
        self.assertEqual(403, caught.exception.code)

    def test_ui_and_offline_export_have_animatic_and_safe_zone(self):
        html = self.request("/").read().decode()
        self.assertIn("Animatic", html); self.assertIn("safeToggle", html)
        target = export_html("demo", self.projects)
        offline = target.read_text(encoding="utf-8")
        self.assertIn("EMBEDDED_STATE={", offline)
        self.assertIn("0积分预演", offline)


if __name__ == "__main__":
    unittest.main()

