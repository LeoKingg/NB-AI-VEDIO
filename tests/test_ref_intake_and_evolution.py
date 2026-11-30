from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

import studio
from engine.manifest import init_project
from engine.registry import freshness_issues


class ReferenceAndEvolutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("demo", "Demo", projects_root=self.projects)

    def tearDown(self):
        self.temp.cleanup()

    def test_freshness_warning(self):
        registry = Path(self.temp.name) / "registry"
        folder = registry / "models" / "old"
        folder.mkdir(parents=True)
        (folder / "rules.json").write_text(
            json.dumps({"id": "old", "last_verified": "2020-01-01", "stale_after_days": 1}),
            encoding="utf-8",
        )
        issues = freshness_issues(registry, date(2026, 11, 27))
        self.assertEqual("old", issues[0]["id"])

    def test_studio_cli_end_to_end_and_exit_codes(self):
        with mock.patch("engine.manifest.PROJECTS_ROOT", self.projects):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = studio.main(["init", "cli_demo", "--title", "CLI实测"])
            self.assertEqual(0, rc)

            # Register prop entity via CLI.
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = studio.main(
                    ["entity", "cli_demo", "props", "PRP-CUP", "--name", "瓷杯", "--states", '{"S0":"满水","S1":"打翻"}']
                )
            self.assertEqual(0, rc)

            sb = self.projects / "cli_demo" / "02_act01.md"
            sb.write_text(
                "<!-- PROMPT_START: S01-START -->\n"
                "layer: shot\nact: 01\nmodel: seedream-5.5\naspect_ratio: 9:16\nresolution: 2K\n"
                "state_tags: {PRP-CUP: S0}\n"
                "prompt: |\n"
                "50mm 中近景，雨夜车厢内的弱 LED 顶光斜照在瓷杯边缘，保留真实暗部阴影与胶片颗粒。\n"
                "<!-- PROMPT_END -->\n",
                encoding="utf-8",
            )

            # Unlocked lint --file must return exit code 1 (lint fail) and NOT write units to manifest.
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as ex:
                    studio.main(["lint", "cli_demo", "--file", str(sb), "--mode", "plan", "--json"])
            self.assertEqual(1, ex.exception.code)
            manifest_unlocked = json.loads((self.projects / "cli_demo" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual({}, manifest_unlocked["units"])

            # Lock script, sync, and lint in plan mode -> PASS (exit code 0).
            (self.projects / "cli_demo" / "01_script_pack.md").write_text("# CLI实测\n真实动作剧本。\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(0, studio.main(["lock-script", "cli_demo"]))
                self.assertEqual(0, studio.main(["sync", "cli_demo", "--file", str(sb)]))
                self.assertEqual(0, studio.main(["lint", "cli_demo", "--mode", "plan", "--json"]))
                self.assertEqual(0, studio.main(["status", "cli_demo"]))
                self.assertEqual(0, studio.main(["check-freshness"]))


if __name__ == "__main__":
    unittest.main()
