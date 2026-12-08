from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine.doctor import _find_ffmpeg
from engine.manifest import init_project, lock_script, set_video_review
from engine.post_assembly import assemble_episode
from engine.qa_visual import probe_video_meta
from engine.treatments import save_treatment_proposals, select_treatment


class PostAssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"

    def tearDown(self):
        self.temp.cleanup()

    def test_assemble_episode_creates_playable_master_mp4_srt_and_vip_music_card(self):
        ff = _find_ffmpeg()
        if not ff.get("found"):
            self.skipTest("ffmpeg not installed")
        ffmpeg = ff["path"]

        slug = "post_demo"
        init_project(slug, "装配测试短片", platform="cinema-16x9", projects_root=self.projects)
        proj = self.projects / slug
        (proj / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：测试风格\n", encoding="utf-8")
        lock_script(slug, self.projects)
        save_treatment_proposals(
            slug,
            [{"id": "T1", "archetype_id": "intimate-realist"}, {"id": "T2", "archetype_id": "noir-pressure"}],
            projects_root=self.projects,
        )
        select_treatment(slug, "T1", projects_root=self.projects)

        (proj / "shots").mkdir(parents=True, exist_ok=True)
        (proj / "shots" / "E01.md").write_text(
            "# E01\n"
            "## S01\n"
            "基础视觉风格：测试风格\n"
            "分镜1：2秒，林晚低声说“天亮了”。\n"
            "声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n\n"
            "## S02\n"
            "基础视觉风格：测试风格\n"
            "分镜1：2秒，林晚转身走入雨中，画面中所有出镜角色全程不说话。\n"
            "声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n",
            encoding="utf-8",
        )

        out_e01 = proj / "out" / "E01"
        out_e01.mkdir(parents=True, exist_ok=True)
        for name, color in (("S01.mp4", "blue"), ("S02.mp4", "green"), ("_discarded.mp4", "red")):
            subprocess.run(
                [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", f"color=c={color}:s=320x180:d=1.2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2",
                    "-c:v", "libx264", "-c:a", "aac", str(out_e01 / name),
                ],
                check=True,
            )
        # Also mark a clip reshoot to ensure it is skipped.
        subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=yellow:s=320x180:d=1.0",
                "-f", "lavfi", "-i", "sine=frequency=330:duration=1.0",
                "-c:v", "libx264", "-c:a", "aac", str(out_e01 / "S03.mp4"),
            ],
            check=True,
        )
        set_video_review(slug, "E01/S01", "approved", note="ok", projects_root=self.projects)
        set_video_review(slug, "E01/S02", "approved", note="ok", projects_root=self.projects)
        set_video_review(slug, "E01/S03", "reshoot", note="skip me", projects_root=self.projects)

        # Optional free local BGM wav
        bgm_wav = proj / "assets" / "audio" / "free_bgm.wav"
        bgm_wav.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=3.0", str(bgm_wav)],
            check=True,
        )

        # Verify Jianying draft template command wiring via mock while running real ffmpeg master assembly.
        fake_jy_root = Path(self.temp.name) / "jy_drafts"
        fake_jy_root.mkdir()
        captured: list[list[str]] = []
        real_run = subprocess.run

        def fake_run(cmd, **kwargs):
            if cmd and Path(cmd[0]).name.lower().startswith("uv"):
                captured.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="Draft saved", stderr="")
            return real_run(cmd, **kwargs)

        import shutil as _shutil
        real_which = _shutil.which

        def fake_which(name):
            return "uv" if name == "uv" else real_which(name)

        with mock.patch("shutil.which", side_effect=fake_which), mock.patch(
            "subprocess.run", side_effect=fake_run
        ):
            res = assemble_episode(
                slug,
                act="01",
                bgm_path="assets/audio/free_bgm.wav",
                ending_card="天亮了",
                draft_root=str(fake_jy_root),
                projects_root=self.projects,
            )

        self.assertEqual("assembled", res["status"])
        self.assertEqual(2, res["clip_count"])
        master = proj / res["master_mp4"]
        self.assertTrue(master.is_file())
        meta = probe_video_meta(master)
        self.assertGreater(meta["duration_sec"], 2.0)
        self.assertTrue(meta["has_audio"])

        srt_text = (proj / res["srt_file"]).read_text(encoding="utf-8")
        self.assertIn("天亮了", srt_text)
        card_text = (proj / res["music_spotting_sheet"]).read_text(encoding="utf-8")
        self.assertIn("零付费音乐约定", card_text)
        self.assertIn("S01", card_text)

        self.assertTrue(res["jianying_draft"]["exported"])
        self.assertIn("--bgm-file", captured[0])
        self.assertIn("--srt-file", captured[0])


if __name__ == "__main__":
    unittest.main()
