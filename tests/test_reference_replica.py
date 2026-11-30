from __future__ import annotations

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
from engine.manifest import init_project, load_manifest
from engine.reference_breakdown import save_breakdown
from engine.reference_replica import (
    build_replica_author_prompt,
    create_replica,
    get_replica,
    replica_action,
    replica_prompt_context,
)
from engine.server import make_server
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
            overrides={"actor_swap": "老修表匠、女儿", "space_swap": "���巷修表铺", "dialogue_policy": "rewrite_same_beat"},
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

    def test_pure_text_guardrail_strips_reference_frames_from_prompt_context(self):
        create_replica(
            "rep",
            self.ref_video,
            profile="reskin",
            note="换赛博风",
            overrides={"actor_swap": "机械师"},
            projects_root=self.projects,
        )
        ctx = replica_prompt_context(self.root)
        self.assertTrue(ctx["pure_text_only"])
        self.assertTrue(ctx["organic_grouping"])
        self.assertEqual(2, ctx["reference_shot_count"])
        for shot in ctx["reference_shots"]:
            self.assertNotIn("frame_file", shot)

    def test_cli_http_handoff_disable_and_cleanup(self):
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
