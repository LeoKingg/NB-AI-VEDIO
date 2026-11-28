from __future__ import annotations

import io
import json
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import studio
from engine.manifest import init_project
from engine.server import export_bundle, make_server
from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_JSON
from tests.test_script_workshop_v2 import VALID_FULL_SCRIPT, VALID_OUTLINE_JSON


class StudioCliAndServerV2Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        self.tmp = Path(temp.name)
        init_project("dual", "双轨样板", platform="douyin-9x16", projects_root=self.projects)
        self.root = self.projects / "dual"
        self.ref = "reference/demo.mp4"
        (self.root / self.ref).write_bytes(b"sample-video")

    def _run_cli(self, argv: list[str]) -> dict:
        buf = io.StringIO()
        with (
            patch("engine.manifest.PROJECTS_ROOT", self.projects),
            patch("engine.reference_analysis.PROJECTS_ROOT", self.projects),
            redirect_stdout(buf),
        ):
            code = studio.main(argv)
        self.assertEqual(0, code)
        return json.loads(buf.getvalue())

    def test_antigravity_cli_roundtrip_and_darkroom_http_and_bundle_export(self):
        bd_file = self.tmp / "bd.json"
        bd_file.write_text(json.dumps(SAMPLE_BREAKDOWN_JSON, ensure_ascii=False), encoding="utf-8")
        saved_bd = self._run_cli(["save-breakdown", "dual", self.ref, "--json-file", str(bd_file), "--model", "antigravity"])
        self.assertTrue((self.root / saved_bd["files"]["json"]).is_file())
        self.assertTrue((self.root / saved_bd["files"]["md"]).is_file())

        outline_file = self.tmp / "outline.json"
        outline_file.write_text(json.dumps(VALID_OUTLINE_JSON, ensure_ascii=False), encoding="utf-8")
        ws_after_outline = self._run_cli(["save-outline", "dual", "--json-file", str(outline_file)])
        self.assertEqual(2, ws_after_outline["step"])

        draft_file = self.tmp / "script.md"
        draft_file.write_text(VALID_FULL_SCRIPT, encoding="utf-8")
        ws_after_draft = self._run_cli(["save-script-draft", "dual", "--file", str(draft_file), "--summary", "反重力初稿", "--accept"])
        self.assertEqual(3, ws_after_draft["step"])
        self.assertTrue(ws_after_draft["validation"]["ok"])

        status = self._run_cli(["workshop-status", "dual"])
        self.assertEqual(1, len(status["versions"]))
        self.assertTrue(status["reference_breakdowns"][self.ref]["has_breakdown"])

        # Start Darkroom HTTP server and verify new endpoints + state + bundle export.
        server = make_server("dual", "127.0.0.1", 0, projects_root=self.projects)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/api/state?project=dual") as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertIn(self.ref, st["reference_breakdowns"])
        self.assertEqual(3, st["script_workshop"]["step"])

        with urllib.request.urlopen(f"{base}/api/script-workshop?project=dual") as resp:
            ws_api = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(ws_api["validation"]["ok"])

        # Save manual breakdown edit over HTTP.
        edited = dict(SAMPLE_BREAKDOWN_JSON)
        edited["core_diagnosis"] = {**SAMPLE_BREAKDOWN_JSON["core_diagnosis"], "one_liner": "经暗房修订的一句话片核"}
        req = urllib.request.Request(
            f"{base}/api/reference-breakdown-save",
            data=json.dumps({"project": "dual", "file": self.ref, "breakdown": edited}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            saved_http = json.loads(resp.read().decode("utf-8"))
        self.assertEqual("经暗房修订的一句话片核", saved_http["breakdown"]["core_diagnosis"]["one_liner"])

        # Export offline bundle and verify breakdown JSON & MD are included.
        bundle = export_bundle("dual", projects_root=self.projects)
        with zipfile.ZipFile(bundle, "r") as zf:
            names = set(zf.namelist())
        self.assertIn(saved_bd["files"]["json"], names)
        self.assertIn(saved_bd["files"]["md"], names)
