from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from engine import script_workshop as ws
from engine.manifest import ManifestError, init_project, load_manifest, lock_script
from engine.reference_breakdown import save_breakdown
from engine.reference_replica import get_replica, replica_action
from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_JSON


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

## 4. 参考视频改编对照简表
| 原片节拍 / 秒位 | 原片景别与节奏骨架（保留） | 本片设定与动作替换（改编） |
| :--- | :--- | :--- |
| `00:00–00:04` | 3秒倒计时错位构图钩子 | 补光灯亮起，父亲退到油烟帘后 |
"""

VALID_OUTLINE_JSON = {
    "logline": "打烊前女儿连拍三条探店视频，父亲每次都主动退到油烟帘后。",
    "fixed_style_sentence": "真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部配 2700K 暖钨丝灯。",
    "asset_style_sentence": "真人实拍写实照片质感，35mm 彩色负片细颗粒，低饱和自然肤色。",
    "mood_and_anti_ai": "自然肌理、实景暖吊灯、无棚拍磨皮。",
    "actors": [
        {"id": "ACT-FATHER", "name": "老陈", "baseline_look": "旧灰布衫、布满细纹的手", "voice_anchor": "沙哑低缓"},
        {"id": "ACT-DAUGHTER", "name": "陈宁", "baseline_look": "素色针织衫", "voice_anchor": "清亮急切"},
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
    "adaptation_table": [{"ref_beat": "00:00-00:04", "kept_skeleton": "3秒错位钩子", "adapted_plot": "补光灯与油烟帘"}],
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
        save_breakdown("noodle", self.ref_video, SAMPLE_BREAKDOWN_JSON, projects_root=self.projects, model="antigravity")

    def test_prefill_from_breakdown_populates_keep_swap_without_auto_generating(self):
        with patch.object(ws, "generate_text") as gen:
            state = ws.workshop_action(
                {"project": "noodle", "action": "prefill_from_ref", "reference": self.ref_video, "direction_id": "DIR-01"},
                self.projects,
            )
            gen.assert_not_called()
        self.assertEqual(1, state["step"])
        self.assertEqual("adaptation", state["brief"]["mode"])
        self.assertEqual(self.ref_video, state["brief"]["reference_file"])
        self.assertIn("3秒构图错位钩子", state["brief"]["keep_items"])
        self.assertIn("深夜老面馆", state["brief"]["swap_items"]["space"])

    def test_p0_hard_checks_and_p1_advisories(self):
        bad = ws.validate_script_pack("# 空壳剧本\n只有一句随笔。")
        self.assertFalse(bad["ok"])
        codes = {item["code"] for item in bad["p0"]}
        self.assertTrue({"MISSING_FIXED_STYLE", "MISSING_ASSET_STYLE", "MISSING_CAST", "MISSING_SPACE", "MISSING_SCRIPT_BEATS"}.issubset(codes))

        good = ws.validate_script_pack(VALID_FULL_SCRIPT, mode="adaptation")
        self.assertTrue(good["ok"], good["p0"])
        self.assertEqual(0, len(good["p1"]))

        crowded = VALID_FULL_SCRIPT.replace(
            "`ACT-DAUGHTER`", "`ACT-DAUGHTER` / `ACT-A` / `ACT-B` / `ACT-C`"
        ).replace("`SPC-SHOP`", "`SPC-SHOP` / `SPC-2` / `SPC-3`")
        warn = ws.validate_script_pack(crowded, mode="original")
        self.assertTrue(warn["ok"])
        p1_codes = {item["code"] for item in warn["p1"]}
        self.assertIn("TOO_MANY_ACTORS", p1_codes)
        self.assertIn("TOO_MANY_SPACES", p1_codes)

    def test_generated_history_can_be_read_and_edited_after_leaving_replica(self):
        first = ws.save_script_draft_direct("noodle", VALID_FULL_SCRIPT, projects_root=self.projects)
        stored = ws._read_state(self.root, load_manifest("noodle", self.projects), ws._read_script(self.root))
        stored["active_job"]["source"] = "replica"
        ws._save_state(self.root, stored)
        def action(name, **kwargs):
            return ws.workshop_action({"project": "noodle", "action": name, **kwargs}, self.projects)
        left = action("save_brief", brief={"mode": "original"}, disable_replica=True)
        self.assertEqual(VALID_FULL_SCRIPT.strip(), left["saved_draft"]["content"].strip())
        base = ws._read_script(self.root)
        edited = action("save_candidate_edit", version_id=first["versions"][-1]["version_id"], content="改过的对白")
        self.assertEqual("改过的对白", edited["active_job"]["content"].strip())
        self.assertEqual(base, ws._read_script(self.root))
        with self.assertRaises(ManifestError):
            action("save_candidate_edit", version_id=first["versions"][-1]["version_id"], content="旧窗口")
        self.assertTrue(edited["candidate_validation"]["p0"])
        self.assertEqual(VALID_FULL_SCRIPT.strip(), action("read_version", version_id="v001")["content"].strip())
        updated = action("save_candidate_edit", job_id=edited["active_job"]["job_id"], content=VALID_FULL_SCRIPT)
        action("accept_candidate", job_id=updated["active_job"]["job_id"])
        self.assertEqual(VALID_FULL_SCRIPT.strip(), ws._read_script(self.root).strip())

    def test_reader_confirms_only_the_displayed_snapshot(self):
        def confirm(snapshot):
            return ws.workshop_action({"project": "noodle", "action": "confirm_reader_version",
                                       "key": snapshot["key"], "digest": snapshot["candidate"]["digest"]}, self.projects)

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
        self.assertEqual(new_text.strip(), ws._read_script(self.root).strip())
        self.assertTrue(confirm(second)["changed"])

    def test_reference_routes_are_mutually_exclusive(self):
        for action in ({"action": "prefill_from_ref", "reference": self.ref_video},
                       {"action": "save_brief", "brief": {"mode": "original"}, "disable_replica": True}):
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

    def test_three_step_codex_flow_scoped_revision_diff_and_restore(self):
        thread = str(uuid.uuid4())
        pool = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(pool.shutdown, wait=True)

        with (
            patch.dict(os.environ, {"CODEX_THREAD_ID": thread}),
            patch.object(ws, "_bound_thread", return_value=thread),
            patch.object(ws, "_codex_cli", return_value=Path("/trusted/codex")),
            patch.object(ws, "read_chat_model", return_value="gpt-5"),
            patch.object(ws, "WORKERS", new=pool),
        ):
            # Step 2: generate outline.
            with patch.object(ws, "generate_text", return_value=json.dumps(VALID_OUTLINE_JSON, ensure_ascii=False)):
                ws.workshop_action(
                    {"project": "noodle", "action": "generate_outline", "brief": {"mode": "original", "premise": "父女老面馆"}},
                    self.projects,
                )
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    cur = ws.get_workshop("noodle", self.projects)
                    if cur["active_job"]["status"] != "running":
                        break
                    time.sleep(0.02)
            self.assertEqual(2, cur["step"])
            self.assertEqual("老陈", cur["outline"]["actors"][0]["name"])

            # Step 3: generate full script and accept.
            with patch.object(ws, "generate_text", return_value=VALID_FULL_SCRIPT):
                ws.workshop_action({"project": "noodle", "action": "generate_script"}, self.projects)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    cur = ws.get_workshop("noodle", self.projects)
                    if cur["active_job"]["status"] != "running":
                        break
                    time.sleep(0.02)
            self.assertEqual("ready", cur["active_job"]["status"])
            self.assertTrue(cur["candidate_validation"]["ok"])
            self.assertTrue(len(cur["candidate_diff"]) > 0)

            accepted = ws.workshop_action(
                {"project": "noodle", "action": "accept_candidate", "job_id": cur["active_job"]["job_id"]},
                self.projects,
            )
            self.assertEqual("accepted", accepted["active_job"]["status"])
            self.assertIn("油烟帘后", (self.root / "01_script_pack.md").read_text(encoding="utf-8"))

            # Scoped local revision: ONLY modify act:01 while preserving Chapter 1 & Chapter 2 & Chapter 4 verbatim!
            revised_act01 = (
                "### 第 01 幕：油烟帘后\n"
                "- **黄金 3 秒钩子（视觉 + 听觉）**：手机补光灯啪地亮起，老陈迅速把贴着创可贴的食指藏到油烟帘后。\n"
                "- **节拍 1（起势）**：陈宁喊三二一，老陈往右半步退出取景框。\n"
                "- **节拍 2（结尾收束）**：陈宁关掉灯，静默 2 秒。\n"
            )
            with patch.object(ws, "generate_text", return_value=revised_act01):
                ws.workshop_action(
                    {"project": "noodle", "action": "revise_script", "scope": "act:01", "feedback": "改成创可贴食指"},
                    self.projects,
                )
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    cur = ws.get_workshop("noodle", self.projects)
                    if cur["active_job"]["status"] != "running":
                        break
                    time.sleep(0.02)
            self.assertEqual("ready", cur["active_job"]["status"])
            cand = cur["active_job"]["content"]
            self.assertIn("贴着创可贴的食指", cand)
            self.assertIn("## 2. 人物、声线、独立单空间与核心道具预备单", cand)
            self.assertIn("## 4. 参考视频改编对照简表", cand)

            ws.workshop_action({"project": "noodle", "action": "accept_candidate", "job_id": cur["active_job"]["job_id"]}, self.projects)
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
