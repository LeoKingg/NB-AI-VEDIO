from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from engine.manifest import ManifestError, init_project
from engine.reference_breakdown import (
    breakdown_paths,
    build_agent_breakdown_handoff,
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

    def test_dual_persistence_and_markdown_edit(self):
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

    def test_agent_handoff_prompt_targets_save_breakdown_without_prepare_ref(self):
        prompt = build_agent_breakdown_handoff("demo", "全家福", self.video, None)
        self.assertIn("save-breakdown", prompt)
        self.assertIn("demo", prompt)
        self.assertIn(self.video, prompt)
        self.assertNotIn("prepare-ref", prompt)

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


if __name__ == "__main__":
    unittest.main()
