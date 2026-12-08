from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from engine.brief import build_stage_brief
from engine.ingest import ingest_bytes
from engine.manifest import init_project, lock_script, sync_units
from engine.parser import ParseError, parse_document_text
from engine.treatments import save_treatment_proposals, select_treatment


class MacrosAndBriefTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"

    def tearDown(self):
        self.temp.cleanup()

    def test_stateless_macro_expansion_and_undefined_macro_error(self):
        doc = """
<!-- MACRO: @STYLE -->
Contemporary realist film still, 35mm grain.
<!-- MACRO_END -->
<!-- MACRO: @STYLE_CN -->
当代写实电影质感，35mm颗粒。
<!-- MACRO_END -->
<!-- MACRO: @CAST:ACT-LIN -->
30-year-old Chinese woman Lin Wan in dark coat
<!-- MACRO_END -->

<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
shot_tier: hero
prompt: |
  @STYLE Low-angle 24mm shot of @CAST:ACT-LIN standing under @未知不会误报.
prompt_cn: |
  @STYLE_CN 低仰24mm镜头中的林晚。
<!-- PROMPT_END -->
"""
        units, _, _ = parse_document_text(doc)
        self.assertEqual(1, len(units))
        self.assertEqual("hero", units[0]["shot_tier"])
        self.assertIn("Contemporary realist film still, 35mm grain.", units[0]["prompt"])
        self.assertIn("30-year-old Chinese woman Lin Wan in dark coat", units[0]["prompt"])
        self.assertIn("@未知不会误报", units[0]["prompt"])
        self.assertIn("当代写实电影质感，35mm颗粒。", units[0]["prompt_cn"])

        bad_doc = """
<!-- PROMPT_START: BAD-1 -->
layer: shot
prompt: |
  @STYLE missing macro definition.
<!-- PROMPT_END -->
"""
        with self.assertRaises(ParseError):
            parse_document_text(bad_doc)

    def test_stage_brief_stays_compact_and_surfaces_remote_and_music(self):
        init_project("brief_demo", "简报测试", platform="cinema-16x9", image_model="nano-banana-2.1", projects_root=self.projects)
        (self.projects / "brief_demo" / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：测试风格\n", encoding="utf-8")
        lock_script("brief_demo", self.projects)
        save_treatment_proposals(
            "brief_demo",
            [
                {"id": "T1", "archetype_id": "poetic-drift"},
                {"id": "T2", "archetype_id": "dark-comedy"},
            ],
            projects_root=self.projects,
        )
        select_treatment("brief_demo", "T1", projects_root=self.projects)
        sync_units(
            "brief_demo",
            [{"id": "ACT01-S01-START", "layer": "shot", "act": "01", "model": "nano-banana-2.1", "prompt": "Test", "prompt_cn": "测试"}],
            projects_root=self.projects,
        )
        ingest_bytes(
            "brief_demo",
            "ACT01-S01-START",
            b"fake-img",
            "s01.jpg",
            projects_root=self.projects,
            remote={"gflow_media_id": "uuid-1234"},
            batch_group="batch-1",
        )
        brief = build_stage_brief("brief_demo", role="director", act="01", projects_root=self.projects)
        self.assertLess(brief["char_count"], 8000)
        self.assertIn("uuid-1234", brief["remote_index"]["ACT01-S01-START"]["gflow_media_id"])
        self.assertIn("剪映会员配乐锚", brief["brief_md"])

    def test_stage_brief_motion_surfaces_obs_solutions_and_tone_notes(self):
        init_project(
            "brief_motion",
            "声线简报测试",
            platform="cinema-16x9",
            image_model="nano-banana-2.1",
            video_model="seedance-2.0",
            projects_root=self.projects,
        )
        (self.projects / "brief_motion" / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：测试风格\n", encoding="utf-8")
        lock_script("brief_motion", self.projects)
        sync_units(
            "brief_motion",
            [{"id": "ENT-MOM", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-MOM", "act": "00", "model": "nano-banana-2.1", "prompt": "Actor", "prompt_cn": "角色"}],
            projects_root=self.projects,
            entities=[{"id": "ACT-MOM", "group": "actors", "name": "林秀兰", "anchors": ["ENT-MOM"], "tone_notes": "低哑克制女声；气短轻颤"}],
        )
        brief = build_stage_brief("brief_motion", role="motion", act="00", projects_root=self.projects)
        self.assertLess(brief["char_count"], 8000)
        self.assertIn("候选解法：", brief["brief_md"])
        self.assertIn("OBS-011", brief["brief_md"])
        self.assertIn("低哑克制女声", brief["brief_md"])
        self.assertIn("本工位前置硬护栏", brief["brief_md"])


if __name__ == "__main__":
    unittest.main()
