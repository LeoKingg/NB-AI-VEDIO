from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.request
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import studio
from engine import reference_replica as rep_mod
from engine.ingest import ingest_bytes
from engine.manifest import init_project, load_manifest, lock_script, set_review, sync_units
from engine.production_prepare import _author_prompt, _source
from engine.reference_breakdown import save_breakdown
from engine.reference_replica import (
    build_replica_author_prompt,
    create_replica,
    get_replica,
    replica_action,
    replica_prompt_context,
)
from engine.script_workshop import get_workshop, workshop_action
from engine.server import export_bundle, make_server
from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_JSON
from tests.test_script_workshop_v2 import VALID_FULL_SCRIPT


class ReferenceReplicaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        init_project("rep", "原片复刻测试", platform="douyin-9x16", projects_root=self.projects)
        self.root = self.projects / "rep"
        self.ref_video = "reference/orig.mp4"
        (self.root / self.ref_video).write_bytes(b"fake-video")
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

    def test_create_replica_saves_intent_without_mechanical_placeholder_dump(self):
        original_script = (self.root / "01_script_pack.md").read_text(encoding="utf-8")
        res = create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            note="保留原片压抑后爆发的呼吸感，但主角换成老修表匠父女",
            overrides={"actor_swap": "老修表匠、女儿", "space_swap": "老巷修表铺", "dialogue_policy": "rewrite_same_beat"},
            projects_root=self.projects,
        )
        self.assertEqual("configured", res["status"])
        self.assertTrue(res["replica"]["enabled"])
        self.assertTrue(res["replica"]["organic_grouping"])
        self.assertEqual("保留原片压抑后爆发的呼吸感，但主角换成老修表匠父女", res["replica"]["note"])
        # Must NOT overwrite 01_script_pack.md with robotic '核心角色1' template text!
        self.assertEqual(original_script, (self.root / "01_script_pack.md").read_text(encoding="utf-8"))
        self.assertNotIn("核心角色1", original_script)
        self.assertIn("老修表匠父女", res["handoff_prompt"])

        # Verify author prompt contains full text-only breakdown intelligence & anti-mechanical instructions, ZERO image paths!
        prompt = build_replica_author_prompt(
            load_manifest("rep", self.projects)["project"],
            {"name": "抖音竖屏", "aspect_ratio": "9:16"},
            SAMPLE_BREAKDOWN_JSON,
            res["replica"],
        )
        self.assertIn("绝不机械照搬 30 个碎切流水账", prompt)
        self.assertIn("老修表匠父女", prompt)
        self.assertNotIn("frames/S01.jpg", prompt)

    def test_ai_authored_replica_flow_with_codex_produces_candidate_and_accepts(self):
        thread = str(uuid.uuid4())
        pool = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(pool.shutdown, wait=True)

        with (
            patch.dict(os.environ, {"CODEX_THREAD_ID": thread}),
            patch.object(rep_mod, "_bound_thread", return_value=thread),
            patch.object(rep_mod, "_codex_cli", return_value=Path("/trusted/codex")),
            patch.object(rep_mod, "read_chat_model", return_value="gpt-5"),
            patch.object(rep_mod, "generate_text", return_value=VALID_FULL_SCRIPT) as gen,
            patch.object(rep_mod, "WORKERS", new=pool),
        ):
            res = replica_action(
                {
                    "project": "rep",
                    "action": "generate",
                    "reference": self.ref_video,
                    "profile": "faithful",
                    "note": "忠实还原原片那种克制的家庭张力，零碎反应切合并成流畅连拍",
                },
                self.projects,
            )
            self.assertEqual("running", res["status"])
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                cur = get_workshop("rep", self.projects)
                if cur["active_job"]["status"] != "running":
                    break
                time.sleep(0.02)

        self.assertEqual("ready", cur["active_job"]["status"])
        self.assertTrue(cur["candidate_validation"]["ok"])
        prompt_used = gen.call_args.args[2]
        self.assertIn("零碎反应切合并成流畅连拍", prompt_used)
        self.assertNotIn("frames/S01.jpg", prompt_used)

        accepted = workshop_action(
            {"project": "rep", "action": "accept_candidate", "job_id": cur["active_job"]["job_id"]},
            self.projects,
        )
        self.assertEqual("accepted", accepted["active_job"]["status"])
        self.assertIn("油烟帘后", (self.root / "01_script_pack.md").read_text(encoding="utf-8"))

    def test_pure_text_guardrail_never_attaches_reference_frames_to_production_prepare(self):
        create_replica("rep", self.ref_video, profile="reskin", note="换赛博风", overrides={"actor_swap": "机械师"}, projects_root=self.projects)
        (self.root / "01_script_pack.md").write_text(VALID_FULL_SCRIPT, encoding="utf-8")
        lock_script("rep", self.projects)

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
        self.assertTrue(ctx["organic_grouping"])
        for shot in ctx["reference_shots"]:
            self.assertNotIn("frame_file", shot)

        source, images = _source(self.root, data, "shots", "01")
        self.assertIn("reference_replica", source)
        self.assertEqual(2, len(images))
        for img in images:
            self.assertNotIn("reference/breakdown", img.as_posix())
            self.assertIn("assets/generated", img.as_posix())

        shots_prompt = _author_prompt("shots", "01", source, "seedream-5.5")
        self.assertIn("原片复刻基准", shots_prompt)
        self.assertIn("不机械照搬原片误检或 1 秒碎切", shots_prompt)
        self.assertIn("严禁把原片帧写入 refs 或 aux_inputs", shots_prompt)

        video_prompt = _author_prompt("video", "01", source, "seedance-2.5")
        self.assertIn("有机归并为 4s–15s 流畅段或连拍段", video_prompt)
        self.assertIn("严禁引用或依赖任何原片视频帧", video_prompt)

    def test_cli_http_handoff_disable_bundle_and_cleanup(self):
        buf = io.StringIO()
        with patch("engine.manifest.PROJECTS_ROOT", self.projects), redirect_stdout(buf):
            code = studio.main(["init-replica", "rep", self.ref_video, "--profile", "faithful", "--note", "把结尾写得更安静"])
        self.assertEqual(0, code)
        out = json.loads(buf.getvalue())
        self.assertTrue(out["replica"]["enabled"])
        self.assertEqual("把结尾写得更安静", out["replica"]["note"])

        buf2 = io.StringIO()
        with patch("engine.manifest.PROJECTS_ROOT", self.projects), redirect_stdout(buf2):
            code2 = studio.main(["replica-status", "rep"])
        self.assertEqual(0, code2)
        self.assertEqual(2, len(json.loads(buf2.getvalue())["shot_map"]))

        # Without Codex, generate returns clean agent_handoff prompt and never dumps robotic template text.
        with patch("engine.reference_replica._bound_thread", return_value=None), patch("engine.reference_replica._codex_cli", return_value=None):
            handed = replica_action({"project": "rep", "action": "generate", "reference": self.ref_video, "note": "加强人物潜台词"}, self.projects)
        self.assertEqual("handoff", handed["status"])
        self.assertTrue(handed["needs_agent_handoff"])
        self.assertIn("加强人物潜台词", handed["handoff_prompt"])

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

        bundle = export_bundle("rep", projects_root=self.projects)
        with zipfile.ZipFile(bundle, "r") as zf:
            self.assertIn("reference_replica.json", zf.namelist())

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

        del_req = urllib.request.Request(
            f"{base}/api/delete-asset",
            data=json.dumps({"project": "rep", "file": self.ref_video}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(del_req) as resp:
            json.loads(resp.read().decode("utf-8"))
        self.assertIsNone(get_replica("rep", self.projects))
