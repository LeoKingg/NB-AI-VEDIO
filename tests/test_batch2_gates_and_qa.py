from __future__ import annotations

import copy
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import studio
from engine.brief import build_stage_brief
from engine.doctor import _find_ffmpeg
from engine.ingest import ingest_bytes
from engine.linter import light_cross_shot_scan, lint_manifest, summary
from engine.manifest import (
    ManifestError,
    build_project_macros,
    init_project,
    load_manifest,
    lock_script,
    save_manifest,
    save_video_qa,
    set_review,
    set_unit_qa_tags,
    sync_units,
    update_project_config,
)
from engine.parser import parse_document_text
from engine.qa_visual import build_qa_sheet, build_video_qa_sheet, inspect_video_clip, read_image_dims
from engine.reference_breakdown import save_breakdown, validate_and_normalize_breakdown
from engine.reference_replica import replica_action
from engine.script_workshop import save_script_draft_direct, validate_script_pack
from engine.server import make_server
from engine.services import run_and_persist_lint
from engine.treatments import save_treatment_proposals, select_treatment
from engine.video_linter import lint_video_text, scaffold_video_script
from engine.web_server.state_builder import build_state
from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_V21_JSON


REPO_ROOT = Path(__file__).resolve().parent.parent


class Batch2GatesAndQaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.projects = Path(self.temp.name) / "projects"

    def _make_solid_png(self, path: Path, color: str = "blue", drawbox: str = "") -> Path:
        ff = _find_ffmpeg()["path"]
        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={color}:s=320x180"]
        if drawbox:
            cmd.extend(["-vf", drawbox])
        cmd.extend(["-frames:v", "1", str(path)])
        subprocess.run(cmd, check=True)
        return path

    def test_g1_04_g1_s2_blueprint_genre_split_and_optional_breakdown_fields(self):
        # 1. G1-04: breakdown optional sound/micro-acting fields stay empty instead of flooding "未确认" when omitted.
        minimal_bd = copy.deepcopy(SAMPLE_BREAKDOWN_V21_JSON)
        minimal_bd["transcript_source"] = "none"
        minimal_bd["core_diagnosis"]["evidence_coverage"]["audio_listened"] = "no"
        minimal_bd["core_diagnosis"]["evidence_coverage"]["subtitle_or_transcript_available"] = "no"
        for shot in minimal_bd["shots"]:
            for opt_k in ("expression_micro_acting", "eyeline_interaction", "narration", "voiceover_offscreen", "ambient_sound", "sfx", "music", "silence_pause", "sound_bridge"):
                shot.pop(opt_k, None)
        norm = validate_and_normalize_breakdown(minimal_bd, source_file="reference/sample.mp4")
        self.assertEqual("", norm["shots"][0]["expression_micro_acting"])
        self.assertEqual("", norm["shots"][0]["music"])
        self.assertEqual("", norm["shots"][0]["sfx"])

        # 2. G1-S2 Positive: 1-episode boutique_short reskin skips Story Blueprint directly to Step 3.
        init_project("short_adapt", "单集短片改编", platform="douyin-9x16", genre_track="boutique_short", projects_root=self.projects)
        s_root = self.projects / "short_adapt"
        (s_root / "reference" / "ref.mp4").write_bytes(b"v")
        save_breakdown("short_adapt", "reference/ref.mp4", SAMPLE_BREAKDOWN_V21_JSON, projects_root=self.projects)
        res_short = replica_action(
            {
                "project": "short_adapt",
                "action": "confirm",
                "reference": "reference/ref.mp4",
                "profile": "reskin",
                "selected_direction_id": "DIR-01",
                "decision_selections": {
                    "AD01": {"action": "option", "option_id": "OPT-1"},
                    "AD02": {"action": "option", "option_id": "OPT-1"},
                },
            },
            self.projects,
        )
        self.assertEqual(3, res_short["next_step"])
        short_script = (
            "# 《老面馆》\n"
            "- **全片固定风格句**：真人实拍写实电影质感。\n"
            "- **纯灰底资产风格句**：纯灰底自然质感。\n"
            "## 2. 人物\n`ACT-A` 父亲\n`SPC-A` 面馆\n"
            "## 3. 分段拍摄剧本\n### 第 01 幕：打烊\n- **黄金 3 秒钩子**：灯亮。\n- **节拍 1**：合账本。\n"
        )
        drafted = save_script_draft_direct("short_adapt", short_script, accept=True, projects_root=self.projects)
        self.assertFalse(drafted["requires_blueprint_gate"])
        locked = lock_script("short_adapt", self.projects)
        self.assertTrue(locked["project"]["script_locked"])

        # 3. G1-S2 Negative: serial_drama reskin MUST enforce Step 2 Story Blueprint (anti-bypass!).
        init_project("serial_adapt", "连载短剧改编", platform="douyin-9x16", genre_track="serial_drama", projects_root=self.projects)
        l_root = self.projects / "serial_adapt"
        (l_root / "reference" / "ref.mp4").write_bytes(b"v")
        save_breakdown("serial_adapt", "reference/ref.mp4", SAMPLE_BREAKDOWN_V21_JSON, projects_root=self.projects)
        res_serial = replica_action(
            {
                "project": "serial_adapt",
                "action": "confirm",
                "reference": "reference/ref.mp4",
                "profile": "reskin",
                "selected_direction_id": "DIR-01",
                "decision_selections": {
                    "AD01": {"action": "option", "option_id": "OPT-1"},
                    "AD02": {"action": "option", "option_id": "OPT-1"},
                },
            },
            self.projects,
        )
        self.assertEqual(2, res_serial["next_step"])
        with self.assertRaisesRegex(ManifestError, "故事蓝图"):
            save_script_draft_direct("serial_adapt", short_script, projects_root=self.projects)

    def test_g1_05_g1_s3_g1_06_prelock_mines_and_two_layer_continuity(self):
        base = (
            "# 《测试剧本》\n"
            "- **全片固定风格句**：写实电影质感。\n"
            "- **纯灰底资产风格句**：纯灰底自然肤色。\n"
            "## 2. 人物\n`ACT-A` 林晚\n`SPC-A` 厨房\n"
            "## 3. 分段拍摄剧本\n### 第 01 幕：雨夜\n"
            "- **黄金 3 秒钩子**：门锁转动。\n"
        )
        # Positive (clean <=15 chars on seedance-2.0) -> 0 dialogue/risk/fastcut warnings
        clean = base + "- **节拍 1**：林晚低声说：「别开灯。」\n"
        qa_clean = validate_script_pack(clean, video_model="seedance-2.0")
        clean_p1 = {item["code"] for item in qa_clean["p1"]}
        self.assertNotIn("LONG_DIALOGUE", clean_p1)
        self.assertNotIn("HIGH_RISK_AI_ACTION", clean_p1)
        self.assertNotIn("FAST_CUT_PACING_RISK", clean_p1)

        # Negative: >15 chars on seedance-2.0, passes on seedance-2.5 if <=30 chars; >30 chars warns on 2.5
        mid_dlg = base + "- **节拍 1**：林晚冷声说：「今晚十二点之前我们必须立刻离开老巷。」\n"  # ~21 chars
        self.assertIn("LONG_DIALOGUE", {i["code"] for i in validate_script_pack(mid_dlg, video_model="seedance-2.0")["p1"]})
        self.assertNotIn("LONG_DIALOGUE", {i["code"] for i in validate_script_pack(mid_dlg, video_model="seedance-2.5")["p1"]})

        long_plus_mines = (
            base
            + "- **节拍 1**：高速冲镜穿过人群后两人激烈扭打，桌上展开满屏密排小字合同，1秒一镜快切。\n"
            + "- **节拍 2**：林晚哭喊：「你当初亲口答应过我不会再把那本旧账本交给任何人，可现在全巷子都知道了！」\n"
        )
        mine_codes = {i["code"] for i in validate_script_pack(long_plus_mines, video_model="seedance-2.5")["p1"]}
        self.assertTrue({"LONG_DIALOGUE", "HIGH_RISK_AI_ACTION", "FAST_CUT_PACING_RISK"}.issubset(mine_codes))

        # G1-06: append_act accepts new Layer-1 剧情层连戏账本 and rejects missing continuity
        act02_missing = "### 第 02 幕：次日清晨\n- **节拍 1**：推门而出。\n"
        qa_miss = validate_script_pack(base + "\n" + act02_missing, mode="append_act", target_act="02", locked_prefix=base)
        self.assertIn("MISSING_HANDOFF_4D", {i["code"] for i in qa_miss["p0"]})

        act02_ledger = (
            "## 剧情层连戏账本（第 01 幕 → 第 02 幕）\n"
            "- 人物长期状态：手腕烫伤已贴纱布；已揭秘密：旧账本实为父亲代签；道具当前态：`PRP-BOOK`=`S1`；服装版本：深灰工服。\n\n"
            "### 第 02 幕：次日清晨\n- **节拍 1**：推门而出。\n"
        )
        qa_ledger = validate_script_pack(base + "\n" + act02_ledger, mode="append_act", target_act="02", locked_prefix=base)
        self.assertTrue(qa_ledger["ok"], qa_ledger["p0"])

    def test_g2_05_g3_07_style_lock_geometry_greycard_macros_and_brief(self):
        init_project("g2_demo", "闸2与宏测试", platform="cinema-16x9", image_model="nano-banana-2.1", projects_root=self.projects)
        proj = self.projects / "g2_demo"
        (proj / "01_script_pack.md").write_text("# 《测试》\n- **全片固定风格句**：写实电影负片质感，35mm颗粒。\n\n正文\n", encoding="utf-8")
        lock_script("g2_demo", self.projects)
        save_treatment_proposals(
            "g2_demo",
            [
                {"id": "T1", "archetype_id": "noir-pressure", "style_sentence": "冷峻电影负片质感，35mm颗粒"},
                {"id": "T2", "archetype_id": "intimate-realist", "style_sentence": "生活流自然负片质感，35mm颗粒"},
            ],
            projects_root=self.projects,
        )
        select_treatment("g2_demo", "T1", projects_root=self.projects)
        m = load_manifest("g2_demo", self.projects)
        m["project"]["style_layers"]["base_imaging_en"] = "35mm realist film still, subtle grain."
        m["project"]["style_layers"]["scene_moods"] = {"SPC-SHOP": "cold cyan alley contrast"}
        save_manifest("g2_demo", m, self.projects)

        # Register actor & A-tier / B-tier spaces
        sync_units(
            "g2_demo",
            [
                {"id": "ENT-ACT-1", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "act": "00", "model": "nano-banana-2.1", "prompt": "纯灰底半身定妆，网红脸精致五官，夜晚霓虹路灯照射。", "prompt_cn": "纯灰底半身，夜晚霓虹照射。"},
                {"id": "ENT-ACT-2", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "act": "00", "model": "nano-banana-2.1", "prompt": "老陈55岁工装，眼角细纹，生活化纹理。", "prompt_cn": "生活化半身定妆。"},
                {"id": "ENT-SPACE-A", "layer": "entity", "entity_group": "spaces", "entity_id": "SPC-SHOP", "act": "00", "model": "nano-banana-2.1", "prompt": "Empty shop wide plate.", "prompt_cn": "老店空景母板。"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "model": "nano-banana-2.1", "refs": ["ENT-SPACE-A"], "prompt": "Wrong style text only.", "prompt_cn": "错风格句。"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "keyframe_slot": "start", "model": "nano-banana-2.1", "refs": ["HERO-LOOKDEV"], "prompt": "35mm realist film still, subtle grain. Medium shot.", "prompt_cn": "冷峻电影负片质感，35mm颗粒，中景。"},
                {"id": "ACT01-S01-END", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "keyframe_slot": "end", "in_place_edit": True, "model": "nano-banana-2.1", "refs": ["ACT01-S01-START"], "prompt": "Edit Image 1: hand puts down cup.", "prompt_cn": "原位编辑手放下茶杯。"},
            ],
            projects_root=self.projects,
            entities=[
                {"id": "ACT-1", "group": "actors", "name": "老陈", "tier": "A", "anchors": ["ENT-ACT-1", "ENT-ACT-2"], "tone_notes": "沙哑低缓"},
                {"id": "SPC-SHOP", "group": "spaces", "name": "老面馆", "tier": "A", "master_asset": "ENT-SPACE-A"},
                {"id": "SPC-STREET", "group": "spaces", "name": "过场街口", "tier": "B"},
            ],
        )
        for uid in ("ENT-ACT-1", "ENT-ACT-2", "ENT-SPACE-A", "HERO-LOOKDEV", "ACT01-S01-START"):
            ingest_bytes("g2_demo", uid, f"{uid}-bytes".encode(), f"{uid}.png", projects_root=self.projects)
            set_review("g2_demo", uid, "approved", version="v1", projects_root=self.projects)

        # Negative check: missing geometry card, grey card neon night light, generic face cliché, multi-root actor, hero style drift
        bad_findings = lint_manifest(load_manifest("g2_demo", self.projects), project_root=proj, mode="ready")
        by_rule = {f.rule_id for f in bad_findings}
        self.assertIn("ENG-GEOMETRY-CARD-MISSING", by_rule)
        self.assertIn("ENG-GREY-CARD-ENV-LIGHT", by_rule)
        self.assertIn("ADV-GENERIC-FACE-CLICHE", by_rule)
        self.assertIn("ADV-ACTOR-MULTI-ROOT", by_rule)
        hero_rules = {f.rule_id for f in bad_findings if f.unit_id == "HERO-LOOKDEV"}
        s01_rules = {f.rule_id for f in bad_findings if f.unit_id == "ACT01-S01-START"}
        end_rules = {f.rule_id for f in bad_findings if f.unit_id == "ACT01-S01-END"}
        self.assertIn("ENG-STYLE-LAYER1-DRIFT", hero_rules)
        self.assertNotIn("ENG-STYLE-LAYER1-DRIFT", s01_rules)
        self.assertNotIn("ENG-STYLE-LAYER1-DRIFT", end_rules)  # in-place edit / end slot exempt!

        # Positive: add 00_geometry_fact_card.md and verify ENG-GEOMETRY-CARD-MISSING clears
        (proj / "00_geometry_fact_card.md").write_text("# 几何事实卡\n- 静态拓扑 / 四角地标 / 动态时间锚点\n", encoding="utf-8")
        good_findings = lint_manifest(load_manifest("g2_demo", self.projects), project_root=proj, mode="ready")
        self.assertNotIn("ENG-GEOMETRY-CARD-MISSING", {f.rule_id for f in good_findings})

        # Project-level shared macros auto-expand across act files without local MACRO blocks!
        macros = build_project_macros(load_manifest("g2_demo", self.projects))
        cross_act_doc = """
<!-- PROMPT_START: ACT02-S01-START -->
layer: shot
act: 02
model: nano-banana-2.1
prompt: |
  @STYLE @MOOD:SPC-SHOP @CAST:ACT-1 enters the shop.
prompt_cn: |
  @STYLE_CN 老陈走进面馆。
<!-- PROMPT_END -->
"""
        parsed_u, _, _ = parse_document_text(cross_act_doc, extra_macros=macros)
        self.assertIn("35mm realist film still, subtle grain.", parsed_u[0]["prompt"])
        self.assertIn("cold cyan alley contrast", parsed_u[0]["prompt"])
        self.assertIn("老陈", parsed_u[0]["prompt"])
        self.assertIn("冷峻电影负片质感，35mm颗粒", parsed_u[0]["prompt_cn"])

        # G3-07: brief aligns with new tracks, dual-layer style, project macros & A/B tiers
        brief = build_stage_brief("g2_demo", role="director", act="01", projects_root=self.projects)
        self.assertIn("预算轨 `free_preview`", brief["brief_md"])
        self.assertIn("第 1 层底层成像锁（英文）", brief["brief_md"])
        self.assertIn("SPC-SHOP[A级]", brief["brief_md"])
        self.assertIn("SPC-STREET[B级免底座]", brief["brief_md"])
        self.assertIn("@STYLE_CN", brief["project_macros"])

    def test_g3_02_g3_05_g3_s1_monotony_35mm_cross_act_props_and_mouth_visibility(self):
        # 1. G3-02: 35mm film grain vs 35mm lens bug + hero quota on 3 packed shots + static_camera_exempt
        doc_film_35mm = """
<!-- STATIC_CAMERA_EXEMPT: true -->
<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
act: 01
shot_order: 1
model: seedream-5.5
planned_camera_move: locked
prompt: 50mm中景，35mm 彩色负片细颗粒质感，两人对坐。
<!-- PROMPT_END -->
<!-- PROMPT_START: ACT01-S02-START -->
layer: shot
act: 01
shot_order: 2
model: seedream-5.5
planned_camera_move: locked
prompt: 35mm 胶片电影质感，85mm特写手部递杯，画面清晰。
<!-- PROMPT_END -->
<!-- PROMPT_START: ACT01-S03-START -->
layer: shot
act: 01
shot_order: 3
model: seedream-5.5
planned_camera_move: locked
prompt: 35mm film grain, 24mm wide shot of alley.
<!-- PROMPT_END -->
"""
        units, _, _ = parse_document_text(doc_film_35mm)
        data = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "seedream-5.5", "genre_track": "boutique_short"},
            "entities": {"actors": {}, "spaces": {}, "props": {}},
            "units": {u["id"]: u for u in units},
        }
        rules_exempt = {f.rule_id for f in lint_manifest(data, mode="plan")}
        self.assertNotIn("ADV-CINEMA-MONOTONY-CAMERA", rules_exempt)
        self.assertNotIn("ADV-CINEMA-MONOTONY-FRAMING", rules_exempt)
        self.assertIn("ADV-HERO-QUOTA-MISSING", rules_exempt)  # 3 packed shots with 0 hero triggers!

        # Without static exemption + 4 uniform 50mm shots + 35mm film grain string -> lens check sees 50mm (not 35mm!), flags monotony
        u4 = []
        for idx in range(1, 5):
            u4.append({
                "id": f"ACT01-S0{idx}-START", "layer": "shot", "act": "01", "shot_order": idx,
                "keyframe_slot": "start", "model": "seedream-5.5", "planned_camera_move": "locked",
                "prompt": "35mm 彩色负片细颗粒，50mm 中景人物对话。",
            })
        data4 = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "seedream-5.5", "genre_track": "boutique_short"},
            "entities": {"actors": {}, "spaces": {}, "props": {}},
            "units": {u["id"]: u for u in u4},
        }
        res4 = lint_manifest(data4, mode="plan")
        framing_msgs = [f.message for f in res4 if f.rule_id == "ADV-CINEMA-MONOTONY-FRAMING"]
        self.assertTrue(framing_msgs)
        self.assertIn("50mm", framing_msgs[0])  # did NOT misread "35mm 彩色负片" as 35mm lens!

        # 2. G3-05 + G3-S1: cross-act prop state carryover, bilingual contamination, platform redlines, HANDOFF_VISUAL, mouth_visible
        cross_doc = """
<!-- HANDOFF_VISUAL: act=02; prev_end_unit=ACT01-S02-END; eyeline=right -->
<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
act: 01
shot_order: 1
model: nano-banana-2.1
speaker_id: ACT-A
dialogue_excerpt: "先喝一口。"
mouth_visible: false
state_tags: {PRP-CUP: S0}
prompt: Back view from behind in extreme wide shot, warm tungsten cup.
prompt_cn: 背影极远景人物端着完好白瓷杯，不要写安全区。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT01-S02-START -->
layer: shot
act: 01
shot_order: 2
model: nano-banana-2.1
state_tags: {PRP-CUP: S1}
state_transitions: {PRP-CUP: "S0->S1 | 摔碎茶杯"}
prompt: Medium shot of shattered porcelain shards on floor, bottom 28% subtitle zone reserved.
prompt_cn: 地面碎裂瓷片特写，黄金3秒爆点，底部28%字幕区避让。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT02-S01-START -->
layer: shot
act: 02
shot_order: 1
model: nano-banana-2.1
state_tags: {PRP-CUP: S0}
prompt: Medium shot holding intact white porcelain cup.
prompt_cn: 第2幕偷回完好白瓷杯。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT02-S02-START -->
layer: shot
act: 02
shot_order: 2
model: nano-banana-2.1
speaker_id: ACT-A
dialogue_excerpt: "终于安静了。"
mouth_visible: false
prompt: Back view from behind, offscreen V.O. narration over empty cup.
prompt_cn: 背影画外音独白镜头，画面无安全区文字。
<!-- PROMPT_END -->
"""
        cu, _, _ = parse_document_text(cross_doc)
        self.assertEqual("ACT01-S02-END", cu[2]["handoff_visual"]["prev_end_unit"])
        m_cross = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "nano-banana-2.1"},
            "entities": {
                "actors": {"ACT-A": {"name": "林晚"}},
                "spaces": {},
                "props": {
                    "PRP-CUP": {
                        "name": "白瓷杯",
                        "en_name": "white porcelain cup",
                        "states": {"S0": "完好 intact", "S1": "碎裂 shattered"},
                    }
                },
            },
            "units": {u["id"]: u for u in cu},
        }
        cf = lint_manifest(m_cross, mode="ready")
        by_u: dict[str, set[str]] = {}
        for f in cf:
            by_u.setdefault(str(f.unit_id), set()).add(f.rule_id)

        # G3-S1: dialogue + mouth_visible:false WITHOUT offscreen -> SHOT-SPEAKER-MOUTH-HIDDEN; WITH 画外音/V.O. -> PASS!
        self.assertIn("SHOT-SPEAKER-MOUTH-HIDDEN", by_u["ACT01-S01-START"])
        self.assertNotIn("SHOT-SPEAKER-MOUTH-HIDDEN", by_u.get("ACT02-S02-START", set()))
        # G3-05: platform redlines blocked in S02, clean in S02-act2
        self.assertIn("ENG-PLATFORM-REDLINE", by_u["ACT01-S02-START"])
        # G3-05: prop state S1 from Act 01 carried into Act 02 -> Act 02 resetting to S0 triggers ENG-STATE-CONTINUITY!
        self.assertIn("ENG-STATE-CONTINUITY", by_u["ACT02-S01-START"])

    def test_g3_02_serial_drama_suppresses_breathing_warnings(self):
        init_project("serial_breath", "连载呼吸", genre_track="serial_drama", projects_root=self.projects)
        (self.projects / "serial_breath" / "01_script_pack.md").write_text("# 《连载》\n- **全片固定风格句**：写实。\n\n正文\n", encoding="utf-8")
        lock_script("serial_breath", self.projects)
        sync_units(
            "serial_breath",
            [
                {"id": f"ACT01-S0{i}-START", "layer": "shot", "act": "01", "shot_id": f"ACT01-S0{i}", "shot_order": i, "shot_function": "dialogue", "prompt": "Test"}
                for i in range(1, 5)
            ],
            projects_root=self.projects,
        )
        st_serial = build_state("serial_breath", projects_root=self.projects)
        self.assertEqual({}, st_serial["breathing_warnings"])

        update_project_config("serial_breath", genre_track="boutique_short", projects_root=self.projects)
        st_boutique = build_state("serial_breath", projects_root=self.projects)
        self.assertIn("01", st_boutique["breathing_warnings"])

    def test_g4_02_light_cross_shot_scan_positive_and_negative(self):
        bad_data = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "nano-banana-2.1"},
            "entities": {"actors": {"ACT-1": {"name": "林晚"}}, "spaces": {}, "props": {}},
            "units": {
                "ENT-FACE": {"id": "ENT-FACE", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "prompt": "Front portrait headshot face of Lin Wan."},
                "S01": {"id": "S01", "layer": "shot", "act": "01", "shot_order": 1, "keyframe_slot": "start", "speaker_id": "ACT-1", "screen_direction": "left_to_right", "prompt": "Medium shot night alley rain.", "prompt_cn": "夜晚雨巷中景。"},
                "S02": {"id": "S02", "layer": "shot", "act": "01", "shot_order": 2, "keyframe_slot": "start", "speaker_id": "ACT-1", "screen_direction": "right_to_left", "prompt": "Night street close-up.", "prompt_cn": "白天晴朗午后特写。"},
                "S03": {"id": "S03", "layer": "shot", "act": "01", "shot_order": 3, "keyframe_slot": "start", "refs": ["ENT-FACE"], "prompt": "Top-down hands-only shot pouring tea.", "prompt_cn": "俯拍手部倒茶无脸特写。"},
            },
        }
        bad_scan = light_cross_shot_scan(bad_data, act="01")
        self.assertEqual("FAIL", bad_scan["status"])
        codes = {f["rule_id"] for f in bad_scan["findings"]}
        self.assertEqual({"LIGHT-AXIS-FLIP", "LIGHT-BILINGUAL-MISMATCH", "LIGHT-FACELESS-FACE-ANCHOR"}, codes)

        clean_data = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "nano-banana-2.1"},
            "entities": {"actors": {"ACT-1": {"name": "林晚"}}, "spaces": {}, "props": {}},
            "units": {
                "ENT-FACE": {"id": "ENT-FACE", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "prompt": "Front portrait face of Lin Wan."},
                "S01": {"id": "S01", "layer": "shot", "act": "01", "shot_order": 1, "keyframe_slot": "start", "speaker_id": "ACT-1", "screen_direction": "left_to_right", "prompt": "Medium shot night alley rain.", "prompt_cn": "夜晚雨巷中景。"},
                "S02": {"id": "S02", "layer": "shot", "act": "01", "shot_order": 2, "keyframe_slot": "start", "speaker_id": "ACT-1", "screen_direction": "left_to_right", "prompt": "Night street close-up.", "prompt_cn": "夜晚雨巷近景。"},
                "S03": {"id": "S03", "layer": "shot", "act": "01", "shot_order": 3, "keyframe_slot": "start", "refs": ["ENT-FACE"], "ref_excludes": {"ENT-FACE": "仅参考袖口衣料，不含正脸"}, "prompt": "Top-down hands-only shot ignoring face.", "prompt_cn": "俯拍手部不继承人脸。"},
            },
        }
        clean_scan = light_cross_shot_scan(clean_data, act="01")
        self.assertEqual("PASS", clean_scan["status"], clean_scan["findings"])
        self.assertEqual(0, clean_scan["p0"])

    def test_g4_03_g4_06_g4_07_qa_sheet_dual_mode_tags_and_act_lint_aggregation(self):
        # 1. G4-03: dual mode qa-sheet renders crisp CJK+EN labels on ffmpeg primary path
        tmp = Path(self.temp.name)
        base_img = self._make_solid_png(tmp / "base.png", "navy")
        cand_img = self._make_solid_png(tmp / "cand.png", "maroon", "drawbox=x=80:y=40:w=140:h=90:color=yellow:t=fill")
        sbs_out = tmp / "sbs.jpg"
        ov_out = tmp / "ov.jpg"
        r_sbs = build_qa_sheet(
            [{"path": str(cand_img), "label": "S01 v1｜并排对比", "sub": "Seedream 2K", "overlay_base": str(base_img)}],
            sbs_out,
            title="并排质检 | E01-S01",
            cols=1,
            tile_w=400,
            tile_h=225,
            mode="side_by_side",
        )
        r_ov = build_qa_sheet(
            [{"path": str(cand_img), "label": "S01 v1 (50%叠图)", "sub": "vs 母板", "overlay_base": str(base_img)}],
            ov_out,
            title="同机位50%叠图 | E01-S01",
            cols=1,
            tile_w=400,
            tile_h=225,
            mode="overlay",
        )
        self.assertTrue(sbs_out.is_file() and ov_out.is_file())
        self.assertEqual("ffmpeg", r_sbs["backend"])
        self.assertEqual("ffmpeg", r_ov["backend"])
        self.assertTrue(r_sbs["labels_rendered"])
        self.assertEqual("side_by_side", r_sbs["mode"])
        self.assertEqual("overlay", r_ov["mode"])
        self.assertIsNotNone(read_image_dims(sbs_out))

        # 2. G4-06 + G4-07: per-version QA tags & act-level aggregated lint_summary_by_act
        init_project("g4_ui", "质检聚合测试", projects_root=self.projects)
        (self.projects / "g4_ui" / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：写实电影。\n\n正文\n", encoding="utf-8")
        lock_script("g4_ui", self.projects)
        sync_units(
            "g4_ui",
            [
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "prompt": "定调", "prompt_cn": "定调"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "prompt": "Clean prompt.", "prompt_cn": "干净镜头。"},
                {"id": "ACT01-S02-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S02", "shot_order": 2, "prompt": "Bad TODO prompt.", "prompt_cn": "未完。"},
            ],
            projects_root=self.projects,
        )
        ingest_bytes("g4_ui", "HERO-LOOKDEV", b"h1", "h1.png", projects_root=self.projects)
        set_review("g4_ui", "HERO-LOOKDEV", "approved", version="v1", projects_root=self.projects)
        ingest_bytes("g4_ui", "ACT01-S01-START", b"s1", "s1.png", projects_root=self.projects)

        rec = set_unit_qa_tags("g4_ui", "ACT01-S01-START", "v1", ["手指粘连", "道具偏移"], note="轻微粘连", verdict="warn", projects_root=self.projects)
        self.assertEqual(["手指粘连", "道具偏移"], rec["qa_tags"])
        self.assertEqual("warn", rec["qa_verdict"])

        # Lint whole project -> S02 is FAIL, S01 is PASS
        full_lint = run_and_persist_lint("g4_ui", mode="ready", projects_root=self.projects)
        self.assertEqual("FAIL", full_lint["status"])
        # Re-lint ONLY S01 -> single-unit result is PASS, but manifest.last_lint & lint_summary_by_act MUST still report FAIL!
        single_lint = run_and_persist_lint("g4_ui", mode="ready", unit_id="ACT01-S01-START", projects_root=self.projects)
        self.assertEqual("PASS", single_lint["status"])
        m_after = load_manifest("g4_ui", self.projects)
        self.assertEqual("FAIL", m_after["last_lint"]["status"])
        self.assertIn("ACT01-S02-START", m_after["last_lint"]["failed_units"])
        st = build_state("g4_ui", projects_root=self.projects)
        self.assertEqual("FAIL", st["lint_summary_by_act"]["01"]["status"])
        self.assertEqual(["ACT01-S02-START"], st["lint_summary_by_act"]["01"]["failed_units"])

    def test_g5_04_g5_06_video_linter_relaxation_per_speaker_audio_and_auto_scaffold(self):
        init_project("vid_v2", "视频骨架测试", platform="cinema-16x9", video_model="seedance-2.5", projects_root=self.projects)
        proj = self.projects / "vid_v2"
        (proj / "01_script_pack.md").write_text("# 《视频骨架》\n- **全片固定风格句**：写实胶片质感。\n\n正文\n", encoding="utf-8")
        lock_script("vid_v2", self.projects)
        save_treatment_proposals(
            "vid_v2",
            [
                {"id": "T1", "archetype_id": "noir-pressure", "style_sentence": "写实胶片质感。"},
                {"id": "T2", "archetype_id": "warm-nostalgia", "style_sentence": "怀旧胶片质感。"},
            ],
            projects_root=self.projects,
        )
        select_treatment("vid_v2", "T1", projects_root=self.projects)
        (proj / "assets" / "audio" / "lin_dry.wav").write_bytes(b"RIFFdemo")

        sync_units(
            "vid_v2",
            [
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "prompt": "写实胶片质感。", "prompt_cn": "写实胶片质感。"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "pack_group": "P01", "est_duration_sec": 4, "speaker_id": "ACT-LIN", "dialogue_excerpt": "钥匙还我。", "planned_camera_move": "缓推", "prompt": "写实胶片质感。镜头1", "prompt_cn": "写实胶片质感。"},
                {"id": "ACT01-S02-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S02", "shot_order": 2, "pack_group": "P01", "est_duration_sec": 4, "speaker_id": "ACT-ZHOU", "dialogue_excerpt": "不在我这。", "planned_camera_move": "固定", "prompt": "写实胶片质感。镜头2", "prompt_cn": "写实胶片质感。"},
                {"id": "ACT01-S03-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S03", "shot_order": 3, "est_duration_sec": 5, "planned_camera_move": "固定", "prompt": "写实胶片质感。空镜", "prompt_cn": "写实胶片质感。"},
            ],
            projects_root=self.projects,
            entities=[
                {"id": "ACT-LIN", "group": "actors", "name": "林晚", "tone_notes": "低哑女声", "ref_audio_path": "assets/audio/lin_dry.wav"},
                {"id": "ACT-ZHOU", "group": "actors", "name": "周明", "tone_notes": "偏薄男声"},
            ],
        )
        for uid in ("HERO-LOOKDEV", "ACT01-S01-START", "ACT01-S02-START", "ACT01-S03-START"):
            ingest_bytes("vid_v2", uid, f"{uid}-img".encode(), f"{uid}.png", projects_root=self.projects)
            set_review("vid_v2", uid, "approved", version="v1", projects_root=self.projects)
        m = load_manifest("vid_v2", self.projects)
        for u in m["units"].values():
            u["lint_status"] = "PASS"
        save_manifest("vid_v2", m, self.projects)

        # G5-06: auto-generate shots/E01.md skeleton -> carries pack_group, speaker tone & dry audio -> passes lint_video_text!
        scaf = scaffold_video_script("vid_v2", act="01", projects_root=self.projects)
        self.assertEqual(2, scaf["segment_count"])
        generated_md = (proj / "shots" / "E01.md").read_text(encoding="utf-8")
        self.assertIn("assets/audio/lin_dry.wav", generated_md)
        res_scaf = lint_video_text(generated_md, project_root=proj, manifest=load_manifest("vid_v2", self.projects), act="01")
        self.assertEqual("PASS", res_scaf["status"], res_scaf["findings"])

        # G5-04 Positive/Negative: book/screen quotes on silent shot NOT misread as dialogue; natural lip-sync accepted; Seedance 2.0 timestamps P0
        relaxed_md = """# 《测试》E01（Seedance 2.5）

| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |
|---|---|---|---|---|---|---|
| S01 | 5s | 空镜 | 固定 | 无人 | 书桌 | 无 |
| S02 | 5s | 对白 | 固定 | 周明 | 走廊 | 周明："快走。" |

## S01

基础视觉风格：写实胶片质感。冷青夜色氛围。
分镜1：5秒：桌面摊开封面印着"旧日时光"的笔记本，手机屏幕显示"电量不足"，画面中无人出场，全程静默无任何台词。
声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。

## S02

基础视觉风格：写实胶片质感。
分镜1：5秒：周明以偏薄男声轻声说："快走。"
声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。
"""
        res_rel = lint_video_text(relaxed_md, model_id="seedance-2.5", project_root=proj, manifest=load_manifest("vid_v2", self.projects), act="01")
        self.assertEqual("PASS", res_rel["status"], res_rel["findings"])
        # Because ONLY 周明 speaks in S02 (not 林晚), S02 MUST NOT emit VID-SPEAKER-DRY-AUDIO-MISSING for 林晚!
        self.assertNotIn("VID-SPEAKER-DRY-AUDIO-MISSING", {f["rule_id"] for f in res_rel["findings"]})

        # Negative: if 林晚 speaks in m2v mode WITHOUT mounting lin_dry.wav -> P0 VID-SPEAKER-DRY-AUDIO-MISSING!
        miss_audio_md = """# 《漏干声》E01（Seedance 2.5）

| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |
|---|---|---|---|---|---|---|
| S01 | 5s | 对白 | 固定 | 林晚 | 房间 | 林晚："走吧。" |

<!-- 生成参考
S01: --ref 首帧=unit:ACT01-S01-START
-->

## S01

基础视觉风格：写实胶片质感。
{{首帧}}，分镜1：5秒：林晚以低哑女声开口说："走吧。"
声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。
"""
        res_miss_aud = lint_video_text(miss_audio_md, model_id="seedance-2.5", project_root=proj, manifest=load_manifest("vid_v2", self.projects), act="01")
        self.assertIn("VID-SPEAKER-DRY-AUDIO-MISSING", {f["rule_id"] for f in res_miss_aud["findings"]})

        # Negative: Seedance 2.0 timestamps MUST be P0!
        ts_20 = """# 《2.0时间戳》E01（Seedance 2.0）

| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |
|---|---|---|---|---|---|---|
| S01 | 5s | 空镜 | 固定 | 无人 | 房间 | 无 |

## S01

基础视觉风格：写实胶片质感。
镜头1｜0s-5s：空房静止，画面中无人出场，全程静默无任何台词。
声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。
"""
        res_ts20 = lint_video_text(ts_20, model_id="seedance-2.0")
        self.assertEqual("FAIL", res_ts20["status"])
        self.assertTrue(any(f["rule_id"] == "VID-20-TIMESTAMP" and f["level"] == "P0" for f in res_ts20["findings"]))

    def test_g6_04_video_math_qa_tuning_unexpected_bgm_watermark_and_darkroom_visibility(self):
        ff = _find_ffmpeg()["path"]
        init_project("vqa_demo", "视频质检测试", projects_root=self.projects)
        proj = self.projects / "vqa_demo"
        out_e01 = proj / "out" / "E01"
        out_e01.mkdir(parents=True, exist_ok=True)

        # 1. Noir dark clip + quiet static reaction clip (2.0s hold)
        noir_mp4 = out_e01 / "S01_noir.mp4"
        subprocess.run(
            [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=#050507:s=320x180:d=2.2", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2.2", "-c:v", "libx264", "-c:a", "aac", str(noir_mp4)],
            check=True,
        )
        qa_noir_false = inspect_video_clip(noir_mp4, shot_type="normal", allow_black_end=False)
        self.assertIn("tail_black_flash", {i["code"] for i in qa_noir_false["issues"]})
        self.assertIn("frozen_frame", {i["code"] for i in qa_noir_false["issues"]})
        qa_noir_ok = inspect_video_clip(noir_mp4, shot_type="noir_dark", allow_black_end=True)
        self.assertNotIn("tail_black_flash", {i["code"] for i in qa_noir_ok["issues"]})

        # static_reaction spares 2.0s static hold!
        react_mp4 = out_e01 / "S02_react.mp4"
        subprocess.run(
            [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=#2a3a4a:s=320x180:d=2.0", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2.0", "-c:v", "libx264", "-c:a", "aac", str(react_mp4)],
            check=True,
        )
        self.assertNotIn("frozen_frame", {i["code"] for i in inspect_video_clip(react_mp4, shot_type="static_reaction")["issues"]})

        # 2. Silent shot with unexpected loud BGM vs quiet clip
        bgm_mp4 = out_e01 / "S03_bgm.mp4"
        subprocess.run(
            [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25:duration=2.0", "-f", "lavfi", "-i", "sine=frequency=440:duration=2.0", "-af", "volume=+6dB", "-c:v", "libx264", "-c:a", "aac", str(bgm_mp4)],
            check=True,
        )
        qa_bgm = inspect_video_clip(bgm_mp4, expect_dialogue=False)
        self.assertIn("unexpected_bgm_or_noise", {i["code"] for i in qa_bgm["issues"]})
        self.assertEqual("yellow", qa_bgm["traffic_light"])

        # 3. Burned-in bright bottom caption bar detection vs clean clip
        cap_mp4 = out_e01 / "S04_cap.mp4"
        subprocess.run(
            [
                ff, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=#18202a:s=320x180:d=2.0",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2.0",
                "-vf", "drawbox=x=60:y=154:w=200:h=16:color=white:t=fill",
                "-c:v", "libx264", "-c:a", "aac", str(cap_mp4),
            ],
            check=True,
        )
        qa_cap = inspect_video_clip(cap_mp4, shot_type="static_reaction")
        self.assertIn("corner_watermark_or_caption", {i["code"] for i in qa_cap["issues"]})
        clean_mp4 = out_e01 / "S05_clean.mp4"
        subprocess.run(
            [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=#18202a:s=320x180:d=2.0", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2.0", "-c:v", "libx264", "-c:a", "aac", str(clean_mp4)],
            check=True,
        )
        qa_clean = inspect_video_clip(clean_mp4, shot_type="static_reaction")
        self.assertNotIn("corner_watermark_or_caption", {i["code"] for i in qa_clean["issues"]})

        # 4. 6-frame QA sheet in out/E01/ + persist manifest["video_qa"] + visible in Darkroom state!
        sheet_path = out_e01 / "S03_bgm_qa.jpg"
        sheet_res = build_video_qa_sheet(bgm_mp4, sheet_path, frames=6, clip_label="E01/S03_bgm")
        self.assertTrue(sheet_path.is_file())
        self.assertTrue(sheet_res["labels_rendered"])
        save_video_qa("vqa_demo", "E01/S03_bgm", qa_bgm, qa_sheet="out/E01/S03_bgm_qa.jpg", projects_root=self.projects)
        st = build_state("vqa_demo", projects_root=self.projects)
        clip_entry = next(c for c in st["videos"]["clips"] if c["clip_id"] == "E01/S03_bgm")
        self.assertEqual("yellow", clip_entry["qa"]["traffic_light"])
        self.assertTrue(any(q["file"] == "out/E01/S03_bgm_qa.jpg" for q in st["videos"]["qa_sheets"]))

    def test_isolated_historical_projects_and_legacy_darkroom_http(self):
        real_projects = REPO_ROOT / "projects"
        if real_projects.is_dir():
            for child in sorted(real_projects.iterdir()):
                if not (child / "manifest.json").is_file():
                    continue
                copy_root = Path(self.temp.name) / "hist_copy"
                copy_root.mkdir(parents=True, exist_ok=True)
                dst = copy_root / child.name
                shutil.copytree(child, dst)
                m = load_manifest(child.name, copy_root)
                self.assertEqual("1.0", m["schema_version"])
                st = build_state(child.name, projects_root=copy_root)
                self.assertIn("lint_summary_by_act", st)
                brief = build_stage_brief(child.name, role="director", projects_root=copy_root)
                self.assertTrue(brief["brief_md"])
                lint_manifest(m, project_root=dst, mode="plan")

        # Old Darkroom HTTP transitional endpoints (/api/state, /api/lint, /api/qa-tags)
        init_project("http_b2", "HTTP兼容", projects_root=self.projects)
        (self.projects / "http_b2" / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：写实。\n\n正文\n", encoding="utf-8")
        lock_script("http_b2", self.projects)
        sync_units("http_b2", [{"id": "ACT01-S01-START", "layer": "shot", "act": "01", "prompt": "测试。"}], projects_root=self.projects)
        ingest_bytes("http_b2", "ACT01-S01-START", b"img", "s1.png", projects_root=self.projects)

        server = make_server("http_b2", "127.0.0.1", 0, projects_root=self.projects)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{server.server_address[1]}"

        with opener.open(f"{base}/api/state?project=http_b2", timeout=3) as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertIn("lint_summary_by_act", st)

        req_tag = urllib.request.Request(
            f"{base}/api/qa-tags",
            data=json.dumps({"project": "http_b2", "unit_id": "ACT01-S01-START", "version": "v1", "tags": ["人物一致"], "verdict": "pass"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_tag, timeout=3) as resp:
            tagged = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(["人物一致"], tagged["record"]["qa_tags"])


if __name__ == "__main__":
    unittest.main()
