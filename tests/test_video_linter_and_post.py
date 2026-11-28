from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine.channels.dreamina_cli import DreaminaCLIChannel
from engine.manifest import init_project, load_manifest, lock_script
from engine.post import parse_srt_midpoints, render_subs_check_sheet, render_title_card
from engine.registry import load_models
from engine.video_linter import lint_video_file, lint_video_text


REPO_ROOT = Path(__file__).resolve().parent.parent


VALID_VIDEO_MD = """# 《测试短片》E01 视频分镜（首帧直驱版 · Seedance 2.0 Fast VIP）

| 段 | 时长 | 功能·档位 | 主运镜 | 出场人物 | 场景 | 台词 |
|---|---|---|---|---|---|---|
| S01W | 5s | 开场·圆 | 固定 | 林晚 | 老巷 | 林晚："晚安，明天见。" |
| S01C | 4s | 留白·缺 | 固定 | 无人 | 空巷 | 无 |

<!-- 生成参考（首帧锁图模式 --first-frame，不混用 --ref）
S01W: first-frame=file:shots_img/E01.S01W.png
S01C: first-frame=file:shots_img/E01.S01C.png
-->

## S01W

基础视觉风格：真人实拍写实电影照片质感，35mm 彩色负片细颗粒，自然真实光影衰减与生活肌理，低饱和克制电影色调。

画面具体需要展示的内容：
本片段场景设定在：老巷黄昏。生成一个由以下 1 个分镜组成的视频。
分镜1：5秒：50mm 平视中近景，固定机位，镜头位置和方向不变。林晚微侧头望向右侧，嘴唇随每个字清晰地一开一合，轻声说："晚安，明天见。"说完嘴唇自然合拢，绝不看向镜头。
声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。

## S01C

基础视觉风格：真人实拍写实电影照片质感，35mm 彩色负片细颗粒，自然真实光影衰减与生活肌理，低饱和克制电影色调。

画面具体需要展示的内容：
本片段场景设定在：冷雨空巷。生成一个由以下 1 个分镜组成的视频。
分镜1：4秒：50mm 平视中近景，固定机位，镜头位置和方向不变。细雨轻落空巷，路面反光静止不动。画面中无人出场，全程静默无任何台词。
声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。
"""


class VideoLinterAndPostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"

    def tearDown(self):
        self.temp.cleanup()

    def test_video_model_cards_are_active_with_verified_capabilities(self):
        models = load_models()
        for mid, max_dur in (("seedance-2.5", 30), ("seedance-2.0", 15)):
            self.assertIn(mid, models)
            card = models[mid]
            self.assertEqual("video", card["category"])
            self.assertEqual("active", card["status"])
            self.assertEqual(4, card["capabilities"]["duration_min"])
            self.assertEqual(max_dur, card["capabilities"]["duration_max"])
            self.assertTrue(card["capabilities"]["first_frame_excludes_ref"])

    def test_video_linter_passes_clean_first_frame_script(self):
        proj = Path(self.temp.name) / "proj_ok"
        (proj / "shots_img").mkdir(parents=True)
        (proj / "shots_img" / "E01.S01W.png").write_bytes(b"png")
        (proj / "shots_img" / "E01.S01C.png").write_bytes(b"png")
        res = lint_video_text(VALID_VIDEO_MD, project_root=proj)
        self.assertEqual("PASS", res["status"], res["findings"])
        self.assertEqual("seedance-2.0", res["model"])
        self.assertEqual(2, res["segment_count"])
        self.assertEqual(9.0, res["total_duration_sec"])
        self.assertEqual(0, res["p0"])

    def test_video_linter_catches_all_p0_and_p1_rules(self):
        bad_md = """# 《错题集》E01（Seedance 2.0 Fast VIP）

| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |
|---|---|---|---|---|---|---|
| S01 | 5s | 对白 | 固定 | 林晚 | 房间 | 林晚："今天天气真不错我们一会儿一起去吃饭吧好不好啊" |
| S02 | 16s | 空镜 | 固定 | 无人 | 空房 | 无 |

<!-- 生成参考
S01: first-frame=file:shots_img/missing.png --ref 林晚=node:cast/林晚
S02: first-frame=file:shots_img/missing2.png
-->

## S01

基础视觉风格：风格A。
分镜1：4秒：{{林晚}} 站在窗边不触碰门铃，说："今天天气真不错我们一会儿一起去吃饭吧好不好啊"，伴随柔和背景音乐，段尾淡出至黑。
声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。

## S02

基础视觉风格：风格B。
分镜1：16秒：空房间静静不动，屏幕显示字幕。
声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。
"""
        proj = Path(self.temp.name) / "proj_bad"
        proj.mkdir(parents=True)
        res = lint_video_text(bad_md, project_root=proj)
        self.assertEqual("FAIL", res["status"])
        rules = {item["rule_id"] for item in res["findings"]}
        expected = {
            "VID-FIRST-FRAME-REF-CONFLICT",
            "VID-FIRST-FRAME-ALIAS",
            "VID-FIRST-FRAME-MISSING",
            "VID-DURATION-MISMATCH",
            "VID-DURATION-RANGE",
            "VID-STYLE-DRIFT",
            "VID-DIALOGUE-TAIL",
            "VID-LIPSYNC-MISSING",
            "VID-SILENT-TAIL",
            "VID-SILENT-LOCK-MISSING",
            "VID-ASK-BGM",
            "VID-ASK-BURN-SUB",
            "VID-FADE-BLACK",
            "VID-NEG-RECALL",
            "VID-DIALOGUE-PACE",
            "VID-MODEL-LONG-DIALOGUE",
        }
        self.assertTrue(expected.issubset(rules), f"Missing rules: {expected - rules}")

        # Seedance 2.5 allows 16s and does not emit Seedance 2.0 long-dialogue warning.
        res25 = lint_video_text(bad_md, model_id="seedance-2.5", project_root=proj)
        rules25 = {item["rule_id"] for item in res25["findings"]}
        self.assertNotIn("VID-DURATION-RANGE", rules25)
        self.assertNotIn("VID-MODEL-LONG-DIALOGUE", rules25)

    def test_parse_srt_midpoints_and_channel_probe(self):
        srt = Path(self.temp.name) / "sample.srt"
        srt.write_text(
            "1\n00:00:00,500 --> 00:00:02,500\n第一句台词。\n\n2\n00:00:03,000 --> 00:00:05,000\n第二句台词。\n",
            encoding="utf-8",
        )
        cues = parse_srt_midpoints(srt)
        self.assertEqual(2, len(cues))
        self.assertEqual(1.5, cues[0]["midpoint"])
        self.assertEqual(4.0, cues[1]["midpoint"])

        cap = DreaminaCLIChannel().probe_capabilities()
        self.assertIn("available", cap)
        self.assertIn("cli", cap)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required for real post-production test")
    def test_real_ffmpeg_title_card_and_subs_check_sheet(self):
        out_dir = Path(self.temp.name) / "post_out"
        title_mp4 = out_dir / "title.mp4"
        check_png = out_dir / "title_check.png"
        t_res = render_title_card(
            title_mp4,
            "圆 缺",
            lines=["人这一生，就是一场漫长的告别。", "好在每一次圆满，都曾真实发生过。"],
            duration=2.0,
            width=640,
            height=360,
            check_image_path=check_png,
        )
        self.assertEqual("ok", t_res["status"])
        self.assertTrue(title_mp4.is_file() and title_mp4.stat().st_size > 1000)
        self.assertTrue(check_png.is_file() and check_png.stat().st_size > 500)

        srt = out_dir / "demo.srt"
        srt.write_text("1\n00:00:00,200 --> 00:00:00,800\n台词一\n\n2\n00:00:01,000 --> 00:00:01,800\n台词二\n", encoding="utf-8")
        sheet = out_dir / "subs_check.png"
        s_res = render_subs_check_sheet(title_mp4, sheet, srt_path=srt, cols=2, tile_width=320, tile_height=180)
        self.assertEqual("ok", s_res["status"])
        self.assertEqual(2, s_res["frames"])
        self.assertTrue(sheet.is_file() and sheet.stat().st_size > 500)

    def test_studio_cli_lint_video_and_video_review_persist(self):
        slug = "vtest_cli"
        init_project(slug, "视频门禁测试", platform="cinema-16x9", projects_root=self.projects)
        proj = self.projects / slug
        (proj / "01_script_pack.md").write_text("# 测试\n正文\n", encoding="utf-8")
        lock_script(slug, self.projects)
        (proj / "shots_img").mkdir(parents=True)
        (proj / "shots_img" / "E01.S01W.png").write_bytes(b"png")
        (proj / "shots_img" / "E01.S01C.png").write_bytes(b"png")
        (proj / "shots").mkdir(parents=True)
        shots_file = proj / "shots" / "E01.md"
        shots_file.write_text(VALID_VIDEO_MD, encoding="utf-8")

        res = lint_video_file(shots_file, project_root=proj, manifest=load_manifest(slug, self.projects))
        self.assertEqual("PASS", res["status"])
        self.assertEqual("shots/E01.md", res["file"])

        # Sanity-check studio.py CLI parser exposes lint-video, video-review, and post subcommands.
        proc = subprocess.run([sys.executable, str(REPO_ROOT / "studio.py"), "lint-video", "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(0, proc.returncode)
        proc2 = subprocess.run([sys.executable, str(REPO_ROOT / "studio.py"), "post", "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(0, proc2.returncode)

    def test_seedance_25_and_20_official_spec_rules(self):
        models = load_models()
        self.assertEqual(15000, models["seedance-2.5"]["capabilities"]["max_prompt_chars"])
        self.assertTrue(models["seedance-2.5"]["capabilities"]["supports_timestamps"])
        self.assertFalse(models["seedance-2.0"]["capabilities"]["supports_timestamps"])
        self.assertTrue((REPO_ROOT / "registry/models/seedance-2.5/recipes.md").is_file())
        self.assertTrue((REPO_ROOT / "registry/models/seedance-2.0/recipes.md").is_file())

        # Clean Seedance 2.5 continuous integer-second timeline passes with 0 P0.
        clean_25 = """# 《连拍测试》E01（Seedance 2.5）

| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |
|---|---|---|---|---|---|---|
| S01 | 9s | 对白 | 复合缓推 | 林晚 | 茶馆 | 林晚："今天不走了。" |

## S01

基础视觉风格：35mm 胶片电影质感。
镜头1｜0s-4s：中景，林晚深感惊叹（正常人眼，眼睛不发光），嘴唇随每个字清晰地一开一合，说："今天不走了。"
镜头2｜4s-9s：切近景，林晚嘴唇闭合，雨水敲打窗玻璃。
声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。
"""
        ok25 = lint_video_text(clean_25, model_id="seedance-2.5")
        self.assertEqual("PASS", ok25["status"])
        self.assertEqual(9.0, ok25["total_duration_sec"])
        self.assertEqual(0, ok25["p0"])
        self.assertNotIn("VID-GLOW-EYE-CUE", {f["rule_id"] for f in ok25["findings"]})

        # Seedance 2.0 rejects/warns timestamps; Seedance 2.5 catches timeline gap, edit misref, and glowing-eye cue.
        bad_spec = """# 《雷区测试》E01（Seedance 2.5）

| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |
|---|---|---|---|---|---|---|
| S01 | 8s | 编辑 | 固定 | 高砚 | 走廊 | 无 |

## S01

基础视觉风格：写实电影质感。
局部修改：参考视频1，0s-3s 高砚双眼满是狂热膜拜，5s-8s 画面中所有出镜角色全程不说话。
声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。
"""
        r25 = lint_video_text(bad_spec, model_id="seedance-2.5")
        rules25 = {f["rule_id"] for f in r25["findings"]}
        self.assertEqual("FAIL", r25["status"])
        self.assertIn("VID-25-TIMELINE-GAP", rules25)
        self.assertIn("VID-EDIT-MISREF", rules25)
        self.assertIn("VID-GLOW-EYE-CUE", rules25)

        r20 = lint_video_text(bad_spec, model_id="seedance-2.0")
        rules20 = {f["rule_id"] for f in r20["findings"]}
        self.assertIn("VID-20-TIMESTAMP", rules20)
        self.assertIn("VID-EDIT-MISREF", rules20)
        self.assertNotIn("VID-25-TIMELINE-GAP", rules20)


if __name__ == "__main__":
    unittest.main()
