from __future__ import annotations

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import studio
from engine import script_workshop as ws
from engine.manifest import ManifestError, init_project, load_manifest, lock_script
from engine.reference_breakdown import load_breakdown, save_breakdown
from engine.reference_replica import create_replica, get_replica, replica_action
from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_JSON, SAMPLE_BREAKDOWN_V21_JSON


VALID_FULL_SCRIPT = """# 《深夜老面馆》拍摄定稿剧本包（`01_script_pack.md`）

## 1. 定调卡
- **一句话故事核（Logline）**：打烊前女儿连拍三条探店视频，父亲每次都主动退到油烟帘后。
- **目标平台与画幅**：`douyin-9x16`
- **单集预计时长与情绪基调**：65 秒 / 克制压抑转微释怀
- **全片固定风格句（逐字复用，严禁同义改写）**：`真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部配 2700K 暖钨丝灯。`
- **纯灰底资产风格句（不含环境光/夜景词，仅供角色与道具灰底卡）**：`真人实拍写实照片质感，35mm 彩色负片细颗粒，低饱和自然肤色。`

## 2. 人物、声线、独立单空间与核心道具预备单
### 人物与声线锚
| 实体 ID | 角色名 | 常态基准气质与生活化服化 | 固定声线锚点 | 参考干声路径 |
| :--- | :--- | :--- | :--- | :--- |
| `ACT-FATHER` | 老陈 | 55岁老面馆师傅，旧灰布衫 | 沙哑低缓、句尾轻停 | |
| `ACT-DAUGHTER` | 陈宁 | 24岁女儿，素色针织衫 | 清亮偏快、略带急切 | |

### 独立单空间拓扑
- **空间 ID (`SPC-SHOP`)**：深夜老面馆，前景木桌、中景塑料油烟帘、后景暖钨丝吊灯与灶台。

### 核心连戏道具与状态轴
| 道具 ID | 名称 | 状态 `S0` | 状态 `S1` |
| :--- | :--- | :--- | :--- |
| `PRP-LEDGER` | 旧账本 | 摊开压着红笔 | 合上推回柜台边缘 |

## 3. 分段拍摄剧本

### 第 01 幕：油烟帘后
- **黄金 3 秒钩子（视觉 + 听觉）**：手机补光灯啪地亮起，老陈本能把烫红的手背缩到油烟帘后。
- **节拍 1（起势）**：陈宁调整手机支架喊三二一，老陈往右半步避出画框。
- **节拍 2（转折）**：陈宁回放画面才看见门帘后露出的烫伤手腕，沉默一秒。
- **节拍 3（结尾收束）**：陈宁关掉补光灯，把镜头转向空桌，只拍老陈合上旧账本的背影，留白 2 秒。

## 4. [可选 · 入口 A] 参考视频改编对照与确认记录
- **原片与拆解报告路径及版本**：`reference/ref_family.mp4`
- **已确认的整体改编方向**：`DIR-01` 老面馆父女打烊账本
- **已确认的改编配置引用**：`reference_replica.json`
- **创作者确认状态**：创作者已确认
- **必要联动调整及待解决冲突**：无

| 原片节拍编号 / 秒位（可引用原片镜号） | 应继承的叙事功能与情绪机制 | 新片对应剧情事件、人物动机及表达 | 关键替换与联动调整（引用决策编号） |
| :--- | :--- | :--- | :--- |
| `B01 / 00:00–00:06` | 期待建立与即时落空 | 补光灯亮起，父亲退到油烟帘后避镜 | AD01 父女关系、AD02 旧账本、AD03 情绪释放 |
"""

