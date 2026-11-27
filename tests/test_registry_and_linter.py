from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from engine.linter import lint_manifest, summary
from engine.parser import parse_storyboard_text
from engine.registry import load_models


def model_card(model_id="mock-model-z", max_refs=1):
    return {
        "id": model_id, "last_verified": "2026-11-27", "stale_after_days": 45,
        "capabilities": {"max_refs": max_refs, "require_cn_translation_when_en": True},
        "hard_forbidden_patterns": [], "soft_warning_patterns": [{"rule_id": "SOFT", "pattern": "8K", "message": "soft"}],
    }


class RegistryAndLinterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.registry = Path(self.temp.name) / "registry"
        folder = self.registry / "models" / "mock-model-z"
        folder.mkdir(parents=True)
        (folder / "rules.json").write_text(json.dumps(model_card()), encoding="utf-8")
        (folder / "guide.md").write_text("guide", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def manifest(self, prompt="English prompt", prompt_cn=""):
        return {
            "schema_version": "1.0", "project": {"script_locked": True, "default_image_model": "mock-model-z"},
            "entities": {"actors": {}, "spaces": {}, "props": {}},
            "units": {"U1": {"id": "U1", "model": "mock-model-z", "prompt": prompt, "prompt_cn": prompt_cn, "refs": []}},
        }

    def test_dynamic_model_discovery_needs_no_engine_change(self):
        self.assertIn("mock-model-z", load_models(self.registry))
        self.assertEqual("PASS", summary(lint_manifest(self.manifest("中文提示"), self.registry))["status"])

    def test_p0_gates_and_p1_advisory(self):
        data = self.manifest("English TODO 8K")
        data["project"]["script_locked"] = False
        data["units"]["U1"]["refs"] = ["MISSING", "SECOND"]
        result = summary(lint_manifest(data, self.registry))
        rules = {item["rule_id"] for item in result["findings"]}
        self.assertTrue({"ENG-SCRIPT-LOCK", "ENG-TODO", "ENG-MAX-REFS", "ENG-MISSING-REF", "ENG-BILINGUAL", "SOFT"}.issubset(rules))
        self.assertEqual("FAIL", result["status"])
        passed = summary(lint_manifest(self.manifest("English prompt", "英文提示词"), self.registry))
        self.assertEqual("PASS", passed["status"])

    def test_storyboard_markup_parser(self):
        units, arcs = parse_storyboard_text("""
<!-- VISUAL_ARC_START: 01 -->
- 起势
- 余韵
<!-- VISUAL_ARC_END -->
<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
shot_order: 1
refs: [ENT-A, ENT-B]
est_duration_sec: 4.0
prompt: |
夜雨中的静态中景
prompt_cn: |
中文对照
<!-- PROMPT_END -->
""")
        self.assertEqual(["起势", "余韵"], arcs["01"])
        self.assertEqual(["ENT-A", "ENT-B"], units[0]["refs"])
        self.assertEqual(4.0, units[0]["est_duration_sec"])

    def test_referenced_unit_must_have_approved_file(self):
        root = Path(self.temp.name) / "project"; root.mkdir()
        data = self.manifest("中文提示")
        data["units"]["REF"] = {"id": "REF", "model": "mock-model-z", "prompt": "参考", "refs": [], "versions": []}
        data["units"]["U1"]["refs"] = ["REF"]
        rules = {item.rule_id for item in lint_manifest(data, self.registry, root)}
        self.assertIn("ENG-REF-NOT-APPROVED", rules)
        asset = root / "assets" / "ref.png"; asset.parent.mkdir(); asset.write_bytes(b"image")
        data["units"]["REF"].update({"approved_version": "v1", "versions": [{"version": "v1", "file": "assets/ref.png"}]})
        rules = {item.rule_id for item in lint_manifest(data, self.registry, root)}
        self.assertNotIn("ENG-REF-NOT-APPROVED", rules)
        self.assertNotIn("ENG-REF-NOT-ON-DISK", rules)


if __name__ == "__main__":
    unittest.main()

