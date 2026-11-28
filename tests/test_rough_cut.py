from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from engine.channels.dreamina_cli import _find_cli
from engine.manifest import ManifestError, init_project, lock_script, set_video_review
from engine.rough_cut import canvas_binding, compose_rough_cut, connect_canvas, episode_segments


class RoughCutTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name)
        init_project("film", "试片", projects_root=self.projects)
        self.root = self.projects / "film"
        (self.root / "01_script_pack.md").write_text("生日饭桌。", encoding="utf-8")
        lock_script("film", self.projects)
        self.media = self.root / "out/E01"
        self.media.mkdir()
        (self.root / "shots/E01.md").write_text("## S02\n先开门。\n## S01\n后落座。", encoding="utf-8")

    def review(self, segment):
        set_video_review("film", "E01/" + segment, "approved", projects_root=self.projects)

    def test_requires_all_reviewed_clips_and_rechecks_on_publication(self):
        for segment in ["S01", "S02"]:
            (self.media / f"{segment}.mp4").write_bytes(b"source")
        with self.assertRaisesRegex(ManifestError, "听审"):
            compose_rough_cut("film", "01", self.projects)
        for segment in ["S01", "S02"]:
            self.review(segment)
        def encode(args, **kwargs):
            self.assertLess(args.index(str(self.media / "S02.mp4")), args.index(str(self.media / "S01.mp4")))
            Path(args[args.index("--out") + 1]).write_bytes(b"partial")
            (self.media / "S02.mp4").write_bytes(b"updated footage")
            return subprocess.CompletedProcess(args, 0, b'{"status":"success"}')
        with patch("engine.rough_cut._find_cli", return_value="jimeng"), patch("engine.rough_cut.subprocess.run", side_effect=encode):
            with self.assertRaisesRegex(ManifestError, "更新"):
                compose_rough_cut("film", "01", self.projects)
        self.assertEqual([], list((self.root / "out").glob("*.mp4")))

    def test_invalid_inputs_and_existing_canvas(self):
        with self.assertRaises(ManifestError):
            episode_segments(self.root, "../")
        with self.assertRaises(ManifestError):
            connect_canvas("film", "https://example.test", self.projects)
        self.assertEqual("unbound", canvas_binding(self.root)["status"])
        config = self.root / ".jimeng/config.json"
        config.parent.mkdir()
        config.write_text(json.dumps({"projectId":"12345"}), encoding="utf-8")
        with patch("engine.rough_cut.subprocess.run") as run:
            self.assertEqual("bound", connect_canvas("film", "", self.projects)["status"])
            run.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg") and _find_cli("jimeng-novel"), "local FFmpeg and Jimeng required")
    def test_local_movie_can_be_decoded_in_script_order(self):
        ffmpeg = shutil.which("ffmpeg")
        for segment, colour in [("S01", "red"), ("S02", "blue")]:
            subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                            f"color={colour}:s=128x96:r=10:d=0.6", "-c:v", "libx264",
                            str(self.media / f"{segment}.mp4")], check=True)
            self.review(segment)
        result = compose_rough_cut("film", "01", self.projects)
        output = self.root / result["file"]
        for offset, channel in [("0.1", 2), ("0.8", 0)]:
            decoded = subprocess.check_output([ffmpeg, "-nostdin", "-loglevel", "error", "-ss", offset,
                                              "-i", str(output), "-frames:v", "1", "-vf", "scale=1:1",
                                              "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
            self.assertEqual(3, len(decoded))
            self.assertGreater(decoded[channel], 180)
        self.assertEqual(result, compose_rough_cut("film", "01", self.projects))
