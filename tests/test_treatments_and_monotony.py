from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from engine.ingest import ingest_bytes
from engine.linter import lint_manifest
from engine.manifest import init_project, load_manifest, lock_script, sync_units
from engine.registry import load_treatment_archetypes
from engine.server import make_server
from engine.treatments import save_treatment_proposals, select_treatment
from engine.storage import ManifestError


class TreatmentsAndMonotonyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("demo_film", "测试短片", platform="cinema-16x9", image_model="nano-banana-2.1", projects_root=self.projects)
        (self.projects / "demo_film" / "01_script_pack.md").write_text(
            "# 测试\n- **全片固定风格句**：旧风格句\n\n真实剧情对白。\n",
            encoding="utf-8",
        )
        lock_script("demo_film", self.projects)

    def tearDown(self):
        self.temp.cleanup()

    def test_archetypes_load_and_have_jianying_music(self):
        archs = load_treatment_archetypes()
        self.assertGreaterEqual(len(archs), 6)
        for aid, item in archs.items():
            self.assertTrue(item.get("label_cn"), aid)
            self.assertTrue(item.get("feeling_pitch"), aid)
            self.assertTrue(item.get("jianying_music", {}).get("search_keywords_cn"), aid)

    def test_save_and_select_treatment_promotes_hero_and_locks_palette(self):
        proposals = [
            {
                "id": "T1",
                "archetype_id": "noir-pressure",
                "title": "冷峻逼近版",
                "feeling_summary": "暗夜压迫对峙感",
                "style_sentence": "冷峻悬疑电影质感，35mm高反差颗粒，冷青暗部配紧缩暖点。",
                "camera_plan_summary": "24mm低仰开场 -> 85mm偷窥 -> 35mm缓推",
            },
            {
                "id": "T2",
                "archetype_id": "intimate-realist",
                "title": "克制呼吸版",
                "feeling_summary": "贴身微手持生活流",
                "style_sentence": "当代写实电影质感，自然冷暖反差，35mm细颗粒。",
                "camera_plan_summary": "35mm贴身跟随 -> 50mm过肩 -> 85mm手部特写",
            },
        ]
        saved = save_treatment_proposals("demo_film", proposals, projects_root=self.projects)
        self.assertEqual(2, len(saved["proposals"]))

        m_after_save = load_manifest("demo_film", self.projects)
        self.assertIn("TREAT-T1-SAMPLE", m_after_save["units"])
        self.assertIn("TREAT-T2-SAMPLE", m_after_save["units"])

        ingest_bytes("demo_film", "TREAT-T1-SAMPLE", b"fake-t1-jpg", "t1.jpg", projects_root=self.projects)
        res = select_treatment("demo_film", "T1", mix_note="暗部保留但主角面部略提亮", projects_root=self.projects)
        self.assertEqual("T1", res["treatments"]["selected_id"])
        self.assertTrue(res["treatments"]["needs_mix_sample"])
        self.assertEqual("冷峻悬疑电影质感，35mm高反差颗粒，冷青暗部配紧缩暖点。", res["project"]["fixed_style_sentence"])
        self.assertEqual("冷峻悬疑电影质感，35mm高反差颗粒，冷青暗部配紧缩暖点。", res["project"]["style_layers"]["base_imaging_zh"])
        self.assertEqual("noir-pressure", res["project"]["director_palette"]["archetype_id"])
        self.assertTrue(res["project"]["jianying_music"]["search_keywords_cn"])

        # Batch 1 (G2-01): selecting a treatment MUST NOT forge an approved HERO-LOOKDEV automatically.
        m_final = load_manifest("demo_film", self.projects)
        self.assertNotIn("HERO-LOOKDEV", m_final["units"])

        with self.assertRaises(ManifestError):
            select_treatment("demo_film", "NON_EXISTENT", projects_root=self.projects)

    def test_cinematic_monotony_advisory_catches_50mm_locked_and_spares_varied_act(self):
        style = "当代写实电影质感，35mm彩色负片细颗粒。"
        # 1. Monotonous 5-shot act: all 50mm, all locked, no shot_tier: hero -> 3 P1 monotony advisories
        mono_units = [
            {
                "id": f"ACT01-S0{i}-START",
                "layer": "shot",
                "act": "01",
                "shot_id": f"ACT01-S0{i}",
                "shot_order": i,
                "keyframe_slot": "start",
                "model": "nano-banana-2.1",
                "planned_camera_move": "locked",
                "prompt": f"A 50mm eye-level medium shot inside the room {i}.",
                "prompt_cn": f"{style} 50mm中景{i}。",
            }
            for i in range(1, 6)
        ]
        sync_units("demo_film", mono_units, projects_root=self.projects)
        findings = lint_manifest(load_manifest("demo_film", self.projects), mode="plan")
        rule_ids = {f.rule_id for f in findings}
        self.assertIn("ADV-CINEMA-MONOTONY-CAMERA", rule_ids)
        self.assertIn("ADV-CINEMA-MONOTONY-FRAMING", rule_ids)
        self.assertIn("ADV-HERO-QUOTA-MISSING", rule_ids)

        # 2. Varied 5-shot act: mixed lens, mixed shot sizes, active moves, 20%+ hero tier -> 0 monotony advisories
        varied_units = [
            {
                "id": "ACT02-S01-START", "layer": "shot", "act": "02", "shot_id": "ACT02-S01", "shot_order": 1,
                "keyframe_slot": "start", "model": "nano-banana-2.1", "planned_camera_move": "crane",
                "shot_tier": "hero", "prompt": "24mm low-angle wide shot of the neon alley.", "prompt_cn": f"{style} 24mm广角低仰全景。",
            },
            {
                "id": "ACT02-S02-START", "layer": "shot", "act": "02", "shot_id": "ACT02-S02", "shot_order": 2,
                "keyframe_slot": "start", "model": "nano-banana-2.1", "planned_camera_move": "track",
                "prompt": "35mm medium shot behind blurred doorway.", "prompt_cn": f"{style} 35mm前景遮挡中景。",
            },
            {
                "id": "ACT02-S03-START", "layer": "shot", "act": "02", "shot_id": "ACT02-S03", "shot_order": 3,
                "keyframe_slot": "start", "model": "nano-banana-2.1", "planned_camera_move": "locked",
                "prompt": "50mm over-the-shoulder two-shot.", "prompt_cn": f"{style} 50mm过肩双人。",
            },
            {
                "id": "ACT02-S04-START", "layer": "shot", "act": "02", "shot_id": "ACT02-S04", "shot_order": 4,
                "keyframe_slot": "start", "model": "nano-banana-2.1", "planned_camera_move": "rack-focus",
                "shot_tier": "hero", "prompt": "85mm extreme close-up on trembling fingers.", "prompt_cn": f"{style} 85mm极特写移焦。",
            },
            {
                "id": "ACT02-S05-START", "layer": "shot", "act": "02", "shot_id": "ACT02-S05", "shot_order": 5,
                "keyframe_slot": "start", "model": "nano-banana-2.1", "planned_camera_move": "dolly-out",
                "prompt": "35mm full shot pulling back into night rain.", "prompt_cn": f"{style} 35mm拉远全景。",
            },
        ]
        init_project("varied_film", "多样镜头", platform="cinema-16x9", projects_root=self.projects)
        (self.projects / "varied_film" / "01_script_pack.md").write_text(f"# 2\n- **全片固定风格句**：{style}\n", encoding="utf-8")
        lock_script("varied_film", self.projects)
        sync_units("varied_film", varied_units, projects_root=self.projects)
        v_findings = lint_manifest(load_manifest("varied_film", self.projects), mode="plan")
        v_ids = {f.rule_id for f in v_findings}
        self.assertNotIn("ADV-CINEMA-MONOTONY-CAMERA", v_ids)
        self.assertNotIn("ADV-CINEMA-MONOTONY-FRAMING", v_ids)
        self.assertNotIn("ADV-HERO-QUOTA-MISSING", v_ids)

    def test_darkroom_http_treatments_select_and_state_exposes_archetypes(self):
        save_treatment_proposals(
            "demo_film",
            [{"id": "T1", "archetype_id": "warm-nostalgia"}, {"id": "T2", "archetype_id": "epic-kinetic"}],
            projects_root=self.projects,
        )
        server = make_server("demo_film", "127.0.0.1", 0, projects_root=self.projects)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{server.server_address[1]}"

        with opener.open(f"{base}/api/state?project=demo_film", timeout=3) as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertGreaterEqual(len(st.get("treatment_archetypes") or {}), 6)

        req = urllib.request.Request(
            f"{base}/api/treatments/select",
            data=json.dumps({"project": "demo_film", "selected_id": "T2", "mix_note": "高潮保留强逆光"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req, timeout=3) as resp:
            sel = json.loads(resp.read().decode("utf-8"))
        self.assertEqual("T2", sel["treatments"]["selected_id"])
        self.assertEqual("高潮保留强逆光", sel["treatments"]["mix_note"])


if __name__ == "__main__":
    unittest.main()
