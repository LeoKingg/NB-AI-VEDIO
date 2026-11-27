from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

import studio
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

    def test_mocked_ffmpeg_cleans_stale_avoids_glob_and_paginates_over_16_frames(self):
        video = Path(self.temp.name) / "ref.mp4"
        video.write_bytes(b"fake-mp4")
        frames_dir = self.projects / "demo" / "reference" / "contact" / "frames"
        frames_dir.mkdir(parents=True)
        stale = frames_dir / "frame_9999.jpg"
        stale.write_bytes(b"old-stale")

        calls: list[list[str]] = []

        def fake_run(cmd, *args, **kwargs):
            calls.append(cmd)
            self.assertNotIn("-pattern_type", cmd)
            out_arg = Path(cmd[-1])
            if out_arg.name == "frame_%04d.jpg":
                # Simulate 20 extracted scene-cut frames with showinfo timestamps.
                stderr_lines = []
                for idx in range(1, 21):
                    (out_arg.parent / f"frame_{idx:04d}.jpg").write_bytes(f"f{idx}".encode())
                    stderr_lines.append(f"[Parsed_showinfo] n:{idx-1} pts_time:{idx * 1.5:.2f}")
                return subprocess.CompletedProcess(cmd, 0, "", "\n".join(stderr_lines))
            out_arg.write_bytes(b"sheet-jpg")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch("engine.ref_intake.shutil.which", return_value="/usr/bin/ffmpeg"), mock.patch(
            "engine.ref_intake.subprocess.run", side_effect=fake_run
        ):
            result = intake_reference("demo", video, threshold=0.35, interval=2.0, projects_root=self.projects)

        self.assertFalse(stale.exists())
        self.assertEqual("ok", result["status"])
        self.assertEqual("scene-cut", result["mode"])
        self.assertEqual(20, result["frames"])
        self.assertEqual(2, len(result["contact_sheets"]))
        meta = json.loads((self.projects / "demo" / result["meta_file"]).read_text(encoding="utf-8"))
        self.assertEqual(20, len(meta["frames"]))
        self.assertEqual(1.5, meta["frames"][0]["timestamp_sec"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is optional")
    def test_real_ffmpeg_contact_sheet(self):
        video = Path(self.temp.name) / "sample.mp4"
        subprocess.run(
            [
                shutil.which("ffmpeg"),
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=160x120:d=1",
                "-pix_fmt",
                "yuv420p",
                str(video),
            ],
            check=True,
        )
        result = intake_reference("demo", video, interval=0.25, projects_root=self.projects)
        self.assertEqual("ok", result["status"])
        self.assertTrue((self.projects / "demo" / result["contact_sheet"]).is_file())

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
