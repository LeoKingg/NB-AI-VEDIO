from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine.doctor import _find_ffmpeg
from engine.ingest import attach_markup, ingest_bytes
from engine.manifest import init_project, load_manifest, lock_script, set_review, set_video_blind_audit, sync_units
from engine.qa_visual import build_video_qa_sheet, inspect_video_clip
from engine.runners import dreamina_runner, gflow_runner
from engine.services import run_and_persist_lint


class RunnersAndVideoQaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("run_demo", "执行器测试", platform="cinema-16x9", image_model="nano-banana-2.1", projects_root=self.projects)
        (self.projects / "run_demo" / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：测试风格\n", encoding="utf-8")
        lock_script("run_demo", self.projects)

    def tearDown(self):
        self.temp.cleanup()

    def test_gflow_runner_routes_single_vs_multi_ref_and_ingests_multi_candidates(self):
        sync_units(
            "run_demo",
            [
                {"id": "ENT-SPACE", "layer": "entity", "entity_group": "spaces", "entity_id": "SPC-1", "act": "00", "model": "nano-banana-2.1", "prompt": "Test space", "prompt_cn": "测试空间"},
                {"id": "ENT-ACTOR", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "act": "00", "model": "nano-banana-2.1", "prompt": "Test actor", "prompt_cn": "测试角色"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "model": "nano-banana-2.1", "refs": ["ENT-SPACE"], "prompt": "Test hero", "prompt_cn": "测试定调"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_tier": "hero", "model": "nano-banana-2.1", "refs": ["ENT-SPACE", "ENT-ACTOR"], "prompt": "Image 1 space, Image 2 actor", "prompt_cn": "图1空间图2角色"},
            ],
            projects_root=self.projects,
            entities=[
                {"id": "SPC-1", "group": "spaces", "name": "空间", "master_asset": "ENT-SPACE"},
                {"id": "ACT-1", "group": "actors", "name": "角色", "anchors": ["ENT-ACTOR"]},
            ],
        )

        # Dry run on HERO-LOOKDEV (1 ref -> auto) vs ACT01-S01-START (2 refs -> headed), both default count=2.
        dry = gflow_runner.run_flow_batch("run_demo", unit_ids=["HERO-LOOKDEV", "ACT01-S01-START"], dry_run=True, projects_root=self.projects)
        by_uid = {r["unit_id"]: r for r in dry["results"]}
        self.assertEqual("auto", by_uid["HERO-LOOKDEV"]["browser_visibility"])
        self.assertEqual(2, by_uid["HERO-LOOKDEV"]["count"])
        self.assertEqual("headed", by_uid["ACT01-S01-START"]["browser_visibility"])
        self.assertEqual(2, by_uid["ACT01-S01-START"]["count"])

        # Mocked real run on ENT-SPACE with count=3 writes 3 versions + remote media IDs.
        def fake_subproc(cmd, **kwargs):
            out_idx = cmd.index("--out") + 1
            out_dir = Path(cmd[out_idx])
            (out_dir / "img_1.png").write_bytes(b"png-cand-1")
            (out_dir / "img_2.png").write_bytes(b"png-cand-2")
            (out_dir / "img_3.png").write_bytes(b"png-cand-3")
            payload = {
                "project_id": "flow-proj-xyz",
                "images": [
                    {"media_name": "m-1", "workflow_id": "wf-1"},
                    {"media_name": "m-2", "workflow_id": "wf-2"},
                    {"media_name": "m-3", "workflow_id": "wf-3"},
                ],
            }
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

        with mock.patch("engine.runners.gflow_runner.subprocess.run", side_effect=fake_subproc):
            res = gflow_runner.run_flow_batch("run_demo", unit_ids=["ENT-SPACE"], count=3, projects_root=self.projects)
        self.assertEqual("flow-proj-xyz", res["gflow_project_id"])
        self.assertEqual(["v1", "v2", "v3"], res["results"][0]["ingested_versions"])
        m = load_manifest("run_demo", self.projects)
        self.assertEqual("m-2", m["units"]["ENT-SPACE"]["versions"][1]["remote"]["gflow_media_id"])
        self.assertEqual(res["batch_group"], m["units"]["ENT-SPACE"]["versions"][0]["batch_group"])

    def test_dreamina_runner_quote_gate_dedup_upload_and_polling(self):
        sync_units(
            "run_demo",
            [
                {"id": "ENT-ACTOR", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "act": "00", "model": "nano-banana-2.1", "prompt": "Actor", "prompt_cn": "角色"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "model": "nano-banana-2.1", "prompt": "Hero", "prompt_cn": "定调"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "model": "nano-banana-2.1", "refs": ["ENT-ACTOR"], "prompt": "Shot 1", "prompt_cn": "镜头1"},
            ],
            projects_root=self.projects,
            entities=[{"id": "ACT-1", "group": "actors", "name": "林晚", "anchors": ["ENT-ACTOR"]}],
        )
        for uid in ("ENT-ACTOR", "HERO-LOOKDEV", "ACT01-S01-START"):
            ingest_bytes("run_demo", uid, f"{uid}-bytes".encode(), f"{uid}.jpg", projects_root=self.projects)
            set_review("run_demo", uid, "approved", version="v1", projects_root=self.projects)
        lint_res = run_and_persist_lint("run_demo", mode="ready", projects_root=self.projects)
        self.assertEqual("PASS", lint_res["status"], lint_res)

        proj = self.projects / "run_demo"
        (proj / "shots").mkdir(parents=True, exist_ok=True)
        (proj / "shots" / "E01.md").write_text(
            "# E01\n"
            "| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |\n|---|---|---|---|---|---|---|\n"
            "| S01 | 5s | 对白 | 缓推 | 林晚 | 室内 | 林晚：你好 |\n\n"
            "<!-- 生成参考\nS01: first-frame=unit:ACT01-S01-START\n-->\n\n"
            "## S01\n\n基础视觉风格：测试风格\n"
            "分镜1：5秒，缓慢前推，林晚嘴唇随每个字清晰地一开一合说出“你好”。\n"
            "声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n",
            encoding="utf-8",
        )

        # Without confirm_ceiling and without quote_only -> quote_required, zero subprocess calls.
        req_res = dreamina_runner.run_dreamina_batch("run_demo", "shots/E01.md", act="01", projects_root=self.projects)
        self.assertEqual("quote_required", req_res["status"])

        # Pre-seed remote cache for ACT01-S01-START via sha256 to verify zero duplicate upload.
        m = load_manifest("run_demo", self.projects)
        m["units"]["ACT01-S01-START"]["versions"][0]["remote"] = {"dreamina_resource_id": "cached-res-1", "dreamina_canvas_id": "canvas-1"}
        m["project"]["dreamina_canvas_id"] = "canvas-1"
        from engine.project_state import save_manifest
        save_manifest("run_demo", m, self.projects)

        # Record independent read-only video blind audit PASS (required by G5-01 for 720p formal acts).
        set_video_blind_audit("run_demo", "shots/E01.md", "PASS", act="01", projects_root=self.projects)

        ff = _find_ffmpeg()
        called_cmds: list[list[str]] = []

        def fake_dc(dc_bin, args, env, *, timeout=180):
            called_cmds.append(args)
            if args[:3] == ["node", "create", "video"]:
                return 0, {"ok": True, "data": {"nodeId": "node-1", "operationRef": "op-1"}}, "{}", ""
            if args[:2] == ["node", "quote"]:
                return 0, {"ok": True, "data": {"credits": 40, "minimumCreditCeiling": 40}}, "{}", ""
            if args[:2] == ["node", "confirm"]:
                return 0, {"ok": True, "data": {"creditConfirmationToken": "tok-1"}}, "{}", ""
            if args[:2] == ["node", "run"]:
                return 0, {"ok": True, "data": {"operationRef": "op-1"}}, "{}", ""
            if args[:2] == ["operation", "status"]:
                return 0, {"ok": True, "data": {"status": "succeeded"}}, "{}", ""
            if args[:2] == ["node", "show"]:
                return 0, {"ok": True, "data": {"selectedResourceId": "vid-res-1"}}, "{}", ""
            if args[:2] == ["resource", "download"]:
                out_p = Path(args[args.index("--output") + 1])
                out_p.parent.mkdir(parents=True, exist_ok=True)
                if ff.get("found"):
                    subprocess.run(
                        [ff["path"], "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=1.5", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5", "-c:v", "libx264", "-c:a", "aac", str(out_p)],
                        check=True,
                        capture_output=True,
                    )
                else:
                    out_p.write_bytes(b"fake-mp4")
                return 0, {"ok": True}, "{}", ""
            raise AssertionError(f"Unexpected dreamina cmd: {args}")

        with mock.patch("engine.runners.dreamina_runner._run_dc", side_effect=fake_dc):
            quote_res = dreamina_runner.run_dreamina_batch("run_demo", "shots/E01.md", act="01", quote_only=True, projects_root=self.projects)
            self.assertEqual("live_quoted", quote_res["status"])
            self.assertEqual(40, quote_res["total_credits"])
            run_res = dreamina_runner.run_dreamina_batch(
                "run_demo",
                "shots/E01.md",
                act="01",
                confirm_ceiling=100,
                poll_interval=0.01,
                projects_root=self.projects,
            )
        self.assertEqual("succeeded", run_res["segments"][0]["status"])
        self.assertFalse(any(c[:2] == ["resource", "upload"] for c in called_cmds), "Should skip upload when sha256 is cached")

    def test_video_inspect_catches_black_tail_and_silence_plus_tail_and_voice_extract(self):
        ff = _find_ffmpeg()
        if not ff.get("found"):
            self.skipTest("ffmpeg not installed")
        ffmpeg = ff["path"]

        proj = self.projects / "run_demo"
        (proj / "out" / "E01").mkdir(parents=True, exist_ok=True)
        bad_clip = proj / "out" / "E01" / "S01.mp4"
        # 1.2s red video followed by 0.6s pure black tail + silent audio
        subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=red:s=320x180:d=1.2",
                "-f", "lavfi", "-i", "color=c=black:s=320x180:d=0.6",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1.8",
                "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
                "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-c:a", "aac", str(bad_clip),
            ],
            check=True,
        )
        qa = inspect_video_clip(bad_clip, expected_dur=1.8, expect_dialogue=True)
        codes = {item["code"] for item in qa["issues"]}
        self.assertEqual("FAIL", qa["status"])
        self.assertIn("tail_black_flash", codes)
        self.assertIn("silent_dialogue", codes)

        sheet = build_video_qa_sheet(bad_clip, proj / "exports" / "vqa.jpg", frames=3)
        self.assertTrue(Path(sheet["out_path"]).is_file())

        # Test extract_video_tail_frame & extract_actor_voice_anchor
        sync_units(
            "run_demo",
            [{"id": "ACT01-S02-START", "layer": "shot", "act": "01", "model": "nano-banana-2.1", "prompt": "Tail anchor", "prompt_cn": "尾帧"}],
            projects_root=self.projects,
            entities=[{"id": "ACT-1", "group": "actors", "name": "林晚"}],
        )
        tail_res = dreamina_runner.extract_video_tail_frame("run_demo", "out/E01/S01.mp4", "ACT01-S02-START", projects_root=self.projects)
        self.assertEqual("v1", tail_res["record"]["version"])
        voice_res = dreamina_runner.extract_actor_voice_anchor("run_demo", "out/E01/S01.mp4", "ACT-1", duration_sec=1.2, projects_root=self.projects)
        self.assertEqual("assets/audio/ACT-1_ref.wav", voice_res["ref_audio_path"])
        m = load_manifest("run_demo", self.projects)
        self.assertEqual("assets/audio/ACT-1_ref.wav", m["entities"]["actors"]["ACT-1"]["voice_profile"]["ref_audio_path"])

    def test_run_flow_includes_aux_inputs_as_i2i_reference(self):
        sync_units(
            "run_demo",
            [{"id": "ENT-HALL", "layer": "entity", "entity_group": "spaces", "entity_id": "SPC-1", "act": "00", "model": "nano-banana-2.1", "prompt": "Image 1 blueprint", "prompt_cn": "图1平面图"}],
            projects_root=self.projects,
            entities=[{"id": "SPC-1", "group": "spaces", "name": "空间", "master_asset": "ENT-HALL"}],
        )
        blueprint = Path(self.temp.name) / "blueprint.png"
        blueprint.write_bytes(b"fake-png-blueprint")
        rel_markup = attach_markup("run_demo", "ENT-HALL", blueprint, projects_root=self.projects)
        dry = gflow_runner.run_flow_batch("run_demo", unit_ids=["ENT-HALL"], dry_run=True, projects_root=self.projects)
        row = dry["results"][0]
        self.assertEqual("i2i", row["mode"])
        self.assertEqual("auto", row["browser_visibility"])
        self.assertEqual([rel_markup], row["aux_inputs"])
        self.assertEqual(1, len(row["refs"]))
        self.assertTrue(row["refs"][0].endswith("ENT-HALL_m1.png"))

    def test_run_flow_edit_from_enables_inplace_i2i_revision(self):
        sync_units(
            "run_demo",
            [{"id": "ENT-HALL", "layer": "entity", "entity_group": "spaces", "entity_id": "SPC-1", "act": "00", "model": "nano-banana-2.1", "prompt": "Edit Image 1", "prompt_cn": "编辑图1"}],
            projects_root=self.projects,
            entities=[{"id": "SPC-1", "group": "spaces", "name": "空间", "master_asset": "ENT-HALL"}],
        )
        ingest_bytes(
            "run_demo",
            "ENT-HALL",
            b"hall-v1-bytes",
            "hall_v1.jpg",
            projects_root=self.projects,
            channel="gflow",
            remote={"gflow_project_id": "p1", "gflow_media_id": "m1"},
        )
        dry = gflow_runner.run_flow_batch(
            "run_demo",
            unit_ids=["ENT-HALL"],
            edit_from="v1",
            flow_project_id="p1",
            dry_run=True,
            projects_root=self.projects,
        )
        row = dry["results"][0]
        self.assertEqual("i2i", row["mode"])
        self.assertEqual("auto", row["browser_visibility"])
        self.assertEqual("v1", row["edit_from"])
        self.assertTrue(row["refs"][0].endswith("ENT-HALL_v1.jpg"))

        # When local file is removed, falls back to remote gflow_media_id.
        (self.projects / "run_demo" / "assets" / "generated" / "ENT-HALL_v1.jpg").unlink()
        dry_remote = gflow_runner.run_flow_batch(
            "run_demo",
            unit_ids=["ENT-HALL"],
            edit_from="v1",
            flow_project_id="p1",
            dry_run=True,
            projects_root=self.projects,
        )
        self.assertEqual(["m1"], dry_remote["results"][0]["refs"])

    def test_dreamina_runner_m2v_substitutes_ref_aliases_and_live_quote(self):
        sync_units(
            "run_demo",
            [
                {"id": "ENT-SPACE", "layer": "entity", "entity_group": "spaces", "entity_id": "SPC-1", "act": "00", "model": "nano-banana-2.1", "prompt": "Space", "prompt_cn": "空间"},
                {"id": "ENT-ACTOR", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "act": "00", "model": "nano-banana-2.1", "prompt": "Actor", "prompt_cn": "角色"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "model": "nano-banana-2.1", "prompt": "Hero", "prompt_cn": "定调"},
                {"id": "PILOT-S01-ANCHOR", "layer": "shot", "act": "00", "shot_id": "PILOT-S01", "shot_order": 1, "model": "nano-banana-2.1", "refs": ["ENT-SPACE", "ENT-ACTOR"], "prompt": "Image 1 space Image 2 actor", "prompt_cn": "图1空间图2角色"},
            ],
            projects_root=self.projects,
            entities=[
                {"id": "SPC-1", "group": "spaces", "name": "面馆", "master_asset": "ENT-SPACE"},
                {"id": "ACT-1", "group": "actors", "name": "林秀兰", "anchors": ["ENT-ACTOR"]},
            ],
        )
        for uid in ("ENT-SPACE", "ENT-ACTOR", "HERO-LOOKDEV", "PILOT-S01-ANCHOR"):
            ingest_bytes("run_demo", uid, f"{uid}-bytes".encode(), f"{uid}.jpg", projects_root=self.projects)
            set_review("run_demo", uid, "approved", version="v1", projects_root=self.projects)
        lint_res = run_and_persist_lint("run_demo", mode="ready", projects_root=self.projects)
        self.assertEqual("PASS", lint_res["status"], lint_res)

        proj = self.projects / "run_demo"
        (proj / "shots").mkdir(parents=True, exist_ok=True)
        (proj / "shots" / "E00.md").write_text(
            "# E00\n"
            "| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |\n|---|---|---|---|---|---|---|\n"
            "| P01 | 10s | 试片 | 缓推 | 林秀兰 | 面馆 | 林秀兰：你好 |\n\n"
            "<!-- 生成参考\nP01: --ref shot=unit:PILOT-S01-ANCHOR --ref mom=unit:ENT-ACTOR\n-->\n\n"
            "## P01\n\n基础视觉风格：测试风格\n"
            "以{{shot}}为组合首帧，以{{mom}}为人物。\n"
            "分镜1：10秒，缓慢前推，林秀兰嘴唇随每个字清晰地一开一合说出“你好”。\n"
            "声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n",
            encoding="utf-8",
        )

        called_cmds: list[list[str]] = []

        def fake_dc(dc_bin, args, env, *, timeout=180):
            called_cmds.append(args)
            if args[:2] == ["resource", "upload"]:
                name = args[args.index("--name") + 1]
                rid = "res-shot-1" if "PILOT" in name else "res-actor-2"
                return 0, {"ok": True, "data": {"resourceId": rid}}, "{}", ""
            if args[:3] == ["node", "create", "video"]:
                return 0, {"ok": True, "data": {"nodeId": "node-q-1"}}, "{}", ""
            if args[:2] == ["node", "quote"]:
                return 0, {"ok": True, "data": {"credits": 60, "minimumCreditCeiling": 60}}, "{}", ""
            raise AssertionError(f"Unexpected dreamina cmd: {args}")

        with mock.patch("engine.runners.dreamina_runner._run_dc", side_effect=fake_dc):
            res = dreamina_runner.run_dreamina_batch(
                "run_demo",
                "shots/E00.md",
                act="00",
                canvas_id="canvas-existing-1",
                live_quote=True,
                projects_root=self.projects,
            )

        self.assertEqual("live_quoted", res["status"])
        self.assertEqual("canvas-existing-1", res["dreamina_canvas_id"])
        self.assertEqual("quoted", res["segments"][0]["status"])
        self.assertEqual(60, res["segments"][0]["quote"]["credits"])

        create_cmds = [c for c in called_cmds if c[:3] == ["node", "create", "video"]]
        self.assertEqual(1, len(create_cmds))
        create_cmd = create_cmds[0]
        self.assertNotIn("--run", create_cmd)
        self.assertNotIn("--credit-ceiling", create_cmd)
        prompt_arg = create_cmd[create_cmd.index("--prompt") + 1]
        self.assertIn("{{res:res-shot-1}}", prompt_arg)
        self.assertIn("{{res:res-actor-2}}", prompt_arg)
        self.assertNotIn("{{shot}}", prompt_arg)
        self.assertNotIn("{{mom}}", prompt_arg)

        quote_cmds = [c for c in called_cmds if c[:2] == ["node", "quote"]]
        self.assertEqual(1, len(quote_cmds))
        self.assertEqual("seedance_2.0_mini", dreamina_runner._map_dreamina_model({"project": {"default_video_model": "seedance-2.0"}}, None))

        # Re-running with confirm_ceiling reuses node-q-1 via node confirm + node run without creating a duplicate node.
        ff = _find_ffmpeg()
        reuse_cmds: list[list[str]] = []

        def fake_dc_reuse(dc_bin, args, env, *, timeout=180):
            reuse_cmds.append(args)
            if args[:2] == ["node", "confirm"]:
                return 0, {"ok": True, "data": {"creditConfirmationToken": "tok-once"}}, "{}", ""
            if args[:2] == ["node", "run"]:
                return 0, {"ok": True, "data": {"operationRef": "op-reuse-1"}}, "{}", ""
            if args[:2] == ["operation", "status"]:
                return 0, {"ok": True, "data": {"status": "succeeded"}}, "{}", ""
            if args[:2] == ["node", "show"]:
                return 0, {"ok": True, "data": {"selectedResourceId": "vid-res-reuse"}}, "{}", ""
            if args[:2] == ["resource", "download"]:
                out_p = Path(args[args.index("--output") + 1])
                out_p.parent.mkdir(parents=True, exist_ok=True)
                if ff.get("found"):
                    subprocess.run(
                        [ff["path"], "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=1.5", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5", "-c:v", "libx264", "-c:a", "aac", str(out_p)],
                        check=True,
                        capture_output=True,
                    )
                else:
                    out_p.write_bytes(b"fake-mp4")
                return 0, {"ok": True}, "{}", ""
            raise AssertionError(f"Unexpected reuse cmd: {args}")

        with mock.patch("engine.runners.dreamina_runner._run_dc", side_effect=fake_dc_reuse):
            run_res = dreamina_runner.run_dreamina_batch(
                "run_demo",
                "shots/E00.md",
                act="00",
                confirm_ceiling=100,
                poll_interval=0.01,
                projects_root=self.projects,
            )
        self.assertEqual("succeeded", run_res["segments"][0]["status"])
        self.assertFalse(any(c[:3] == ["node", "create", "video"] for c in reuse_cmds))
        confirm_cmds = [c for c in reuse_cmds if c[:2] == ["node", "confirm"]]
        run_cmds = [c for c in reuse_cmds if c[:2] == ["node", "run"]]
        self.assertEqual(1, len(confirm_cmds))
        self.assertIn("node-q-1", confirm_cmds[0])
        self.assertEqual(1, len(run_cmds))
        self.assertIn("tok-once", run_cmds[0])
        m_after = load_manifest("run_demo", self.projects)
        self.assertEqual({}, m_after["project"].get("dreamina_quoted_nodes"))


if __name__ == "__main__":
    unittest.main()
