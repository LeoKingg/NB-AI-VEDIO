from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from engine.manifest import init_project
from engine.ref_intake import intake_reference
from engine.registry import freshness_issues


class ReferenceAndEvolutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("demo", "Demo", projects_root=self.projects)

    def tearDown(self):
        self.temp.cleanup()

    def test_missing_ffmpeg_degrades_gracefully(self):
        with mock.patch("engine.ref_intake.shutil.which", return_value=None):
            result = intake_reference("demo", Path("missing.mp4"), projects_root=self.projects)
        self.assertEqual("unavailable", result["status"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is optional")
    def test_real_ffmpeg_contact_sheet(self):
        video = Path(self.temp.name) / "sample.mp4"
        subprocess.run([
            shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=160x120:d=1", "-pix_fmt", "yuv420p", str(video),
        ], check=True)
        result = intake_reference("demo", video, interval=0.25, projects_root=self.projects)
        self.assertEqual("ok", result["status"])
        self.assertTrue((self.projects / "demo" / result["contact_sheet"]).is_file())

    def test_freshness_warning(self):
        registry = Path(self.temp.name) / "registry"
        folder = registry / "models" / "old"; folder.mkdir(parents=True)
        (folder / "rules.json").write_text(json.dumps({"id": "old", "last_verified": "2020-01-01", "stale_after_days": 1}), encoding="utf-8")
        issues = freshness_issues(registry, date(2026, 11, 27))
        self.assertEqual("old", issues[0]["id"])


if __name__ == "__main__":
    unittest.main()

