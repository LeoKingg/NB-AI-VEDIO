from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from engine import reference_analysis as analysis
from engine.analysis_frames import parse_srt_text, prepare_reference_evidence
from engine.manifest import ManifestError, init_project
from engine.reference_breakdown import (
    breakdown_paths,
    cleanup_breakdown,
    list_reference_breakdowns,
    load_breakdown,
    render_breakdown_markdown,
    save_breakdown,
    save_breakdown_markdown,
    validate_and_normalize_breakdown,
)


SAMPLE_BREAKDOWN_JSON = {
    "core_diagnosis": {
        "one_liner": "母亲在三次全家福合影中始终被挤在镜头外，第四次她自己按下快门定格空桌。",
        "emotion_arc": "热闹喜庆 → 隐忍失落 → 无声决裂",
        "hook_3s": "开场 1.2 秒手机倒计时嘀声 + 母亲端菜退出画面边缘的错位构图。",
        "twist_points": ["14秒：女儿重新排座却忘了留椅子", "38秒：母亲悄悄把围裙解下放在门把上"],
        "ending_hook": "手机相册里唯一一张清晰合影只有母亲的背影和半碗冷汤。",
    },
    "beats": [
        {
            "beat_id": "B01",
            "phase": "起势",
            "time_range": "00:00-00:06",
            "shot_ids": ["S01", "S02"],
            "function": "建立生日饭局氛围并埋下母亲缺席构图伏笔",
            "pacing_note": "两镜快切建立，3秒内抛钩子",
            "adaptable_slot": "可替换为任意家庭或职场集体照场景",
        },
        {
            "beat_id": "B02",
            "phase": "反转",
            "time_range": "00:06-00:14",
            "shot_ids": ["S03"],
            "function": "特写道具变化揭露心理防线松动",
            "pacing_note": "长镜停顿 1 秒放大静音压迫感",
            "adaptable_slot": "可替换核心物证（旧怀表/工牌/裂屏手机）",
        },
    ],
    "shots": [
        {
            "shot_id": "S01",
            "shot_size": "中景",
            "camera_angle_move": "正面固定机位",
            "visual_action": "圆桌前一家人挤向镜头，最左侧一只手正把汤碗端进画面。",
            "dialogue_or_caption": "[画面字幕] 三、二、一，笑！",
            "narrative_role": "黄金 3 秒视觉与构图错位钩子",
        },
        {
            "shot_id": "S02",
            "shot_size": "特写",
            "camera_angle_move": "低机位微推",
            "visual_action": "桌上旧手机倒计时跳到 0，闪光灯亮起。",
            "dialogue_or_caption": "[画面字幕] 再来一张！",
            "narrative_role": "制造重复节奏感",
        },
    ],
    "visual_dna_and_subtraction": {
        "lighting_and_color": "2700K 餐厅暖顶灯配窗外冷蓝夜色，暗部偏冷青。",
        "composition_and_texture": "35mm 实拍微颗粒，前景虚化茶杯制造窥视纵深。",
        "original_actor_count": 5,
        "original_space_count": 3,
        "ai_subtraction_advice": [
            "将原片 5 位亲戚合并为 2 位核心主角（母亲 + 女儿）",
            "将厨房/客厅/楼道 3 个场景收敛为 1 个老餐桌单空间",
        ],
    },
    "adaptation_blueprint": {
        "keep_skeleton": ["3秒倒计时错位钩子", "三次重复构图升级", "静默1秒后无声收尾"],
        "swap_dimensions": ["人物关系（改师徒或父女）", "空间（改深夜修表铺）", "核心道具（旧怀表）"],
        "directions": [
            {
                "id": "DIR-01",
                "title": "深夜老餐馆父女打烊账本",
                "premise": "打烊前女儿连拍三条探店视频，父亲每次都主动退到油烟帘后。",
                "keep": ["3秒构图错位钩子", "三次重复动作升级"],
                "swap": ["改父女关系", "改深夜老面馆单空间"],
                "target_space": "深夜老面馆后厨与堂食隔断单空间",
                "core_prop": "旧账本（S0摊开记账 → S1合上塞进抽屉）",
                "hook_idea": "手机补光灯啪地亮起，父亲本能把烫红的手背藏到围裙下。",
            }
        ],
    },
}


