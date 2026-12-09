from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine.project_state import init_project, load_manifest, save_manifest
from engine.registry import REGISTRY_ROOT, load_models
from engine.runners import gflow_runner


class NanoBanana3UpgradeTests(unittest.TestCase):
    def test_model_card_capabilities_and_legacy_compat(self):
        models = load_models(REGISTRY_ROOT)
        self.assertIn("nano-banana-3", models)
        self.assertIn("nano-banana-2.1", models)

        nb3 = models["nano-banana-3"]
        self.assertEqual(nb3["role"], "primary")
        self.assertEqual(nb3["status"], "active")
        caps = nb3["capabilities"]
        self.assertEqual(caps["max_refs"], 14)
        self.assertEqual(caps["max_character_refs"], 4)
        self.assertEqual(caps["default_thinking_level"], "high")
        self.assertIn("8K", caps["resolutions"])
        self.assertTrue(caps["native_alpha"])
        self.assertTrue(caps["layer_decomposition"])

        self.assertEqual(models["nano-banana-2.1"]["role"], "legacy")
        self.assertEqual(models["nano-banana-2.1"]["status"], "active")

    def test_free_preview_defaults_to_nano_banana_3_and_high_thinking(self):
        with tempfile.TemporaryDirectory() as td:
            projects = Path(td) / "projects"
            mf = init_project("nb3-demo", "NB3 Demo", budget_track="free_preview", projects_root=projects)
            self.assertEqual(mf["project"]["default_image_model"], "nano-banana-3")
            self.assertEqual(mf["project"]["default_thinking_level"], "high")

            mf["units"]["HERO-LOOKDEV"] = {
                "id": "HERO-LOOKDEV",
                "layer": "hero",
                "kind": "image",
                "model": "nano-banana-3",
                "prompt": "A 16:9 warm sunlit studio still of a ceramic cup on stone.",
                "status": "pending",
                "attempts": [],
            }
            save_manifest("nb3-demo", mf, projects_root=projects)
            res = gflow_runner.run_flow_batch("nb3-demo", unit_ids=["HERO-LOOKDEV"], dry_run=True, projects_root=projects)
            item = res["results"][0]
            self.assertEqual(item["model"], "nano-banana-3")
            self.assertEqual(item["thinking_level"], "high")

    def test_gflow_model_alias_auto_switches_to_nano3_when_cli_supports_it(self):
        with mock.patch.object(gflow_runner, "_probe_gflow_supported_models", return_value={"nano2.1", "nano3"}):
            alias, warn = gflow_runner._resolve_gflow_model_alias("gflow", "nano-banana-3")
            self.assertEqual(alias, "nano3")
            self.assertIsNone(warn)

        with mock.patch.object(gflow_runner, "_probe_gflow_supported_models", return_value={"nano2.1", "nano-pro"}):
            alias, warn = gflow_runner._resolve_gflow_model_alias("gflow", "nano-banana-3")
            self.assertEqual(alias, "nano2.1")
            self.assertIsNotNone(warn)

        self.assertEqual(gflow_runner._resolve_thinking_level({}, {}, None), ("high", "high"))
        self.assertEqual(gflow_runner._resolve_thinking_level({}, {}, "minimal"), ("minimal", "low"))


if __name__ == "__main__":
    unittest.main()
