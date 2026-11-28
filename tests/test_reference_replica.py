from __future__ import annotations

import io
import json
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import studio
from engine.ingest import ingest_bytes
from engine.manifest import init_project, load_manifest, lock_script, set_review, sync_units
from engine.production_prepare import _author_prompt, _source
from engine.reference_breakdown import save_breakdown
from engine.reference_replica import create_replica, get_replica, replica_action, replica_prompt_context
from engine.script_workshop import validate_script_pack
from engine.server import export_bundle, make_server
from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_JSON


class ReferenceReplicaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        init_project("rep", "原片复刻测试", platform="douyin-9x16", projects_root=self.projects)
        self.root = self.projects / "rep"
        self.ref_video = "reference/orig.mp4"
        (self.root / self.ref_video).write_bytes(b"fake-video")
        # Seed a real frame file inside breakdown to prove it is NEVER fed into production_prepare images!
        bd_payload = json.loads(json.dumps(SAMPLE_BREAKDOWN_JSON))
        bd_payload["shots"][0]["start_sec"] = 0.0
        bd_payload["shots"][0]["end_sec"] = 2.4
        bd_payload["shots"][0]["duration_sec"] = 2.4
        bd_payload["shots"][0]["frame_file"] = "reference/breakdown/fake/frames/S01.jpg"
        bd_payload["shots"][1]["start_sec"] = 2.4
        bd_payload["shots"][1]["end_sec"] = 7.4
        bd_payload["shots"][1]["duration_sec"] = 5.0
        bd_payload["shots"][1]["frame_file"] = "reference/breakdown/fake/frames/S02.jpg"
        (self.root / "reference/breakdown/fake/frames").mkdir(parents=True, exist_ok=True)
        (self.root / "reference/breakdown/fake/frames/S01.jpg").write_bytes(b"\xff\xd8ref1\xff\xd9")
        (self.root / "reference/breakdown/fake/frames/S02.jpg").write_bytes(b"\xff\xd8ref2\xff\xd9")
        save_breakdown("rep", self.ref_video, bd_payload, projects_root=self.projects, model="antigravity")

    def test_faithful_and_reskin_compile_p0_valid_replica_scripts_with_trim_notes(self):
        # 1. Faithful mode
        res = create_replica("rep", self.ref_video, profile="faithful", accept=True, projects_root=self.projects)
        self.assertEqual("ready", res["status"])
        replica = res["replica"]
        self.assertTrue(replica["enabled"])
        self.assertTrue(replica["pure_text_only"])
        self.assertEqual("faithful", replica["profile"])
        self.assertEqual(2, len(replica["shot_map"]))
        # S01 is 2.4s (<4s) -> recommended video duration clamped to 4s with explicit trim note.
        self.assertEqual(4, replica["shot_map"][0]["recommended_video_sec"])
        self.assertIn("裁至 2.40s", replica["shot_map"][0]["trim_note"])
        self.assertEqual("dolly-in", replica["shot_map"][1]["planned_camera_move"])

        script_text = (self.root / "01_script_pack.md").read_text(encoding="utf-8")
        qa = validate_script_pack(script_text, mode="original", target_act="01")
        self.assertTrue(qa["ok"], qa["p0"])
        self.assertIn("ACT01-S01", script_text)
        self.assertIn("ACT01-S02", script_text)
        self.assertIn("纯文本复刻护栏", script_text)

        # 2. Reskin mode overwrites unlocked script with swapped style/actors/space/props & silent dialogue policy
        res2 = create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            overrides={
                "style_override": "国漫三维电影渲染质感，柔和冷暖对比",
                "actor_swap": "白发修表师傅、年轻女儿",
                "space_swap": "雨夜老巷修表铺",
                "prop_swap": "旧怀表",
                "dialogue_policy": "silent",
            },
            accept=True,
            projects_root=self.projects,
        )
        self.assertEqual("reskin", res2["replica"]["profile"])
        reskin_script = (self.root / "01_script_pack.md").read_text(encoding="utf-8")
        qa2 = validate_script_pack(reskin_script, mode="original", target_act="01")
        self.assertTrue(qa2["ok"], qa2["p0"])
        self.assertIn("国漫三维电影渲染质感", reskin_script)
        self.assertIn("白发修表师傅", reskin_script)
        self.assertIn("雨夜老巷修表铺", reskin_script)
        self.assertIn("无台词（纯动作与实景音效）", reskin_script)

    def test_pure_text_guardrail_never_attaches_reference_frames_to_production_prepare(self):
        create_replica("rep", self.ref_video, profile="reskin", overrides={"actor_swap": "机械师"}, accept=True, projects_root=self.projects)
        lock_script("rep", self.projects)

        # Approve a clean project base and hero so _source collects project assets for shots stage.
        sync_units(
            "rep",
            [
                {"id": "ENT-MECH-FACE", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-01", "act": "00", "model": "seedream-5.5", "prompt": "纯灰底机械师角色卡"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "model": "seedream-5.5", "refs": ["ENT-MECH-FACE"], "prompt": "定调图"},
            ],
            {},
            self.projects,
            entities=[{"id": "ACT-01", "group": "actors", "name": "机械师", "anchors": ["ENT-MECH-FACE"]}],
        )
        for uid in ("ENT-MECH-FACE", "HERO-LOOKDEV"):
            ingest_bytes("rep", uid, f"{uid}-bytes".encode(), f"{uid}.png", projects_root=self.projects)
            set_review("rep", uid, "approved", version="v1", projects_root=self.projects)

        data = load_manifest("rep", self.projects)
        for uid in ("ENT-MECH-FACE", "HERO-LOOKDEV"):
            data["units"][uid]["lint_status"] = "PASS"
        ctx = replica_prompt_context(self.root)
        self.assertTrue(ctx["pure_text_only"])
        for shot in ctx["shot_map"]:
            self.assertNotIn("frame_file", shot)

        # Verify _source images contain ONLY approved project assets, NEVER any reference/breakdown frame!
        source, images = _source(self.root, data, "shots", "01")
        self.assertIn("reference_replica", source)
        self.assertEqual(2, len(images))
        for img in images:
            self.assertNotIn("reference/breakdown", img.as_posix())
            self.assertIn("assets/generated", img.as_posix())

        shots_prompt = _author_prompt("shots", "01", source, "seedream-5.5")
        self.assertIn("原片复刻硬约束", shots_prompt)
        self.assertIn("严禁把原片帧写入 refs 或 aux_inputs", shots_prompt)
        self.assertIn("ACT01-S01", shots_prompt)

        video_prompt = _author_prompt("video", "01", source, "seedance-2.5")
        self.assertIn("原片复刻硬约束", video_prompt)
        self.assertIn("严禁引用或依赖任何原片视频帧", video_prompt)

    def test_cli_http_handoff_disable_bundle_and_cleanup(self):
        # CLI init-replica & replica-status
        buf = io.StringIO()
        with patch("engine.manifest.PROJECTS_ROOT", self.projects), redirect_stdout(buf):
            code = studio.main(["init-replica", "rep", self.ref_video, "--profile", "faithful"])
        self.assertEqual(0, code)
        out = json.loads(buf.getvalue())
        self.assertTrue(out["replica"]["enabled"])

        buf2 = io.StringIO()
        with patch("engine.manifest.PROJECTS_ROOT", self.projects), redirect_stdout(buf2):
            code2 = studio.main(["replica-status", "rep"])
        self.assertEqual(0, code2)
        self.assertEqual(2, len(json.loads(buf2.getvalue())["shot_map"]))

        # Without Codex, polish returns agent_handoff prompt cleanly.
        with patch("engine.reference_replica._bound_thread", return_value=None), patch("engine.reference_replica._codex_cli", return_value=None):
            polished = replica_action({"project": "rep", "action": "polish"}, self.projects)
        self.assertEqual("handoff", polished["status"])
        self.assertTrue(polished["needs_agent_handoff"])
        self.assertIn("replica-status", polished["handoff_prompt"])

        # HTTP GET/POST /api/reference-replica + /api/state + bundle export + delete cleanup
        server = make_server("rep", "127.0.0.1", 0, projects_root=self.projects)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{port}"

        with urllib.request.urlopen(f"{base}/api/state?project=rep") as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(st["reference_replica"]["enabled"])

        with urllib.request.urlopen(f"{base}/api/reference-replica?project=rep") as resp:
            rep_get = json.loads(resp.read().decode("utf-8"))
        self.assertEqual("faithful", rep_get["profile"])

        bundle = export_bundle("rep", projects_root=self.projects)
        with zipfile.ZipFile(bundle, "r") as zf:
            self.assertIn("reference_replica.json", zf.namelist())

        # Disable replica via POST
        req = urllib.request.Request(
            f"{base}/api/reference-replica",
            data=json.dumps({"project": "rep", "action": "disable"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            disabled = json.loads(resp.read().decode("utf-8"))
        self.assertFalse(disabled["replica"]["enabled"])
        self.assertIsNone(replica_prompt_context(self.root))

        # Deleting reference video removes reference_replica.json cleanly
        del_req = urllib.request.Request(
            f"{base}/api/delete-asset",
            data=json.dumps({"project": "rep", "file": self.ref_video}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(del_req) as resp:
            json.loads(resp.read().decode("utf-8"))
        self.assertIsNone(get_replica("rep", self.projects))
