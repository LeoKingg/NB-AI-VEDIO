from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from engine.manifest import ManifestError, init_project, load_manifest, lock_script, phase4_status, save_manifest, sync_units


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("demo", "Demo", projects_root=self.projects)

    def tearDown(self):
        self.temp.cleanup()

    def lock(self):
        (self.projects / "demo" / "01_script_pack.md").write_text("# Demo\n\nA real scene.\n", encoding="utf-8")
        lock_script("demo", self.projects)

    def test_init_and_lock_gate(self):
        data = load_manifest("demo", self.projects)
        self.assertFalse(data["project"]["script_locked"])
        with self.assertRaises(ManifestError):
            lock_script("demo", self.projects)
        self.lock()
        self.assertTrue(load_manifest("demo", self.projects)["project"]["script_locked"])

    def test_sync_preserves_versions_and_marks_dependents_dirty(self):
        with self.assertRaises(ManifestError):
            sync_units("demo", [{"id": "S1", "prompt": "x"}], projects_root=self.projects)
        self.lock()
        units = [
            {"id": "ENT-A", "layer": "entity", "kind": "image", "model": "seedream-5.5", "prompt": "人物锚", "refs": []},
            {"id": "HERO-LOOKDEV", "layer": "hero", "kind": "image", "model": "seedream-5.5", "prompt": "质感定调", "refs": ["ENT-A"], "depends_on": ["ENT-A"]},
            {"id": "ACT01-S01-START", "layer": "shot", "kind": "image", "act": "01", "shot_order": 1, "keyframe_slot": "start", "model": "seedream-5.5", "prompt": "静态镜头", "refs": ["ENT-A"], "depends_on": ["ENT-A"], "planned_camera_move": "locked", "audio_bridge": "j-cut", "shot_function": "dialogue"},
        ]
        data = sync_units("demo", units, {"01": ["起势", "余韵"]}, self.projects)
        data["units"]["ACT01-S01-START"].update({"versions": [{"version": "v1"}], "approved_version": "v1", "review_status": "approved"})
        save_manifest("demo", data, self.projects)
        units[0]["prompt"] = "人物锚更新"
        updated = sync_units("demo", units, {"01": ["新起势"]}, self.projects)
        shot = updated["units"]["ACT01-S01-START"]
        self.assertEqual([{"version": "v1"}], shot["versions"])
        self.assertTrue(shot["dirty"])
        self.assertIsNone(shot["approved_version"])
        self.assertEqual(["新起势"], updated["acts"]["01"]["visual_arc"])

    def test_phase4_requires_hero_and_all_shots(self):
        self.lock()
        data = sync_units("demo", [
            {"id": "HERO-LOOKDEV", "layer": "hero", "kind": "image", "model": "seedream-5.5", "prompt": "hero"},
            {"id": "S1", "layer": "shot", "kind": "image", "model": "seedream-5.5", "prompt": "shot", "shot_order": 1},
        ], projects_root=self.projects)
        ready, blockers = phase4_status(data)
        self.assertFalse(ready); self.assertIn("HERO-LOOKDEV", blockers)
        for unit in data["units"].values():
            unit.update({"review_status": "approved", "approved_version": "v1", "dirty": False, "lint_status": "PASS"})
        self.assertTrue(phase4_status(data)[0])


if __name__ == "__main__":
    unittest.main()

