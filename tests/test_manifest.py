from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.ingest import attach_markup, ingest_bytes
from engine.manifest import (
    ManifestError,
    init_project,
    load_manifest,
    lock_script,
    phase4_status,
    sandbox_path,
    save_manifest,
    set_review,
    sync_units,
    upsert_entity,
)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("demo", "Demo", projects_root=self.projects)

    def tearDown(self):
        self.temp.cleanup()

    @unittest.skipUnless(os.name == "nt", "Windows extended path spelling")
    def test_extended_resolved_path_must_still_match_the_literal_file(self):
        root = self.projects.resolve()
        target = root / "demo" / "note.md"
        resolve = Path.resolve
        for dest in (target, root.parent / "note.md"):
            with self.subTest(dest=dest), patch.object(Path, "resolve",
                    lambda p: Path("\\\\?\\" + str(dest)) if p == target else resolve(p)):
                if dest == target:
                    self.assertEqual(target, sandbox_path(root, "demo/note.md"))
                else:
                    with self.assertRaises(ManifestError):
                        sandbox_path(root, "demo/note.md")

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

    def test_sync_preserves_versions_aux_inputs_and_marks_dependents_dirty(self):
        with self.assertRaises(ManifestError):
            sync_units("demo", [{"id": "S1", "prompt": "x"}], projects_root=self.projects)
        self.lock()
        units = [
            {"id": "ENT-A", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-A", "kind": "image", "model": "seedream-5.5", "prompt": "人物锚", "refs": []},
            {"id": "HERO-LOOKDEV", "layer": "hero", "kind": "image", "model": "seedream-5.5", "prompt": "质感定调", "refs": ["ENT-A"], "depends_on": ["ENT-A"]},
            {"id": "ACT01-S01-START", "layer": "shot", "kind": "image", "act": "01", "shot_order": 1, "keyframe_slot": "start", "model": "seedream-5.5", "prompt": "静态镜头", "refs": ["ENT-A"], "depends_on": ["ENT-A"], "planned_camera_move": "locked", "audio_bridge": "j-cut", "shot_function": "dialogue"},
        ]
        entities = [
            {"id": "ACT-A", "group": "actors", "name": "林晚", "anchors": ["ENT-A"], "tone_notes": "克制偏低女声"},
            {"id": "PRP-PHONE", "group": "props", "name": "裂屏手机", "states": {"S0": "亮屏", "S1": "灭屏"}},
        ]
        data = sync_units("demo", units, {"01": ["起势", "余韵"]}, self.projects, entities=entities)
        self.assertEqual("克制偏低女声", data["entities"]["actors"]["ACT-A"]["voice_profile"]["tone_notes"])
        self.assertEqual("亮屏", data["entities"]["props"]["PRP-PHONE"]["states"]["S0"])

        markup = Path(self.temp.name) / "scribble.png"
        markup.write_bytes(b"scribble")
        attached = attach_markup("demo", "ACT01-S01-START", markup, self.projects)

        data = load_manifest("demo", self.projects)
        data["units"]["ACT01-S01-START"].update({"versions": [{"version": "v1"}], "approved_version": "v1", "review_status": "approved"})
        save_manifest("demo", data, self.projects)

        units[0]["prompt"] = "人物锚更新"
        updated = sync_units("demo", units, {"01": ["新起势"]}, self.projects)
        shot = updated["units"]["ACT01-S01-START"]
        self.assertEqual([{"version": "v1"}], shot["versions"])
        self.assertEqual([attached], shot["aux_inputs"])
        self.assertTrue(shot["dirty"])
        self.assertIsNone(shot["approved_version"])
        self.assertEqual(["新起势"], updated["acts"]["01"]["visual_arc"])

    def test_entity_new_approved_version_marks_dependents_dirty_and_same_version_is_idempotent(self):
        self.lock()
        sync_units("demo", [
            {"id": "ENT-A", "layer": "entity", "kind": "image", "model": "seedream-5.5", "prompt": "人物"},
            {"id": "S1", "layer": "shot", "kind": "image", "model": "seedream-5.5", "prompt": "镜头", "refs": ["ENT-A"], "depends_on": ["ENT-A"]},
        ], projects_root=self.projects)
        ingest_bytes("demo", "ENT-A", b"face-v1", "face1.png", projects_root=self.projects)
        set_review("demo", "ENT-A", "approved", version="v1", projects_root=self.projects)
        ingest_bytes("demo", "S1", b"shot-v1", "shot1.png", projects_root=self.projects)
        set_review("demo", "S1", "approved", version="v1", projects_root=self.projects)

        # Re-approving the exact same entity v1 must NOT dirty downstream S1.
        set_review("demo", "ENT-A", "approved", version="v1", projects_root=self.projects)
        self.assertFalse(load_manifest("demo", self.projects)["units"]["S1"]["dirty"])

        # Uploading and approving a new entity v2 MUST dirty downstream S1 while preserving S1 versions.
        ingest_bytes("demo", "ENT-A", b"face-v2", "face2.png", projects_root=self.projects)
        updated = set_review("demo", "ENT-A", "approved", version="v2", projects_root=self.projects)
        self.assertTrue(updated["units"]["S1"]["dirty"])
        self.assertIsNone(updated["units"]["S1"]["approved_version"])
        self.assertEqual(1, len(updated["units"]["S1"]["versions"]))

    def test_phase4_requires_hero_all_shots_and_files_on_disk(self):
        self.lock()
        data = sync_units("demo", [
            {"id": "HERO-LOOKDEV", "layer": "hero", "kind": "image", "model": "seedream-5.5", "prompt": "hero"},
            {"id": "S1", "layer": "shot", "kind": "image", "model": "seedream-5.5", "prompt": "shot", "shot_order": 1},
        ], projects_root=self.projects)
        ready, blockers = phase4_status(data, project_root=self.projects / "demo")
        self.assertFalse(ready)
        self.assertIn("HERO-LOOKDEV", blockers)

        ingest_bytes("demo", "HERO-LOOKDEV", b"hero-bytes", "hero.png", projects_root=self.projects)
        set_review("demo", "HERO-LOOKDEV", "approved", version="v1", projects_root=self.projects)
        ingest_bytes("demo", "S1", b"shot-bytes", "s1.png", projects_root=self.projects)
        set_review("demo", "S1", "approved", version="v1", projects_root=self.projects)
        data = load_manifest("demo", self.projects)
        for unit in data["units"].values():
            unit["lint_status"] = "PASS"
        save_manifest("demo", data, self.projects)
        self.assertTrue(phase4_status(data, project_root=self.projects / "demo")[0])

        # Deleting the approved image on disk must block phase 4 immediately.
        (self.projects / "demo" / "assets" / "generated" / "S1_v1.png").unlink()
        ready_after, blockers_after = phase4_status(data, project_root=self.projects / "demo")
        self.assertFalse(ready_after)
        self.assertIn("S1:file-missing", blockers_after)

    def test_trial_act_00_unlocks_phase4_alone_while_act01_stays_locked(self):
        # AGENTS.md rule 8 "试片幕": one hardest shot registered as act 00 must unlock Stage 4 by itself
        # (video canary right after HERO-LOOKDEV) without relaxing the gate for the main act.
        self.lock()
        sync_units("demo", [
            {"id": "ENT-A", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-A", "act": "00", "kind": "image", "model": "seedream-5.5", "prompt": "人物"},
            {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "kind": "image", "model": "seedream-5.5", "prompt": "hero", "refs": ["ENT-A"]},
            {"id": "ACT00-S01-START", "layer": "shot", "act": "00", "shot_id": "ACT00-S01", "shot_order": 1, "keyframe_slot": "start", "kind": "image", "model": "seedream-5.5", "prompt": "试片", "refs": ["ENT-A"]},
            {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "keyframe_slot": "start", "kind": "image", "model": "seedream-5.5", "prompt": "正片", "refs": ["ENT-A"]},
        ], projects_root=self.projects)
        for uid in ("ENT-A", "HERO-LOOKDEV", "ACT00-S01-START"):
            ingest_bytes("demo", uid, uid.encode(), f"{uid}.png", projects_root=self.projects)
            set_review("demo", uid, "approved", version="v1", projects_root=self.projects)
        data = load_manifest("demo", self.projects)
        for uid in ("ENT-A", "HERO-LOOKDEV", "ACT00-S01-START"):
            data["units"][uid]["lint_status"] = "PASS"
        save_manifest("demo", data, self.projects)
        root = self.projects / "demo"
        self.assertEqual((True, []), phase4_status(data, project_root=root, act="00"))
        ready_main, blockers_main = phase4_status(data, project_root=root, act="01")
        self.assertFalse(ready_main)
        self.assertEqual(["ACT01-S01-START"], blockers_main)
        # Whole-film gate (no act filter) must still stay locked until every shot is approved.
        self.assertFalse(phase4_status(data, project_root=root)[0])

    def test_invalid_unit_id_and_upsert_entity_validation(self):
        self.lock()
        for bad_id in ("../escape", "bad/slash", "bad..dots", "trailing."):
            with self.assertRaises(ManifestError):
                sync_units("demo", [{"id": bad_id, "prompt": "x"}], projects_root=self.projects)
        updated = upsert_entity("demo", "spaces", "SPC-TAXI", {"name": "出租车", "master_asset": "ENT-TAXI-M", "angle_plates": ["ENT-TAXI-A"]}, self.projects)
        self.assertEqual(["ENT-TAXI-A"], updated["entities"]["spaces"]["SPC-TAXI"]["angle_plates"])


if __name__ == "__main__":
    unittest.main()
