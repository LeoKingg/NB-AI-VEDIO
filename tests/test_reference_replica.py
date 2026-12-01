from __future__ import annotations

import copy
import io
import json
import tempfile
import threading
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import studio
from engine.manifest import ManifestError, init_project, load_manifest
from engine.reference_breakdown import load_breakdown, save_breakdown
from engine.reference_replica import (
    apply_direction_to_selections,
    build_replica_author_prompt,
    create_replica,
    get_replica,
    replica_action,
    replica_prompt_context,
    save_linkage_review,
)
from engine.script_workshop import get_workshop
from engine.server import make_server
from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_JSON, SAMPLE_BREAKDOWN_V21_JSON


class ReferenceReplicaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        init_project("rep", "原片复刻测试", platform="douyin-9x16", projects_root=self.projects)
        self.root = self.projects / "rep"
        self.ref_video = "reference/orig.mp4"
        (self.root / self.ref_video).write_bytes(b"fake-video")
        bd_payload = copy.deepcopy(SAMPLE_BREAKDOWN_V21_JSON)
        bd_payload["shots"][0]["frame_file"] = "reference/breakdown/fake/frames/S01.jpg"
        bd_payload["shots"][1]["frame_file"] = "reference/breakdown/fake/frames/S02.jpg"
        (self.root / "reference/breakdown/fake/frames").mkdir(parents=True, exist_ok=True)
        (self.root / "reference/breakdown/fake/frames/S01.jpg").write_bytes(b"\xff\xd8ref1\xff\xd9")
        (self.root / "reference/breakdown/fake/frames/S02.jpg").write_bytes(b"\xff\xd8ref2\xff\xd9")
        save_breakdown("rep", self.ref_video, bd_payload, projects_root=self.projects, model="antigravity")

    def test_create_replica_saves_intent_without_mechanical_placeholder_dump(self):
        original_script = (self.root / "01_script_pack.md").read_text(encoding="utf-8")
        res = create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            note="保留原片压抑后爆发的呼吸感，但主角换成老修表匠父女",
            overrides={
                "actor_swap": "老修表匠、女儿",
                "space_swap": "老巷修表铺",
                "dialogue_policy": "rewrite_same_beat",
                "custom_sound_direction": "强化钟表滴答声作为情绪节拍器",
            },
            selected_direction_id="DIR-02",
            decision_selections={"AD01": {"action": "option", "option_id": "OPT-2"}},
            projects_root=self.projects,
        )
        self.assertEqual("configured", res["status"])
        self.assertFalse(res["replica"]["creator_confirmed"])
        self.assertTrue(res["replica"]["enabled"])
        self.assertTrue(res["replica"]["organic_grouping"])
        self.assertEqual("保留原片压抑后爆发的呼吸感，但主角换成老修表匠父女", res["replica"]["note"])
        # Custom override keys MUST survive _normalize_overrides
        self.assertEqual("强化钟表滴答声作为情绪节拍器", res["replica"]["overrides"]["custom_sound_direction"])
        # Must NOT overwrite 01_script_pack.md with robotic '核心角色1' template text!
        self.assertEqual(original_script, (self.root / "01_script_pack.md").read_text(encoding="utf-8"))
        self.assertNotIn("核心角色1", original_script)
        self.assertIn("老修表匠父女", res["handoff_prompt"])
        self.assertIn("Step 2", res["handoff_prompt"])

        # Reskin author prompt targets Step 2 Story Blueprint with full V2.1 text-only data & ZERO image paths
        bd, _ = load_breakdown(self.root, self.ref_video)
        prompt = build_replica_author_prompt(
            load_manifest("rep", self.projects)["project"],
            {"name": "抖音竖屏", "aspect_ratio": "9:16"},
            bd,
            res["replica"],
        )
        self.assertIn("Step 2《结构化故事蓝图》", prompt)
        self.assertIn("老修表匠父女", prompt)
        self.assertIn("story_elements", prompt)
        self.assertIn("decision_menu", prompt)
        self.assertNotIn("frames/S01.jpg", prompt)

        # Faithful author prompt keeps direct screenplay fast-track & anti-mechanical instructions
        faithful_res = create_replica("rep", self.ref_video, profile="faithful", note="忠实原片情绪", projects_root=self.projects)
        faithful_prompt = build_replica_author_prompt(
            load_manifest("rep", self.projects)["project"],
            {"name": "抖音竖屏", "aspect_ratio": "9:16"},
            bd,
            faithful_res["replica"],
        )
        self.assertIn("绝不机械照搬 30 个碎切流水账", faithful_prompt)
        self.assertIn("原味高保真复刻", faithful_prompt)
        self.assertNotIn("frames/S01.jpg", faithful_prompt)

    def test_pure_text_guardrail_strips_reference_frames_and_preserves_v21_shot_fields(self):
        create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            note="换修表铺",
            overrides={"actor_swap": "修表匠"},
            selected_direction_id="DIR-02",
            decision_selections={
                "AD01": {"action": "option", "option_id": "OPT-2"},
                "AD02": {"action": "custom", "custom_value": "掉漆机械秒表"},
                "AD04": {"action": "delete"},
            },
            retained_functions=["期待建立与落空"],
            dropped_functions=[],
            linkage_adjustments=["同步把对白中的生日祝福改为周年店庆"],
            confirm=True,
            projects_root=self.projects,
        )
        ctx = replica_prompt_context(self.root)
        self.assertTrue(ctx["pure_text_only"])
        self.assertTrue(ctx["organic_grouping"])
        self.assertTrue(ctx["creator_confirmed"])
        self.assertTrue(ctx["is_confirmed_current"])
        self.assertEqual("DIR-02", ctx["selected_direction_id"])
        self.assertEqual("掉漆机械秒表", ctx["decision_selections"]["AD02"]["custom_value"])
        self.assertEqual("delete", ctx["decision_selections"]["AD04"]["action"])
        self.assertEqual(["期待建立与落空"], ctx["retained_functions"])
        self.assertEqual(2, ctx["reference_shot_count"])
        for shot in ctx["reference_shots"]:
            self.assertNotIn("frame_file", shot)
            self.assertIn("expression_micro_acting", shot)
            self.assertIn("sound_evidence_source", shot)

    def test_direction_apply_protects_custom_and_data_isolation(self):
        bd_before, _ = load_breakdown(self.root, self.ref_video)
        bd_snapshot = json.dumps(bd_before, ensure_ascii=False, sort_keys=True)

        # Creator enters custom choice for AD02, then applies DIR-01 without overwrite_custom
        existing_sel = {
            "AD01": {"action": "option", "option_id": "OPT-2"},
            "AD02": {"action": "custom", "custom_value": "手写菜谱本"},
        }
        applied = apply_direction_to_selections(bd_before, "DIR-01", existing_sel, overwrite_custom=False)
        self.assertEqual(["AD02"], applied["preserved_custom_ids"])
        self.assertEqual("OPT-1", applied["decision_selections"]["AD01"]["option_id"])
        self.assertEqual("custom", applied["decision_selections"]["AD02"]["action"])
        self.assertEqual("手写菜谱本", applied["decision_selections"]["AD02"]["custom_value"])
        # Unselected AD03 stays explicitly unconfirmed (AI recommendation is never auto-confirmed!)
        self.assertEqual("unconfirmed", applied["decision_selections"]["AD03"]["action"])

        # Saving adaptation config MUST NOT mutate original breakdown JSON (strict data isolation)
        create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            selected_direction_id="DIR-01",
            decision_selections=applied["decision_selections"],
            confirm=True,
            projects_root=self.projects,
        )
        bd_after, _ = load_breakdown(self.root, self.ref_video)
        self.assertEqual(bd_snapshot, json.dumps(bd_after, ensure_ascii=False, sort_keys=True))

    def test_linkage_checks_confirmation_invalidation_and_semantic_review(self):
        # 1. Changing upstream AD01 while leaving dependent AD02 unconfirmed raises mechanical linkage warning
        saved = create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            selected_direction_id="DIR-01",
            decision_selections={"AD01": {"action": "option", "option_id": "OPT-1"}},
            confirm=False,
            projects_root=self.projects,
        )
        warn_codes = {w["code"] for w in saved["replica"]["linkage_check"]["mechanical"]["warnings"]}
        self.assertIn("LINKAGE_DEPENDENCY_UNCONFIRMED", warn_codes)
        self.assertFalse(saved["replica"]["creator_confirmed"])

        # 2. Hard structural conflicts (empty custom or deleting non-deletable AD02) block confirm=True
        with self.assertRaisesRegex(ManifestError, "硬性冲突"):
            create_replica(
                "rep",
                self.ref_video,
                profile="reskin",
                decision_selections={"AD02": {"action": "delete"}},
                confirm=True,
                projects_root=self.projects,
            )

        # 3. Confirm valid config, then attach 9-dim AI semantic linkage review without touching creator choices
        confirmed = create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            selected_direction_id="DIR-01",
            decision_selections={
                "AD01": {"action": "option", "option_id": "OPT-1"},
                "AD02": {"action": "option", "option_id": "OPT-1"},
                "AD03": {"action": "option", "option_id": "OPT-1"},
                "AD04": {"action": "keep"},
            },
            retained_functions=["期待建立与落空", "静音停顿+物证状态变化"],
            linkage_adjustments=["将原片围裙替换为老面馆旧账本并改写对白口吻"],
            confirm=True,
            projects_root=self.projects,
        )
        self.assertTrue(confirmed["replica"]["is_confirmed_current"])

        reviewed = save_linkage_review(
            "rep",
            {
                "status": "conflicts_found",
                "summary": "整体自洽，但 AD04 保留碎花围裙与新老面馆父女职业反差。",
                "independent_context": False,
                "dimensions": [
                    {"id": "identity_relation_consistency", "verdict": "pass", "analysis": "父女关系与老面馆设定一致", "refs": ["AD01", "EL01"]},
                    {"id": "core_prop_function", "verdict": "pass", "analysis": "旧账本合上推回有效承接原片情绪释放", "refs": ["AD02", "B02"]},
                ],
                "conflicts": [
                    {
                        "decision_id": "AD04",
                        "linked_elements": ["EL05"],
                        "affected_beats": ["B01"],
                        "dimension": "identity_relation_consistency",
                        "issue": "保留碎花居家围裙与老面馆男厨师身份不符",
                        "minimal_fix": "建议将 AD04 切换为 OPT-1（深灰布面工服）",
                    }
                ],
            },
            projects_root=self.projects,
        )
        sem = reviewed["semantic_review"]
        self.assertEqual("conflicts_found", sem["status"])
        self.assertFalse(sem["stale"])
        self.assertEqual("AD04", sem["conflicts"][0]["decision_id"])
        # Creator's AD04='keep' MUST NOT be overwritten by AI review!
        self.assertEqual("keep", reviewed["replica"]["decision_selections"]["AD04"]["action"])

        # 4. Modifying config after review invalidates prior confirmation AND marks semantic review stale
        edited = create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            selected_direction_id="DIR-01",
            decision_selections={
                "AD01": {"action": "option", "option_id": "OPT-1"},
                "AD02": {"action": "option", "option_id": "OPT-1"},
                "AD03": {"action": "option", "option_id": "OPT-1"},
                "AD04": {"action": "option", "option_id": "OPT-1"},
            },
            confirm=False,
            projects_root=self.projects,
        )
        self.assertFalse(edited["replica"]["is_confirmed_current"])
        self.assertTrue(edited["replica"]["linkage_check"]["semantic_review"]["stale"])

        # 5. Updating underlying breakdown report flags is_report_stale=True on existing replica config
        confirmed2 = create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            selected_direction_id="DIR-01",
            decision_selections=edited["replica"]["decision_selections"],
            confirm=True,
            projects_root=self.projects,
        )
        self.assertTrue(confirmed2["replica"]["is_confirmed_current"])
        bd_now, _ = load_breakdown(self.root, self.ref_video)
        bd_now["beats"][0]["plot_event"] = "更新后的原片剧情事实"
        save_breakdown("rep", self.ref_video, bd_now, projects_root=self.projects, model="antigravity")
        reloaded = get_replica("rep", self.projects)
        self.assertTrue(reloaded["is_report_stale"])
        self.assertFalse(reloaded["is_confirmed_current"])

    def test_route_split_faithful_step3_vs_reskin_step2(self):
        # Reskin without explicit confirm MUST be rejected on generate
        with self.assertRaisesRegex(ManifestError, "显式确认"):
            replica_action(
                {"project": "rep", "action": "generate", "reference": self.ref_video, "profile": "reskin", "selected_direction_id": "DIR-01"},
                self.projects,
            )

        # Reskin with confirm=True MUST enter Step 2 Story Blueprint & adaptation mode (NEVER Step 3!)
        reskin_out = replica_action(
            {
                "project": "rep",
                "action": "generate",
                "reference": self.ref_video,
                "profile": "reskin",
                "selected_direction_id": "DIR-01",
                "decision_selections": {
                    "AD01": {"action": "option", "option_id": "OPT-1"},
                    "AD02": {"action": "option", "option_id": "OPT-1"},
                },
                "confirm": True,
            },
            self.projects,
        )
        self.assertEqual(2, reskin_out["next_step"])
        ws_after_reskin = get_workshop("rep", self.projects)
        self.assertEqual(2, ws_after_reskin["step"])
        self.assertEqual("adaptation", ws_after_reskin["brief"]["mode"])
        self.assertTrue(ws_after_reskin["requires_blueprint_gate"])

        # Faithful keeps fast-track directly to Step 3
        faithful_out = replica_action(
            {"project": "rep", "action": "generate", "reference": self.ref_video, "profile": "faithful", "note": "保留原片结构"},
            self.projects,
        )
        self.assertEqual(3, faithful_out["next_step"])
        ws_after_faithful = get_workshop("rep", self.projects)
        self.assertEqual(3, ws_after_faithful["step"])
        self.assertFalse(ws_after_faithful["requires_blueprint_gate"])

    def test_cli_http_handoff_disable_and_cleanup(self):
        buf = io.StringIO()
        with patch("engine.manifest.PROJECTS_ROOT", self.projects), redirect_stdout(buf):
            code = studio.main(["init-replica", "rep", self.ref_video, "--profile", "faithful", "--note", "把结尾写得更安静", "--confirm"])
        self.assertEqual(0, code)
        out = json.loads(buf.getvalue())
        self.assertTrue(out["replica"]["enabled"])
        self.assertTrue(out["replica"]["creator_confirmed"])
        self.assertEqual("把结尾写得更安静", out["replica"]["note"])

        buf2 = io.StringIO()
        with patch("engine.manifest.PROJECTS_ROOT", self.projects), redirect_stdout(buf2):
            code2 = studio.main(["replica-status", "rep"])
        self.assertEqual(0, code2)
        self.assertEqual(2, len(json.loads(buf2.getvalue())["shot_map"]))

        # generate action always returns clean dialog-AI handoff prompt without dumping template text.
        handed = replica_action(
            {"project": "rep", "action": "generate", "reference": self.ref_video, "note": "加强人物潜台词"},
            self.projects,
        )
        self.assertEqual("handoff", handed["status"])
        self.assertTrue(handed["needs_agent_handoff"])
        self.assertIn("加强人物潜台词", handed["handoff_prompt"])

        server = make_server("rep", "127.0.0.1", 0, projects_root=self.projects)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"

        with opener.open(f"{base}/api/state?project=rep") as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(st["reference_replica"]["enabled"])

        req = urllib.request.Request(
            f"{base}/api/reference-replica",
            data=json.dumps({"project": "rep", "action": "disable"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req) as resp:
            disabled = json.loads(resp.read().decode("utf-8"))
        self.assertFalse(disabled["replica"]["enabled"])
        self.assertIsNone(replica_prompt_context(self.root))

        del_req = urllib.request.Request(
            f"{base}/api/delete-asset",
            data=json.dumps({"project": "rep", "file": self.ref_video}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(del_req) as resp:
            json.loads(resp.read().decode("utf-8"))
        self.assertIsNone(get_replica("rep", self.projects))


if __name__ == "__main__":
    unittest.main()
