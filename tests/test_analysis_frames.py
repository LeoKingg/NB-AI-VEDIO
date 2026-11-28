from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.analysis_frames import MAX_FRAMES, _sample_times, prepare_analysis_material
from engine.manifest import ManifestError


class AnalysisFrameTests(unittest.TestCase):
    def test_times_cover_long_films_with_a_bounded_number_of_images(self):
        times = _sample_times(3 * 3600)
        self.assertEqual(MAX_FRAMES, len(times))
        self.assertEqual(0, times[0])
        self.assertGreater(times[-1], 3 * 3600 - 1)
        self.assertEqual(sorted(set(times)), times)
        self.assertEqual([0.0], _sample_times(0.12))

    def test_missing_decoder_explains_the_next_step(self):
        with patch("engine.analysis_frames.shutil.which", return_value=None):
            with self.assertRaisesRegex(ManifestError, "FFmpeg"):
                prepare_analysis_material(Path("movie.mp4"), Path("."))

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_timestamped_sheets_and_partial_last_page_from_real_clip(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            movie = directory / "彩条.mp4"
            subprocess.run([shutil.which("ffmpeg"), "-nostdin", "-loglevel", "error",
                            "-f", "lavfi", "-i", "testsrc2=size=128x96:rate=2:duration=14",
                            "-c:v", "mpeg4", str(movie)], check=True)
            sheets, evidence = prepare_analysis_material(movie, directory)
            self.assertEqual(2, len(sheets))
            self.assertTrue(all(path.read_bytes().startswith(b"\xff\xd8") for path in sheets))
            self.assertIn("第 2 张", evidence)
            self.assertIn("13.50", evidence)
            self.assertIn("14.00 秒", evidence)