VALID_OUTLINE_JSON = {
    "logline": "打烊前女儿连拍三条探店视频，父亲每次都主动退到油烟帘后。",
    "fixed_style_sentence": "真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部配 2700K 暖钨丝灯。",
    "asset_style_sentence": "真人实拍写实照片质感，35mm 彩色负片细颗粒，低饱和自然肤色。",
    "mood_and_anti_ai": "自然肌理、实景暖吊灯、无棚拍磨皮。",
    "actors": [
        {"id": "ACT-FATHER", "name": "老陈", "baseline_look": "旧灰布衫、布满细纹的手", "voice_anchor": "沙哑低缓", "motivation": "想帮女儿拍好视频又怕自己形象拖累她"},
        {"id": "ACT-DAUGHTER", "name": "陈宁", "baseline_look": "素色针织衫", "voice_anchor": "清亮急切", "motivation": "急于把老面馆做出流量证明自己"},
    ],
    "spaces": [{"id": "SPC-SHOP", "name": "深夜老面馆", "topology_and_lights": "前木桌中油烟帘后灶台暖灯"}],
    "props": [{"id": "PRP-LEDGER", "name": "旧账本", "s0": "摊开", "s1": "合上推回"}],
    "acts": [
        {
            "act_id": "01",
            "title": "油烟帘后",
            "hook_3s": "补光灯啪地亮起，烫红的手背缩回油烟帘后。",
            "beats": [{"beat_id": "B01", "phase": "起势", "summary": "三次排机位", "visual_subtext": "主动避镜", "dialogue_hint": "「爸你站过来点」"}],
            "ending": "关灯留白 2 秒。",
        }
    ],
    "adaptation_table": [{"ref_beat": "B01 / 00:00-00:06", "kept_skeleton": "期待落空与错位钩子", "adapted_plot": "补光灯与油烟帘", "decision_refs": ["AD01", "AD02"]}],
}

SAMPLE_SEMANTIC_REVIEW = {
    "overall_verdict": "pass",
    "summary": "九维剧作验收通过：情绪机制迁移准确、人物动机自洽、严格落地 AD01-AD03 配置。",
    "independent_context": False,
    "dimensions": [
        {"id": "opening_hook", "verdict": "pass", "evidence_refs": ["节拍1"], "analysis": "黄金3秒通过补光灯与烫红手背缩回油烟帘建立强异常。"},
        {"id": "mechanism_transfer", "verdict": "pass", "evidence_refs": ["B01", "B02"], "analysis": "完整迁移期待建立→落空→静音释放机制。"},
        {"id": "emotion_climax", "verdict": "pass", "evidence_refs": ["节拍2", "节拍3"], "analysis": "回放看见伤痕后沉默一秒再关灯，情绪自然递进。"},
        {"id": "character_motivation", "verdict": "pass", "evidence_refs": ["ACT-FATHER", "ACT-DAUGHTER"], "analysis": "父亲避镜与女儿急切均契合身份与动机。"},
        {"id": "plot_causality", "verdict": "pass", "evidence_refs": ["PRP-LEDGER"], "analysis": "旧账本状态变化与结尾关灯因果自洽。"},
        {"id": "original_expression", "verdict": "pass", "evidence_refs": ["第01幕"], "analysis": "老面馆父女故事具备独立情节与对白表达。"},
        {"id": "config_adherence", "verdict": "pass", "evidence_refs": ["AD01", "AD02", "AD03"], "analysis": "逐项落实已确认的父女关系与旧账本配置。"},
        {"id": "ai_producibility", "verdict": "pass", "evidence_refs": ["SPC-SHOP"], "analysis": "2人1单空间，AI制片可控成本低。"},
        {"id": "platform_fit", "verdict": "pass", "evidence_refs": ["65秒"], "analysis": "时长、对白密度与视觉潜台词适配抖音竖屏。"},
    ],
}