class ReferenceBreakdownV2Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        init_project("demo", "全家福", platform="douyin-9x16", projects_root=self.projects)
        self.root = self.projects / "demo"
        self.video = "reference/原片样本.mp4"
        (self.root / self.video).write_bytes(b"fake-video-content")

    def test_parse_srt_and_dual_persistence_and_markdown_edit(self):
        cues = parse_srt_text(
            "1\n00:00:00,500 --> 00:00:02,800\n别回头看。\n\n2\n00:00:03,000 --> 00:00:06,200\n桌上的碗凉了。\n"
        )
        self.assertEqual(2, len(cues))
        self.assertEqual(0.5, cues[0]["start_sec"])
        self.assertEqual("桌上的碗凉了。", cues[1]["text"])

        saved = save_breakdown("demo", self.video, SAMPLE_BREAKDOWN_JSON, projects_root=self.projects, model="antigravity")
        paths = breakdown_paths(self.root, self.video)
        self.assertTrue(paths["json"].is_file())
        self.assertTrue(paths["md"].is_file())
        self.assertIn("## 1. 一句话片核与爆款诊断", saved["markdown"])
        self.assertIn("## 3. 逐镜拉片表（Shot-by-Shot）", saved["markdown"])
        self.assertIn("## 5. 改编蓝图（留骨架 vs 换血肉）", saved["markdown"])
        self.assertEqual(1, len(saved["breakdown"]["adaptation_blueprint"]["directions"]))

        # Reload and verify list_reference_breakdowns summary.
        loaded_json, loaded_md = load_breakdown(self.root, self.video)
        self.assertEqual(SAMPLE_BREAKDOWN_JSON["core_diagnosis"]["one_liner"], loaded_json["core_diagnosis"]["one_liner"])
        self.assertIn("DIR-01", json.dumps(loaded_json, ensure_ascii=False))
        self.assertIn("深夜老餐馆父女打烊账本", loaded_md)

        summaries = list_reference_breakdowns(self.root, [{"file": self.video, "name": "原片样本.mp4"}])
        self.assertTrue(summaries[self.video]["has_breakdown"])
        self.assertEqual(1, summaries[self.video]["direction_count"])

        # Manual Markdown edit persists cleanly.
        edited = save_breakdown_markdown("demo", self.video, "# 导演手动精修拉片\n关键反转在 12 秒。", projects_root=self.projects)
        self.assertIn("关键反转在 12 秒", edited["markdown"])
        self.assertIn("关键反转在 12 秒", paths["md"].read_text(encoding="utf-8"))

        # Cleanup removes all breakdown artifacts.
        cleanup_breakdown(self.root, self.video)
        self.assertFalse(paths["json"].is_file())
        self.assertFalse(paths["md"].is_file())

    def test_agent_handoff_mode_without_codex_and_live_reload_after_agent_save(self):
        with patch.object(analysis, "_bound_thread", return_value=None), patch.object(analysis, "_codex_cli", return_value=None):
            state = analysis.get_analysis("demo", self.video, self.projects)
            self.assertEqual("unavailable", state["status"])
            self.assertEqual("agent_handoff", state["execution_mode"])
            self.assertIn("save-breakdown", state["handoff_prompt"])

            # Once Antigravity / chat Agent saves a structured breakdown, get_analysis returns done immediately!
            save_breakdown("demo", self.video, SAMPLE_BREAKDOWN_JSON, projects_root=self.projects, model="antigravity")
            after = analysis.get_analysis("demo", self.video, self.projects)
            self.assertEqual("done", after["status"])
            self.assertIsNotNone(after["breakdown"])
            self.assertFalse(after["legacy_report"])

    def test_force_reanalysis_with_focus_and_transcript_persists_structured_files(self):
        thread = str(uuid.uuid4())
        pool = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(pool.shutdown, wait=True)

        def fake_frames(source, temp):
            sheet = temp / "sheet_01.jpg"
            sheet.write_bytes(b"\xff\xd8\xff\xd9")
            return [sheet], "原片 12 秒，证据说明"

        with (
            patch.dict(os.environ, {"CODEX_THREAD_ID": thread}),
            patch.object(analysis, "_codex_cli", return_value=Path("/trusted/codex")),
            patch.object(analysis, "read_chat_model", return_value="gpt-5-vision"),
            patch.object(analysis, "prepare_analysis_material", side_effect=fake_frames),
            patch.object(analysis, "analyze_images", return_value=json.dumps(SAMPLE_BREAKDOWN_JSON, ensure_ascii=False)) as mock_llm,
            patch.object(analysis, "WORKERS", new=pool),
        ):
            analysis.bind_current_chat(self.projects)
            res = analysis.request_analysis("demo", self.video, self.projects, focus_note="重点拆前3秒")
            self.assertEqual("queued", res["status"])
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                cur = analysis.get_analysis("demo", self.video, self.projects)
                if cur["status"] == "done":
                    break
                time.sleep(0.02)
            self.assertEqual("done", cur["status"])
            self.assertIsNotNone(cur["breakdown"])
            self.assertEqual("重点拆前3秒", cur["breakdown"]["focus_note"])
            self.assertEqual(1, mock_llm.call_count)

            # Re-analysis with force=True triggers a fresh run.
            res2 = analysis.request_analysis("demo", self.video, self.projects, force=True, focus_note="改看人物走位")
            self.assertEqual("queued", res2["status"])
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                cur2 = analysis.get_analysis("demo", self.video, self.projects)
                if cur2["status"] == "done" and cur2["breakdown"]["focus_note"] == "改看人物走位":
                    break
                time.sleep(0.02)
            self.assertEqual("改看人物走位", cur2["breakdown"]["focus_note"])
            self.assertEqual(2, mock_llm.call_count)

    def test_validate_requires_one_liner_and_aligns_shots_to_evidence(self):
        with self.assertRaises(ManifestError):
            validate_and_normalize_breakdown({"core_diagnosis": {}}, source_file=self.video)
        evidence = {
            "transcript_source": "user_srt",
            "shots": [
                {"shot_id": "S01", "start_sec": 0.0, "end_sec": 3.2, "duration_sec": 3.2, "frame_file": "reference/breakdown/x/frames/S01.jpg", "cue_text": "别回头"},
                {"shot_id": "S02", "start_sec": 3.2, "end_sec": 8.0, "duration_sec": 4.8, "frame_file": "reference/breakdown/x/frames/S02.jpg", "cue_text": ""},
            ],
            "editing_stats": {"shot_count": 2, "duration_sec": 8.0, "avg_shot_sec": 4.0, "fastest_shot_sec": 3.2, "longest_shot_sec": 4.8, "first_10s_shot_count": 2},
        }
        norm = validate_and_normalize_breakdown(
            {"core_diagnosis": {"one_liner": "测试片核"}, "shots": [{"shot_id": "S01", "shot_size": "特写", "visual_action": "捏紧扶手"}]},
            source_file=self.video,
            evidence=evidence,
        )
        self.assertEqual(2, len(norm["shots"]))
        self.assertEqual("reference/breakdown/x/frames/S01.jpg", norm["shots"][0]["frame_file"])
        self.assertIn("别回头", norm["shots"][0]["dialogue_or_caption"])
        self.assertIn("4.0", render_breakdown_markdown(norm))

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_real_ffmpeg_scene_cut_evidence_and_user_srt_alignment(self):
        ffmpeg = shutil.which("ffmpeg")
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            clip = td / "multi_scene.mp4"
            # Generate 2 visually distinct scenes concatenated with silent/tone audio.
            subprocess.run(
                [
                    ffmpeg, "-nostdin", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=red:s=320x240:d=3",
                    "-f", "lavfi", "-i", "testsrc2=s=320x240:d=4",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=5",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a][3:a]concat=n=2:v=0:a=1[a]",
                    "-map", "[v]", "-map", "[a]", "-c:v", "mpeg4", "-c:a", "aac", str(clip),
                ],
                check=True,
            )
            srt = "1\n00:00:00,200 --> 00:00:02,000\n红幕开场钩子\n\n2\n00:00:04,000 --> 00:00:06,000\n画面转折点\n"
            out_dir = td / "evidence_out"
            packed = prepare_reference_evidence(clip, out_dir, srt_text=srt, enable_local_asr=False)
            ev = packed["evidence"]
            self.assertGreaterEqual(len(ev["shots"]), 2)
            self.assertEqual("user_srt", ev["transcript_source"])
            self.assertTrue(ev["audio_rhythm"]["has_audio"])
            self.assertTrue((out_dir / "evidence.json").is_file())
            self.assertTrue(all(p.is_file() for p in packed["sheet_paths"]))
            joined_cues = " ".join(s.get("cue_text", "") for s in ev["shots"])
            self.assertIn("红幕开场钩子", joined_cues)

    def test_evidence_engine_scene_fallback_long_shot_and_silence_rhythm_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            clip = td / "synthetic.mp4"
            clip.write_bytes(b"fake-mp4")
            out_dir = td / "out"

            def fake_ffmpeg(binary, args, timeout=30, *, capture_stdout=False):
                joined = " ".join(args)
                if "-frames:v 1 -f null -" in joined:
                    return "", (
                        "Duration: 00:00:12.00, start: 0.000000\n"
                        "Stream #0:0: Video: h264, yuv420p, 1080x1920, 30 fps\n"
                        "Stream #0:1: Audio: aac, 44100 Hz, stereo\n"
                    )
                if "gt(scene,0.32)" in joined:
                    # Only 1 cut -> triggers adaptive retry at 0.18!
                    return "", "[Parsed_showinfo] pts_time:0.000\n"
                if "gt(scene,0.18)" in joined:
                    # Include a 0.2s micro-cut that must be filtered out, plus a 9s long shot.
                    return "", (
                        "[Parsed_showinfo] pts_time:0.000\n"
                        "[Parsed_showinfo] pts_time:0.200\n"
                        "[Parsed_showinfo] pts_time:2.500\n"
                        "[Parsed_showinfo] pts_time:10.500\n"
                    )
                if "silencedetect" in joined:
                    return "", (
                        "silence_start: 2.0\n"
                        "silence_end: 3.1 | silence_duration: 1.1\n"
                    )
                if "tile=2x3" in joined:
                    target_pattern = Path(args[-1])
                    (target_pattern.parent / "sheet_01.jpg").write_bytes(b"\xff\xd8sheet1\xff\xd9")
                    return "", ""
                # Single frame extraction
                Path(args[-1]).write_bytes(b"\xff\xd8frame\xff\xd9")
                return "", ""

            with (
                patch("engine.analysis_frames.shutil.which", return_value="/usr/bin/ffmpeg"),
                patch("engine.analysis_frames._ffmpeg", side_effect=fake_ffmpeg),
            ):
                packed = prepare_reference_evidence(
                    clip,
                    out_dir,
                    transcript_text="旁白：门帘后藏着他不想被看见的手。",
                    focus_note="关注长镜节奏",
                    enable_local_asr=False,
                )
            ev = packed["evidence"]
            self.assertEqual("scene-cut-sensitive", ev["cut_mode"])
            self.assertEqual(3, len(ev["shots"]))
            # Shot S02 spans 2.5s -> 10.5s (8.0s >= 6.0s), so it gets extra mid frame!
            self.assertEqual(8.0, ev["shots"][1]["duration_sec"])
            self.assertTrue(any(f["slot"] == "mid" for f in ev["shots"][1]["extra_frames"]))
            self.assertEqual("user_transcript", ev["transcript_source"])
            self.assertEqual(1, len(ev["audio_rhythm"]["silence_gaps"]))
            self.assertIn("关注长镜节奏", ev["evidence_prompt"])
            self.assertTrue((out_dir / "evidence.json").is_file())