class ScriptWorkshopV2Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        init_project("noodle", "深夜老面馆", platform="douyin-9x16", projects_root=self.projects)
        self.root = self.projects / "noodle"
        self.ref_video = "reference/ref_family.mp4"
        (self.root / self.ref_video).write_bytes(b"video-bytes")
        save_breakdown("noodle", self.ref_video, SAMPLE_BREAKDOWN_V21_JSON, projects_root=self.projects, model="antigravity")

    def test_legacy_ready_job_remains_an_adoptable_draft(self):
        original = ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, projects_root=self.projects)
        path = self.root / "script_workshop/state.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        legacy = state.pop("pending_draft")
        legacy.update(kind="script", status="ready", job_id=legacy.pop("draft_id"))
        state["active_job"] = legacy
        path.write_text(json.dumps(state), encoding="utf-8")
        before = path.read_bytes()
        loaded = ws.get_workshop("noodle", self.projects)
        self.assertEqual(original["pending_draft"], loaded["pending_draft"])
        self.assertEqual(before, path.read_bytes())
        result = ws.workshop_action({"project": "noodle", "action": "accept_candidate", "job_id": legacy["job_id"]}, self.projects)
        self.assertIsNone(result["pending_draft"])
        self.assertEqual(legacy["content"], ws.read_workshop_script(self.root))

    def test_prefill_from_breakdown_populates_keep_swap_without_auto_generating(self):
        state = ws.workshop_action(
            {"project": "noodle", "action": "prefill_from_ref", "reference": self.ref_video, "direction_id": "DIR-01"},
            self.projects,
        )
        self.assertEqual(1, state["step"])
        self.assertEqual("adaptation", state["brief"]["mode"])
        self.assertEqual(self.ref_video, state["brief"]["reference_file"])
        self.assertTrue(state["brief"]["source_report_version"])
        self.assertIn("期待建立与落空", state["brief"]["keep_items"])
        self.assertIn("深夜老面馆", state["brief"]["swap_items"]["space"])
        self.assertIsNone(state["pending_draft"])

    def test_p0_hard_checks_prelock_boundary_and_p1_advisories(self):
        bad = ws.validate_script_pack("# 空壳剧本\n只有一句随笔。")
        self.assertFalse(bad["ok"])
        codes = {item["code"] for item in bad["p0"]}
        self.assertTrue({"MISSING_CAST", "MISSING_SPACE", "MISSING_SCRIPT_BEATS"}.issubset(codes))
        # G1-01: Formal style sentences moved to Gate 2; no longer P0 blockers pre-lock.
        self.assertNotIn("MISSING_FIXED_STYLE", codes)
        self.assertNotIn("MISSING_ASSET_STYLE", codes)
        self.assertIn("MISSING_MOOD_INTENT", {item["code"] for item in bad["p1"]})

        good = ws.validate_script_pack(VALID_FULL_SCRIPT, mode="adaptation")
        self.assertTrue(good["ok"], good["p0"])
        self.assertEqual(0, len(good["p1"]))

        # Pre-lock hard boundary: storyboard unit IDs and image/video generation prompts MUST fail P0!
        leaked_sb = VALID_FULL_SCRIPT + "\n### ACT01-S01-START\ncamera_move: dolly-in\n"
        sb_qa = ws.validate_script_pack(leaked_sb, mode="original")
        self.assertFalse(sb_qa["ok"])
        self.assertIn("PRELOCK_STORYBOARD_LEAK", {item["code"] for item in sb_qa["p0"]})

        leaked_prompt = VALID_FULL_SCRIPT + "\n生图提示词：特写老陈的双手，35mm。\n"
        pr_qa = ws.validate_script_pack(leaked_prompt, mode="original")
        self.assertFalse(pr_qa["ok"])
        self.assertIn("PRELOCK_PROMPT_LEAK", {item["code"] for item in pr_qa["p0"]})

        crowded = VALID_FULL_SCRIPT.replace(
            "`ACT-DAUGHTER`", "`ACT-DAUGHTER` / `ACT-A` / `ACT-B` / `ACT-C`"
        ).replace("`SPC-SHOP`", "`SPC-SHOP` / `SPC-2` / `SPC-3`")
        warn = ws.validate_script_pack(crowded, mode="original")
        self.assertTrue(warn["ok"])
        p1_codes = {item["code"] for item in warn["p1"]}
        self.assertIn("TOO_MANY_ACTORS", p1_codes)
        self.assertIn("TOO_MANY_SPACES", p1_codes)

    def test_entry_a_reskin_closed_loop_anti_bypass_staleness_and_semantic_review(self):
        # Step 1 (G1-S2): serial_drama / multi-act reskin adaptation enforces Step 2 Story Blueprint anti-bypass
        from engine.manifest import update_project_config
        update_project_config("noodle", genre_track="serial_drama", projects_root=self.projects)
        res = replica_action(
            {
                "project": "noodle",
                "action": "confirm",
                "reference": self.ref_video,
                "profile": "reskin",
                "selected_direction_id": "DIR-01",
                "decision_selections": {
                    "AD01": {"action": "option", "option_id": "OPT-1"},
                    "AD02": {"action": "option", "option_id": "OPT-1"},
                    "AD03": {"action": "option", "option_id": "OPT-1"},
                    "AD04": {"action": "option", "option_id": "OPT-1"},
                },
                "retained_functions": ["期待建立与落空", "静音停顿+物证状态变化"],
                "linkage_adjustments": ["同步将母亲围裙替换为老面馆父女旧账本"],
                "note": "保留克制不狗血的结尾",
            },
            self.projects,
        )
        self.assertEqual("confirmed", res["status"])
        self.assertEqual(2, res["next_step"])

        # Step 2 Anti-bypass: ALL backend entry points MUST block skipping Story Blueprint!
        with self.assertRaisesRegex(ManifestError, "故事蓝图"):
            ws.workshop_action({"project": "noodle", "action": "set_step", "step": 3}, self.projects)
        with self.assertRaisesRegex(ManifestError, "故事蓝图"):
            ws.workshop_action({"project": "noodle", "action": "generate_script"}, self.projects)
        with self.assertRaisesRegex(ManifestError, "故事蓝图"):
            ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, projects_root=self.projects)
        # Even writing 01_script_pack.md manually and calling lock_script directly MUST be blocked!
        (self.root / "01_script_pack.md").write_text(VALID_FULL_SCRIPT, encoding="utf-8")
        with self.assertRaisesRegex(ManifestError, "故事蓝图"):
            lock_script("noodle", self.projects)
        (self.root / "01_script_pack.md").write_text("", encoding="utf-8")

        # Save Step 2 outline -> STILL blocked until creator explicitly confirms outline!
        after_ol = ws.save_outline_direct("noodle", VALID_OUTLINE_JSON, projects_root=self.projects)
        self.assertFalse(after_ol["outline_confirmation"]["is_current"])
        with self.assertRaisesRegex(ManifestError, "故事蓝图"):
            ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, projects_root=self.projects)

        # Explicit creator confirmation of Step 2 outline unlocks Step 3 & preserves full config in handoff
        confirmed_ol = ws.workshop_action({"project": "noodle", "action": "confirm_outline"}, self.projects)
        self.assertTrue(confirmed_ol["outline_confirmation"]["is_current"])
        self.assertIn("AD01", confirmed_ol["handoff_prompts"]["script"])
        self.assertIn("期待建立与落空", confirmed_ol["handoff_prompts"]["script"])
        self.assertIn("保留克制不狗血的结尾", confirmed_ol["handoff_prompts"]["script"])
        self.assertIsNotNone(confirmed_ol["adaptation_config"])

        # Step 3: Draft with pre-lock storyboard leak is rejected even after outline confirmation
        with self.assertRaisesRegex(ManifestError, "锁本前严禁"):
            ws.save_script_draft_direct(
                "noodle",
                VALID_FULL_SCRIPT + "\n### ACT01-S01-START\n生图提示词：35mm\n",
                projects_root=self.projects,
            )

        # Clean Step 3 script passes P0 & publishes candidate
        drafted = ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, summary="二创初稿", projects_root=self.projects)
        self.assertTrue(drafted["pending_draft"]["draft_id"])
        self.assertTrue(drafted["candidate_validation"]["ok"])
        accepted = ws.workshop_action(
            {"project": "noodle", "action": "accept_candidate", "job_id": drafted["pending_draft"]["draft_id"]},
            self.projects,
        )
        self.assertFalse(accepted["staleness"]["has_stale"])

        # Step 3b: Save 9-dimension semantic review (advisory only; does NOT auto-lock)
        reviewed = ws.workshop_action(
            {"project": "noodle", "action": "save_semantic_review", "review": SAMPLE_SEMANTIC_REVIEW},
            self.projects,
        )
        self.assertEqual("pass", reviewed["semantic_review"]["overall_verdict"])
        self.assertFalse(reviewed["semantic_review"]["stale"])
        self.assertIn("不构成法律意义上的原创性认证", reviewed["semantic_review"]["disclaimer"])
        self.assertFalse(load_manifest("noodle", self.projects)["project"]["script_locked"])

        # Step 4: Upstream adaptation config edit triggers downstream staleness WITHOUT silently overwriting 01_script_pack.md!
        script_before_change = (self.root / "01_script_pack.md").read_text(encoding="utf-8")
        create_replica(
            "noodle",
            self.ref_video,
            profile="reskin",
            selected_direction_id="DIR-01",
            decision_selections={
                "AD01": {"action": "option", "option_id": "OPT-1"},
                "AD02": {"action": "custom", "custom_value": "掉漆搪瓷茶缸"},
                "AD03": {"action": "option", "option_id": "OPT-1"},
                "AD04": {"action": "option", "option_id": "OPT-1"},
            },
            confirm=True,
            projects_root=self.projects,
        )
        stale_ws = ws.get_workshop("noodle", self.projects)
        self.assertTrue(stale_ws["staleness"]["has_stale"])
        self.assertTrue(stale_ws["staleness"]["outline_stale"])
        self.assertTrue(stale_ws["staleness"]["script_stale"])
        self.assertFalse(stale_ws["outline_confirmation"]["is_current"])
        self.assertTrue(stale_ws["semantic_review"]["stale"])
        self.assertEqual(script_before_change, (self.root / "01_script_pack.md").read_text(encoding="utf-8"))
        # Lock is blocked until stale outline is re-confirmed!
        with self.assertRaisesRegex(ManifestError, "故事蓝图"):
            lock_script("noodle", self.projects)

        # Re-confirm outline -> lock succeeds!
        ws.confirm_outline_direct("noodle", projects_root=self.projects)
        locked = lock_script("noodle", self.projects)
        self.assertTrue(locked["project"]["script_locked"])

        # Updating breakdown report AFTER lock detects staleness but NEVER unlocks or overwrites locked script!
        bd, _ = load_breakdown(self.root, self.ref_video)
        bd["beats"][0]["plot_event"] = "锁本后修订的原片事实"
        save_breakdown("noodle", self.ref_video, bd, projects_root=self.projects, model="antigravity")
        after_lock_ws = ws.get_workshop("noodle", self.projects)
        self.assertTrue(after_lock_ws["script_locked"])
        self.assertTrue(after_lock_ws["staleness"]["locked_protected"])
        self.assertEqual(script_before_change, (self.root / "01_script_pack.md").read_text(encoding="utf-8"))

    def test_faithful_fast_track_and_cli_review_commands(self):
        # Faithful fast-track goes straight to Step 3 and locks without needing Step 2 outline
        replica_action(
            {"project": "noodle", "action": "generate", "reference": self.ref_video, "profile": "faithful", "note": "忠实复刻"},
            self.projects,
        )
        drafted = ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, accept=True, projects_root=self.projects)
        self.assertEqual(3, drafted["step"])

        # CLI save-script-review & save-linkage-review roundtrip
        review_file = self.root / "sem_review.json"
        review_file.write_text(json.dumps(SAMPLE_SEMANTIC_REVIEW, ensure_ascii=False), encoding="utf-8")
        linkage_file = self.root / "link_review.json"
        linkage_file.write_text(json.dumps({"status": "passed", "summary": "原味复刻自洽"}, ensure_ascii=False), encoding="utf-8")

        buf = io.StringIO()
        with patch("engine.storage.PROJECTS_ROOT", self.projects), redirect_stdout(buf):
            self.assertEqual(0, studio.main(["save-script-review", "noodle", "--json-file", str(review_file)]))
        self.assertEqual("pass", json.loads(buf.getvalue())["semantic_review"]["overall_verdict"])

        buf2 = io.StringIO()
        with patch("engine.storage.PROJECTS_ROOT", self.projects), redirect_stdout(buf2):
            self.assertEqual(0, studio.main(["save-linkage-review", "noodle", "--json-file", str(linkage_file)]))
        self.assertEqual("passed", json.loads(buf2.getvalue())["semantic_review"]["status"])

        locked = lock_script("noodle", self.projects)
        self.assertTrue(locked["project"]["script_locked"])

    def test_generated_history_can_be_read_and_edited_after_leaving_replica(self):
        first = ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, projects_root=self.projects)
        stored = ws.read_workshop_state(self.root, load_manifest("noodle", self.projects), ws.read_workshop_script(self.root))
        stored["pending_draft"]["source"] = "replica"
        ws.save_workshop_state(self.root, stored)

        def action(name, **kwargs):
            return ws.workshop_action({"project": "noodle", "action": name, **kwargs}, self.projects)

        left = action("save_brief", brief={"mode": "original"}, disable_replica=True)
        self.assertEqual(VALID_FULL_SCRIPT.strip(), left["saved_draft"]["content"].strip())
        base = ws.read_workshop_script(self.root)
        edited = action("save_candidate_edit", version_id=first["versions"][-1]["version_id"], content="改过的对白")
        self.assertEqual("改过的对白", edited["pending_draft"]["content"].strip())
        self.assertEqual(base, ws.read_workshop_script(self.root))
        with self.assertRaises(ManifestError):
            action("save_candidate_edit", version_id=first["versions"][-1]["version_id"], content="旧窗口")
        self.assertTrue(edited["candidate_validation"]["p0"])
        self.assertEqual(VALID_FULL_SCRIPT.strip(), action("read_version", version_id="v001")["content"].strip())
        updated = action("save_candidate_edit", job_id=edited["pending_draft"]["draft_id"], content=VALID_FULL_SCRIPT)
        action("accept_candidate", job_id=updated["pending_draft"]["draft_id"])
        self.assertEqual(VALID_FULL_SCRIPT.strip(), ws.read_workshop_script(self.root).strip())

    def test_reader_confirms_only_the_displayed_snapshot(self):
        def confirm(snapshot):
            return ws.workshop_action(
                {"project": "noodle", "action": "confirm_reader_version",
                 "key": snapshot["key"], "digest": snapshot["candidate"]["digest"]},
                self.projects,
            )

        first = ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, projects_root=self.projects)["reader"]
        new_text = VALID_FULL_SCRIPT.replace("沉默一秒", "收起了手机")
        second = ws.save_script_draft_direct("noodle", new_text, projects_root=self.projects)["reader"]
        self.assertTrue(confirm(first)["changed"])
        self.assertFalse(load_manifest("noodle", self.projects)["project"]["script_locked"])
        self.assertEqual("v002", confirm(second)["version"])
        final = ws.get_workshop("noodle", self.projects)
        self.assertTrue(final["script_locked"])
        self.assertEqual(second["candidate"], final["reader"]["formal"])
        self.assertIsNone(final["reader"]["candidate"])
        self.assertEqual(new_text.strip(), ws.read_workshop_script(self.root).strip())
        self.assertTrue(confirm(second)["changed"])

    def test_reference_routes_are_mutually_exclusive(self):
        for action in (
            {"action": "prefill_from_ref", "reference": self.ref_video},
            {"action": "save_brief", "brief": {"mode": "original"}, "disable_replica": True},
        ):
            with self.subTest(action=action["action"]):
                replica_action({"project": "noodle", "action": "save_config", "reference": self.ref_video}, self.projects)
                self.assertTrue(get_replica("noodle", self.projects)["enabled"])
                ws.workshop_action({"project": "noodle", **action}, self.projects)
                self.assertFalse(get_replica("noodle", self.projects)["enabled"])

    def test_lock_opens_script_until_an_append_step_is_chosen(self):
        ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, accept=True, projects_root=self.projects)
        ws.workshop_action({"project": "noodle", "action": "set_step", "step": 2}, self.projects)
        lock_script("noodle", self.projects)
        self.assertEqual(3, ws.get_workshop("noodle", self.projects)["step"])
        ws.workshop_action({"project": "noodle", "action": "set_step", "step": 1}, self.projects)
        self.assertEqual(1, ws.get_workshop("noodle", self.projects)["step"])

    def test_three_step_handoff_accept_diff_and_restore(self):
        # Step 1 -> handoff for outline generation (Entry B original mode unaffected).
        handoff_outline = ws.workshop_action(
            {"project": "noodle", "action": "generate_outline", "brief": {"mode": "original", "premise": "父女老面馆"}},
            self.projects,
        )
        self.assertTrue(handoff_outline["needs_agent_handoff"])

        # Step 2 -> save outline via dialog AI / workshop action.
        cur = ws.workshop_action(
            {"project": "noodle", "action": "save_outline", "outline": VALID_OUTLINE_JSON},
            self.projects,
        )
        self.assertEqual(2, cur["step"])
        self.assertEqual("老陈", cur["outline"]["actors"][0]["name"])

        # Step 2 -> handoff for full script generation.
        handoff_script = ws.workshop_action({"project": "noodle", "action": "generate_script"}, self.projects)
        self.assertTrue(handoff_script["needs_agent_handoff"])

        # Step 3 -> dialog AI submits candidate draft, director reviews diff and accepts.
        drafted = ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, summary="初稿", projects_root=self.projects)
        self.assertTrue(drafted["pending_draft"]["draft_id"])
        self.assertTrue(drafted["candidate_validation"]["ok"])
        self.assertTrue(len(drafted["candidate_diff"]) > 0)

        accepted = ws.workshop_action(
            {"project": "noodle", "action": "accept_candidate", "job_id": drafted["pending_draft"]["draft_id"]},
            self.projects,
        )
        self.assertIsNone(accepted["pending_draft"])
        self.assertIn("油烟帘后", (self.root / "01_script_pack.md").read_text(encoding="utf-8"))

        # Request scoped revision handoff, then submit revised draft and accept.
        handoff_rev = ws.workshop_action(
            {"project": "noodle", "action": "revise_script", "scope": "act:01", "feedback": "改成创可贴食指"},
            self.projects,
        )
        self.assertTrue(handoff_rev["needs_agent_handoff"])

        revised_text = VALID_FULL_SCRIPT.replace("烫红的手背", "贴着创可贴的食指")
        drafted2 = ws.save_script_draft_direct("noodle", revised_text, summary="改创可贴食指", scope="act:01", projects_root=self.projects)
        ws.workshop_action(
            {"project": "noodle", "action": "accept_candidate", "job_id": drafted2["pending_draft"]["draft_id"]},
            self.projects,
        )
        self.assertIn("贴着创可贴的食指", (self.root / "01_script_pack.md").read_text(encoding="utf-8"))

        # Diff and restore previous version.
        versions = ws.get_workshop("noodle", self.projects)["versions"]
        self.assertGreaterEqual(len(versions), 2)
        diff_res = ws.workshop_action(
            {"project": "noodle", "action": "diff_versions", "left_version": versions[0]["version_id"], "right_version": "current"},
            self.projects,
        )
        self.assertTrue(any(row["kind"] == "add" for row in diff_res["diff"]))
        ws.workshop_action({"project": "noodle", "action": "restore_version", "version_id": versions[0]["version_id"]}, self.projects)
        self.assertIn("烫红的手背", (self.root / "01_script_pack.md").read_text(encoding="utf-8"))

    def test_locked_script_protects_prior_acts_and_allows_rolling_append_act02(self):
        ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, accept=True, projects_root=self.projects)
        locked = lock_script("noodle", self.projects)
        self.assertTrue(locked["project"]["script_locked"])

        # After lock, workshop switches to append_act for act 02 and forbids restoring old versions.
        state = ws.get_workshop("noodle", self.projects)
        self.assertEqual("append_act", state["brief"]["mode"])
        self.assertEqual("02", state["next_act_id"])
        with self.assertRaisesRegex(ManifestError, "锁本"):
            ws.workshop_action({"project": "noodle", "action": "restore_version", "version_id": "v001"}, self.projects)

        # Appending act 02 without 4D handoff card fails P0!
        with self.assertRaisesRegex(ManifestError, "跨幕 4 维交接卡"):
            ws.save_script_draft_direct(
                "noodle",
                "### 第 02 幕：打烊之后\n- **节拍 1**：两人收拾桌子。",
                append_act="02",
                accept=True,
                projects_root=self.projects,
            )

        # Appending act 02 WITH 4D handoff card succeeds and preserves locked act 01 verbatim!
        act02_chunk = (
            "## 5. 跨幕 4 维交接卡（第 01 幕 → 第 02 幕）\n"
            "| 交接维度 | 上一幕末镜终态 | 本幕首镜承接 |\n"
            "| :--- | :--- | :--- |\n"
            "| 1. 妆容与生理余韵 | 额角薄汗、手背微红 | 保持原状 |\n"
            "| 2. 情绪与声线弧 | 沉默压抑 | 轻吐一口气转平静 |\n"
            "| 3. 站坐位与视线朝向 | 柜台内外对望 | 延续站位 |\n"
            "| 4. 空间与道具状态 | `PRP-LEDGER` 处于 `S1` 合上 | 保持 `S1` |\n\n"
            "### 第 02 幕：打烊之后\n"
            "- **黄金 3 秒钩子（视觉 + 听觉）**：拉闸断电瞬间，旧账本夹层滑出一张旧合影。\n"
            "- **节拍 1（起势）**：陈宁捡起照片，老陈没有抬头。\n"
        )
        res = ws.save_script_draft_direct("noodle", act02_chunk, append_act="02", accept=True, projects_root=self.projects)
        self.assertTrue(res["script_locked"])
        final_text = (self.root / "01_script_pack.md").read_text(encoding="utf-8")
        self.assertTrue(final_text.startswith(VALID_FULL_SCRIPT.rstrip()))
        self.assertIn("### 第 02 幕：打烊之后", final_text)
        self.assertEqual("03", ws.get_workshop("noodle", self.projects)["next_act_id"])
        self.assertTrue(load_manifest("noodle", self.projects)["project"]["script_locked"])


if __name__ == "__main__":
    unittest.main()
