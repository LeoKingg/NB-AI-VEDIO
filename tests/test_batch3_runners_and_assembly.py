from __future__ import annotations

import importlib.util
import json
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine.doctor import _find_ffmpeg
from engine.ingest import ingest_bytes
from engine.manifest import (
    ManifestError,
    init_project,
    load_manifest,
    lock_script,
    phase4_status,
    register_video_clip_version,
    save_manifest,
    select_video_clip_version,
    set_review,
    set_video_blind_audit,
    set_video_review,
    sync_units,
)
from engine.post_assembly import assemble_episode
from engine.qa_visual import probe_video_meta
from engine.runners import dreamina_runner, gflow_runner
from engine.services import run_and_persist_lint
from engine.storage import REPO_ROOT
from engine.treatments import save_treatment_proposals, select_treatment


def _load_jy_template_module():
    tpl_path = REPO_ROOT / "skills/cli-runners/references/build_jianying_draft_template.py"
    spec = importlib.util.spec_from_file_location("build_jianying_draft_template", tpl_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_fake_png_bytes(width: int, height: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + b"\x00\x00\x00\x00"


class Batch3RunnersAndAssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"

    def tearDown(self):
        self.temp.cleanup()

    def test_gflow_wave_scheduling_strict_ref_and_post_approval_upscale_2k(self):
        slug = "b3_flow"
        init_project(
            slug,
            "波次与升频测试",
            platform="cinema-16x9",
            budget_track="paid_hq",
            image_model="nano-banana-2.1",
            projects_root=self.projects,
        )
        (self.projects / slug / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：写实胶片质感\n", encoding="utf-8")
        lock_script(slug, self.projects)

        sync_units(
            slug,
            [
                {"id": "ENT-ACTOR", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "asset_tier": "A", "act": "00", "model": "nano-banana-2.1", "prompt": "写实胶片质感, actor base", "prompt_cn": "角色底座"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "model": "nano-banana-2.1", "refs": ["ENT-ACTOR"], "prompt": "写实胶片质感, Image 1 hero frame", "prompt_cn": "定调帧"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "keyframe_slot": "start", "shot_tier": "hero", "model": "nano-banana-2.1", "refs": ["ENT-ACTOR"], "prompt": "写实胶片质感, Image 1 start frame", "prompt_cn": "首帧"},
                {"id": "ACT01-S01-END", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "keyframe_slot": "end", "shot_tier": "standard", "model": "nano-banana-2.1", "refs": ["ACT01-S01-START"], "prompt": "Image 1 end frame", "prompt_cn": "尾帧"},
                {"id": "ACT01-S02-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S02", "asset_tier": "B", "shot_function": "transition", "model": "nano-banana-2.1", "prompt": "写实胶片质感, B-roll transition", "prompt_cn": "纯氛围转场"},
            ],
            projects_root=self.projects,
            entities=[{"id": "ACT-1", "group": "actors", "name": "林晚", "tier": "A", "anchors": ["ENT-ACTOR"]}],
        )

        # Inline --upscale-2k in run_flow_batch is banned (G2-06).
        with self.assertRaises(ManifestError):
            gflow_runner.run_flow_batch(slug, unit_ids=["ENT-ACTOR"], upscale_2k=True, dry_run=True, projects_root=self.projects)

        # Single-unit run with unapproved upstream ref is strictly blocked.
        with self.assertRaises(ManifestError):
            gflow_runner.run_flow_batch(slug, unit_ids=["ACT01-S01-START"], projects_root=self.projects)

        # Approve ENT-ACTOR and HERO-LOOKDEV at 1K.
        for uid in ("ENT-ACTOR", "HERO-LOOKDEV"):
            ingest_bytes(slug, uid, _make_fake_png_bytes(1280, 720) + uid.encode(), f"{uid}.png", projects_root=self.projects, remote={"gflow_media_id": f"m-{uid}"})
            set_review(slug, uid, "approved", version="v1", projects_root=self.projects)
        run_and_persist_lint(slug, mode="ready", projects_root=self.projects)

        # Wave scheduling (G4-05): act 01 runs ready START & B-tier while deferring END waiting on START approval.
        def fake_gflow(cmd, **kwargs):
            if cmd[1:3] == ["image", "upscale"]:
                out_f = Path(cmd[cmd.index("--out-file") + 1])
                out_f.write_bytes(_make_fake_png_bytes(2560, 1440) + b"-2k")
                return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true}', stderr="")
            out_dir = Path(cmd[cmd.index("--out") + 1])
            (out_dir / "c1.png").write_bytes(_make_fake_png_bytes(1280, 720) + b"-cand-1")
            (out_dir / "c2.png").write_bytes(_make_fake_png_bytes(1280, 720) + b"-cand-2")
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps({"project_id": "fp-1", "images": [{"media_name": "m-c1"}, {"media_name": "m-c2"}]}),
                stderr="",
            )

        with mock.patch("engine.runners.gflow_runner.subprocess.run", side_effect=fake_gflow):
            wave_res = gflow_runner.run_flow_batch(slug, act="01", count=2, projects_root=self.projects)

        deferred_ids = [d["unit_id"] for d in wave_res["deferred"]]
        ran_by_id = {r["unit_id"]: r for r in wave_res["results"]}
        self.assertIn("ACT01-S01-END", deferred_ids)
        self.assertIn("ACT01-S01-START", ran_by_id)
        self.assertEqual("ok", ran_by_id["ACT01-S01-START"]["status"], ran_by_id["ACT01-S01-START"])
        self.assertEqual(["v1", "v2"], ran_by_id["ACT01-S01-START"]["ingested_versions"])

        # Post-approval 2K upscale rejects unapproved unit.
        with self.assertRaises(ManifestError):
            gflow_runner.upscale_unit_2k(slug, "ACT01-S01-START", projects_root=self.projects)

        # Approve START & END (leave B-tier ACT01-S02-START unapproved to verify G5-S4 exemption).
        set_review(slug, "ACT01-S01-START", "approved", version="v2", projects_root=self.projects)
        ingest_bytes(slug, "ACT01-S01-END", _make_fake_png_bytes(1280, 720), "end.png", projects_root=self.projects)
        set_review(slug, "ACT01-S01-END", "approved", version="v1", projects_root=self.projects)
        run_and_persist_lint(slug, mode="ready", projects_root=self.projects)

        # In paid_hq track, Gate-3 requires 2K on HERO-LOOKDEV, A-tier entities, and hero shots (G4-S1).
        ready_before, blockers_before = phase4_status(load_manifest(slug, self.projects), project_root=self.projects / slug, act="01")
        self.assertFalse(ready_before)
        self.assertIn("HERO-LOOKDEV:needs-2k-upscale", blockers_before)
        self.assertIn("ENT-ACTOR:needs-2k-upscale", blockers_before)
        self.assertIn("ACT01-S01-START:needs-2k-upscale", blockers_before)
        self.assertNotIn("ACT01-S02-START", blockers_before)

        # Reject upscaling unselected version v1 when v2 is approved.
        with self.assertRaises(ManifestError):
            gflow_runner.upscale_unit_2k(slug, "ACT01-S01-START", version="v1", projects_root=self.projects)

        # Upscale approved versions to 2K (mocked offline) -> unlocks paid_hq Gate-3!
        with mock.patch("engine.runners.gflow_runner.subprocess.run", side_effect=fake_gflow):
            for uid in ("ENT-ACTOR", "HERO-LOOKDEV", "ACT01-S01-START"):
                up_res = gflow_runner.upscale_unit_2k(slug, uid, projects_root=self.projects)
                self.assertEqual("2K", up_res["resolution"])
        ready_after, blockers_after = phase4_status(load_manifest(slug, self.projects), project_root=self.projects / slug, act="01")
        self.assertTrue(ready_after, blockers_after)

        # Model ref limit check (G4-S2).
        with self.assertRaises(ManifestError):
            gflow_runner._check_model_ref_limit("ACT01-S01-START", {"model": "seedream-5.5"}, {}, 11, None)

    def test_dreamina_mapping_slots_ratio_resume_versioning_and_smart_extracts(self):
        slug = "b3_dream"
        init_project(slug, "出片器测试", platform="cinema-239x1", budget_track="free_preview", projects_root=self.projects)
        (self.projects / slug / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：测试风格\n", encoding="utf-8")
        lock_script(slug, self.projects)

        # Model mapping regression check (G5-02): no duplicate-key overwrite!
        m_cfg = load_manifest(slug, self.projects)
        self.assertEqual("seedance_2.0_mini", dreamina_runner._map_dreamina_model(m_cfg, "seedance-2.0"))
        self.assertEqual("seedance_2.0", dreamina_runner._map_dreamina_model(m_cfg, "seedance-2.0-pro"))
        self.assertEqual("Seedance_2.5_draft", dreamina_runner._map_dreamina_model(m_cfg, "seedance-2.5-draft"))
        self.assertEqual("seedance_2.5_flash", dreamina_runner._map_dreamina_model(m_cfg, "seedance-2.5-flash"))
        self.assertEqual("21:9", dreamina_runner._resolve_platform_ratio(m_cfg))
        self.assertEqual("480p", dreamina_runner._resolve_video_resolution(m_cfg, "00", None))
        self.assertEqual("720p", dreamina_runner._resolve_video_resolution(m_cfg, "01", None))
        self.assertEqual("1080p", dreamina_runner._resolve_video_resolution(m_cfg, "01", "1080p"))

        # Slot cap & cross-aspect-ratio check (G5-S2).
        vert_png = self.projects / slug / "assets" / "vert.png"
        vert_png.parent.mkdir(parents=True, exist_ok=True)
        vert_png.write_bytes(_make_fake_png_bytes(540, 960))
        warns = dreamina_runner._validate_video_ref_slots_and_ratios(
            "S01",
            "seedance_2.5",
            "21:9",
            [{"abs_path": str(vert_png), "rel": "assets/vert.png"}],
            None,
            strict_ratio=False,
        )
        self.assertEqual(1, len(warns))
        with self.assertRaises(ManifestError):
            dreamina_runner._validate_video_ref_slots_and_ratios(
                "S01",
                "seedance_2.5",
                "21:9",
                [{"abs_path": str(vert_png), "rel": "assets/vert.png"}],
                None,
                strict_ratio=True,
            )
        too_many_audio = [{"abs_path": f"a{i}.wav", "rel": f"a{i}.wav"} for i in range(6)]
        with self.assertRaises(ManifestError):
            dreamina_runner._validate_video_ref_slots_and_ratios("S01", "seedance_2.5_flash", "16:9", too_many_audio, None)

        # Set up approved units for offline resume & v1/v2 versioning test (G5-S1, G5-02).
        sync_units(
            slug,
            [
                {"id": "ENT-ACTOR", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-1", "act": "00", "model": "nano-banana-2.1", "prompt": "A", "prompt_cn": "A"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "model": "nano-banana-2.1", "prompt": "H", "prompt_cn": "H"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "keyframe_slot": "start", "model": "nano-banana-2.1", "refs": ["ENT-ACTOR"], "prompt": "S", "prompt_cn": "S"},
                {"id": "ACT01-S01-END", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "keyframe_slot": "end", "model": "nano-banana-2.1", "refs": ["ACT01-S01-START"], "prompt": "E", "prompt_cn": "E"},
            ],
            projects_root=self.projects,
            entities=[{"id": "ACT-1", "group": "actors", "name": "林晚", "anchors": ["ENT-ACTOR"]}],
        )
        for uid in ("ENT-ACTOR", "HERO-LOOKDEV", "ACT01-S01-START", "ACT01-S01-END"):
            ingest_bytes(slug, uid, _make_fake_png_bytes(1280, 540), f"{uid}.png", projects_root=self.projects)
            set_review(slug, uid, "approved", version="v1", projects_root=self.projects)
        run_and_persist_lint(slug, mode="ready", projects_root=self.projects)
        m = load_manifest(slug, self.projects)
        m["project"]["dreamina_canvas_id"] = "canvas-b3"
        m["units"]["ACT01-S01-START"]["versions"][0]["remote"] = {"dreamina_resource_id": "r-start", "dreamina_canvas_id": "canvas-b3"}
        m["units"]["ACT01-S01-END"]["versions"][0]["remote"] = {"dreamina_resource_id": "r-end", "dreamina_canvas_id": "canvas-b3"}
        save_manifest(slug, m, self.projects)

        proj = self.projects / slug
        (proj / "shots").mkdir(parents=True, exist_ok=True)
        (proj / "shots" / "E01.md").write_text(
            "# E01\n"
            "| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |\n|---|---|---|---|---|---|---|\n"
            "| S01 | 5s | 开场 | 缓推 | 林晚 | 客厅 | 林晚：走吧 |\n\n"
            "<!-- 生成参考\nS01: first-frame=unit:ACT01-S01-START last-frame=unit:ACT01-S01-END\n-->\n\n"
            "## S01\n\n基础视觉风格：测试风格\n"
            "分镜1：5秒，缓慢前推，林晚开口说“走吧”。\n"
            "声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n",
            encoding="utf-8",
        )
        set_video_blind_audit(slug, "shots/E01.md", "PASS", act="01", projects_root=self.projects)

        ff = _find_ffmpeg()
        called_cmds: list[list[str]] = []

        def fake_dc(dc_bin, args, env, *, timeout=180):
            called_cmds.append(args)
            if args[:3] == ["node", "create", "video"]:
                return 0, {"ok": True, "data": {"nodeId": "node-b3"}}, "{}", ""
            if args[:2] == ["node", "quote"]:
                return 0, {"ok": True, "data": {"credits": 30, "minimumCreditCeiling": 30}}, "{}", ""
            if args[:2] == ["node", "confirm"]:
                return 0, {"ok": True, "data": {"creditConfirmationToken": "tok-b3"}}, "{}", ""
            if args[:2] == ["node", "run"]:
                return 0, {"ok": True, "data": {"operationRef": "op-b3"}}, "{}", ""
            if args[:2] == ["operation", "status"]:
                return 0, {"ok": True, "data": {"status": "succeeded"}}, "{}", ""
            if args[:2] == ["node", "show"]:
                return 0, {"ok": True, "data": {"selectedResourceId": "vid-b3"}}, "{}", ""
            if args[:2] == ["resource", "download"]:
                out_p = Path(args[args.index("--output") + 1])
                out_p.parent.mkdir(parents=True, exist_ok=True)
                if ff.get("found"):
                    subprocess.run(
                        [ff["path"], "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=1.2", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2", "-c:v", "libx264", "-c:a", "aac", str(out_p)],
                        check=True,
                        capture_output=True,
                    )
                else:
                    out_p.write_bytes(b"mp4-data")
                return 0, {"ok": True}, "{}", ""
            raise AssertionError(f"Unexpected cmd: {args}")

        with mock.patch("engine.runners.dreamina_runner._run_dc", side_effect=fake_dc):
            q1 = dreamina_runner.run_dreamina_batch(slug, "shots/E01.md", act="01", quote_only=True, projects_root=self.projects)
            self.assertEqual("live_quoted", q1["status"])
            # First-last-frame explicit flags passed cleanly (G5-02).
            create_cmd = next(c for c in called_cmds if c[:3] == ["node", "create", "video"])
            self.assertIn("--first-frame", create_cmd)
            self.assertIn("--last-frame", create_cmd)

            r1 = dreamina_runner.run_dreamina_batch(slug, "shots/E01.md", act="01", confirm_ceiling=60, poll_interval=0.01, projects_root=self.projects)
            self.assertEqual("v1", r1["segments"][0]["version"])
            self.assertTrue((proj / "out/E01/S01_v1.mp4").is_file())

            # Re-running with identical prompt/sig skips cleanly without charging again (G5-S1).
            called_cmds.clear()
            r2 = dreamina_runner.run_dreamina_batch(slug, "shots/E01.md", act="01", confirm_ceiling=60, poll_interval=0.01, projects_root=self.projects)
            self.assertEqual("skipped_already_completed", r2["segments"][0]["status"])
            self.assertFalse(any(c[:2] == ["node", "run"] for c in called_cmds))

            # Explicit force_resubmit produces v2 without overwriting v1 (G5-02).
            dreamina_runner.run_dreamina_batch(slug, "shots/E01.md", act="01", quote_only=True, projects_root=self.projects)
            r3 = dreamina_runner.run_dreamina_batch(slug, "shots/E01.md", act="01", confirm_ceiling=60, force_resubmit=True, poll_interval=0.01, projects_root=self.projects)
            self.assertEqual("v2", r3["segments"][0]["version"])
            self.assertTrue((proj / "out/E01/S01_v1.mp4").is_file())
            self.assertTrue((proj / "out/E01/S01_v2.mp4").is_file())

        # Smart tail extraction avoids black tail & enforces max 2-gen relay (G5-03).
        if ff.get("found"):
            ffmpeg = ff["path"]
            tail_vid = proj / "out" / "E01" / "TAIL_SRC.mp4"
            subprocess.run(
                [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=white:s=320x180:d=1.0",
                    "-f", "lavfi", "-i", "color=c=black:s=320x180:d=0.25",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1.25",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
                    "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-c:a", "aac", str(tail_vid),
                ],
                check=True,
            )
            t_res = dreamina_runner.extract_video_tail_frame(slug, "out/E01/TAIL_SRC.mp4", "ACT01-S02-START", projects_root=self.projects)
            self.assertFalse(t_res["is_dark_warning"])
            self.assertLess(t_res["selected_offset_sec"], -0.20)
            self.assertEqual(1, t_res["tail_chain_depth"])

            # Seed chain depth=2 and verify 3rd hop is blocked.
            m_chain = load_manifest(slug, self.projects)
            m_chain["project"].setdefault("tail_extract_chains", {})["out/E01/TAIL_SRC.mp4"] = 2
            save_manifest(slug, m_chain, self.projects)
            with self.assertRaises(ManifestError):
                dreamina_runner.extract_video_tail_frame(slug, "out/E01/TAIL_SRC.mp4", "ACT01-S03-START", projects_root=self.projects)

            # Voice extraction strict QA rejects silent clip & preserves backup on loud clip.
            with self.assertRaises(ManifestError):
                dreamina_runner.extract_actor_voice_anchor(slug, "out/E01/TAIL_SRC.mp4", "ACT-1", duration_sec=1.0, strict_qa=True, projects_root=self.projects)
            v_res1 = dreamina_runner.extract_actor_voice_anchor(slug, "out/E01/S01_v1.mp4", "ACT-1", duration_sec=1.0, strict_qa=True, projects_root=self.projects)
            v_res2 = dreamina_runner.extract_actor_voice_anchor(slug, "out/E01/S01_v2.mp4", "ACT-1", duration_sec=1.0, strict_qa=True, projects_root=self.projects)
            self.assertEqual("PASS", v_res1["audio_qa"]["status"])
            self.assertTrue((proj / v_res2["versioned_path"]).is_file())

    def test_composite_dirty_scenario_assembly_and_vertical_jianying_anti_overwrite(self):
        ff = _find_ffmpeg()
        if not ff.get("found"):
            self.skipTest("ffmpeg not installed")
        ffmpeg = ff["path"]

        jy_mod = _load_jy_template_module()
        # Cross-platform path & canvas checks (G6-03)
        self.assertIn("Movies", str(jy_mod.default_draft_root("darwin")))
        self.assertIn("JianyingPro", str(jy_mod.default_draft_root("win32")))
        self.assertEqual((1920, 1080), (jy_mod.resolve_canvas_spec({"project": {"platform": "cinema-16x9"}})["width"], jy_mod.resolve_canvas_spec({"project": {"platform": "cinema-16x9"}})["height"]))
        self.assertEqual((2560, 1080), (jy_mod.resolve_canvas_spec({"project": {"platform": "cinema-239x1"}})["width"], jy_mod.resolve_canvas_spec({"project": {"platform": "cinema-239x1"}})["height"]))

        slug = "dirty_vert_9x16"
        init_project(slug, "竖屏复合脏测", platform="douyin-9x16", projects_root=self.projects)
        proj = self.projects / slug
        (proj / "01_script_pack.md").write_text(
            "# 竖屏复合脏测\n"
            "- **全片固定风格句**：写实夜戏暖光\n\n"
            "## 第一幕\n"
            "- 林晚：“去赤龙山吧。”\n"
            "- 陈默：“别再重蹈覆辙。”\n"
            "- 林晚：“今晚必须做个了断。”\n",
            encoding="utf-8",
        )
        lock_script(slug, self.projects)
        save_treatment_proposals(
            slug,
            [{"id": "T1", "archetype_id": "intimate-realist"}, {"id": "T2", "archetype_id": "noir-pressure"}],
            projects_root=self.projects,
        )
        select_treatment(slug, "T1", projects_root=self.projects)

        (proj / "shots").mkdir(parents=True, exist_ok=True)
        (proj / "shots" / "E01.md").write_text(
            "# E01\n"
            "<!-- 字幕正字: 吃龙山->赤龙山; 重倒覆辙->重蹈覆辙 -->\n"
            "| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |\n"
            "|---|---|---|---|---|---|---|\n"
            "| S01 | 4s | 开场对峙 | 缓推 | 林晚 | 走廊 | 林晚：去赤龙山吧。 |\n"
            "| S02 | 6s | 高潮连拍反转 | 跟拍 | 陈默、林晚 | 天台 | 陈默：别再重蹈覆辙。 / 林晚：今晚必须做个了断。 |\n"
            "| S03 | 2s | 静默尾声留白 | 固定 | 无 | 街景 | 无 |\n\n"
            "## S01\n"
            "基础视觉风格：写实夜戏暖光\n"
            "分镜1：4秒，林晚低声说“去吃龙山吧。”。\n"
            "声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n\n"
            "## S02\n"
            "基础视觉风格：写实夜戏暖光\n"
            "分镜1：2秒，天台狂风呼啸，两人无声对视，画面中所有出镜角色全程不说话。\n"
            "分镜2：2秒，陈默沉声说“别再重倒覆辙。”。\n"
            "分镜3：2秒，林晚抬眼开口说“今晚必须做个了断。”。\n"
            "声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n\n"
            "## S03\n"
            "基础视觉风格：写实夜戏暖光\n"
            "分镜1：2秒，雨夜空街长焦凝视，无人出场。\n"
            "声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n",
            encoding="utf-8",
        )

        out_e01 = proj / "out" / "E01"
        out_e01.mkdir(parents=True, exist_ok=True)

        # S01 has v1 (unselected, 2.5s) AND v2 (selected, 4.0s, vertical 360x640 @ 30fps, loud audio) -> trimmed to [0.5, 3.5] (3.0s).
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=360x640:r=24:d=2.5", "-f", "lavfi", "-i", "sine=frequency=200:duration=2.5", "-c:v", "libx264", "-c:a", "aac", str(out_e01 / "S01_v1.mp4")],
            check=True,
        )
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=360x640:r=30:d=4.0", "-f", "lavfi", "-i", "sine=frequency=440:duration=4.0", "-c:v", "libx264", "-c:a", "aac", str(out_e01 / "S01_v2.mp4")],
            check=True,
        )
        # S02 is mixed-source landscape 640x360 @ 24fps, 6.0s, quiet audio (multi-shot segment!).
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=green:s=640x360:r=24:d=6.0", "-f", "lavfi", "-i", "sine=frequency=330:duration=6.0", "-af", "volume=0.15", "-c:v", "libx264", "-c:a", "aac", str(out_e01 / "S02.mp4")],
            check=True,
        )
        # S03 is video-only (no audio stream) 540x960 @ 24fps, 2.0s.
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=purple:s=540x960:r=24:d=2.0", "-an", "-c:v", "libx264", str(out_e01 / "S03.mp4")],
            check=True,
        )

        # Register v1 & v2, explicitly select v2.
        register_video_clip_version(slug, "E01/S01", "out/E01/S01_v1.mp4", duration_sec=2.5, select=True, projects_root=self.projects)
        register_video_clip_version(slug, "E01/S01", "out/E01/S01_v2.mp4", duration_sec=4.0, select=True, projects_root=self.projects)
        select_video_clip_version(slug, "E01/S01", "v2", projects_root=self.projects)

        set_video_review(slug, "E01/S01", "approved", note="trim head/tail", trim_start=0.5, trim_end=3.5, projects_root=self.projects)
        set_video_review(slug, "E01/S02", "approved", note="ok", projects_root=self.projects)
        set_video_review(slug, "E01/S03", "approved", note="ok", projects_root=self.projects)

        # Short 3.0s BGM wav to verify BGM looping across >11s timeline!
        bgm_wav = proj / "assets" / "audio" / "short_bgm.wav"
        bgm_wav.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=3.0", str(bgm_wav)],
            check=True,
        )

        jy_root = Path(self.temp.name) / "jy_drafts"
        jy_root.mkdir()
        has_uv = bool(shutil.which("uv"))

        res = assemble_episode(
            slug,
            act="01",
            bgm_path="assets/audio/short_bgm.wav",
            ending_card="天亮之前",
            ending_subtext="别让沉默替你决定",
            export_jianying=has_uv,
            draft_name="竖屏复合脏测_E01粗剪",
            draft_root=str(jy_root),
            projects_root=self.projects,
        )

        # 1. Verify multi-version isolation: ONLY 3 clips, S01 uses S01_v2.mp4.
        self.assertEqual(3, res["clip_count"])
        selected_files = [c["file"] for c in res["selected_clips"]]
        self.assertEqual(["out/E01/S01_v2.mp4", "out/E01/S02.mp4", "out/E01/S03.mp4"], selected_files)
        self.assertNotIn("out/E01/S01_v1.mp4", selected_files)

        # 2. Verify lossless trim: original S01_v2.mp4 untouched (~4.0s), master reflects trimmed 3+6+2 + 2.5s ending = ~13.5s & 1080x1920!
        self.assertAlmostEqual(4.0, probe_video_meta(out_e01 / "S01_v2.mp4")["duration_sec"], delta=0.25)
        master_meta = probe_video_meta(proj / res["master_mp4"])
        self.assertEqual((1080, 1920), (master_meta["width"], master_meta["height"]))
        self.assertAlmostEqual(13.5, master_meta["duration_sec"], delta=0.5)
        self.assertTrue(master_meta["has_audio"])

        # 3. Verify canonical orthography & sub-shot timing alignment in SRT!
        srt_text = (proj / res["srt_file"]).read_text(encoding="utf-8")
        self.assertIn("去赤龙山吧。", srt_text)
        self.assertIn("别再重蹈覆辙。", srt_text)
        self.assertIn("今晚必须做个了断。", srt_text)
        self.assertNotIn("吃龙山", srt_text)
        self.assertNotIn("重倒覆辙", srt_text)

        # Check timestamps: S02 starts at 3.0s, 分镜1 (0-2s of S02 = 3-5s master) is silent, so line 2 starts >= 5.0s and line 3 starts >= 7.0s!
        intervals = jy_mod.parse_srt_intervals(proj / res["srt_file"], merge_gap_us=0)
        self.assertEqual(3, len(intervals))
        self.assertLess(intervals[0][0], 1_000_000)       # S01 trimmed line starts near 0s
        self.assertGreaterEqual(intervals[1][0], 4_900_000)  # S02 shot 2 starts around 5.0s
        self.assertGreaterEqual(intervals[2][0], 6_900_000)  # S02 shot 3 starts around 7.0s

        # 4. Verify dynamic music spotting sheet reflects speech density, breathing window, and trim.
        card_text = (proj / res["music_spotting_sheet"]).read_text(encoding="utf-8")
        self.assertIn("已裁剪 0.50s–3.50s", card_text)
        self.assertIn("高潮", card_text)
        self.assertIn("纯无对白留白段", card_text)
        self.assertIn("段内无对白呼吸留白窗口", card_text)

        # 5. Real Jianying 9:16 draft + anti-overwrite increment (_修订2) check!
        if has_uv:
            self.assertTrue(res["jianying_draft"]["exported"], res["jianying_draft"])
            draft1 = Path(res["jianying_draft"]["draft_path"])
            self.assertTrue((draft1 / "draft_content.json").is_file())
            dc1 = json.loads((draft1 / "draft_content.json").read_text(encoding="utf-8"))
            self.assertEqual(1080, dc1["canvas_config"]["width"])
            self.assertEqual(1920, dc1["canvas_config"]["height"])

            # Verify video track: 3 segments, first segment has source_timerange start=500000, dur=3000000, and seam audio_fades!
            v_tracks = [t for t in dc1["tracks"] if t["type"] == "video"]
            self.assertEqual(3, len(v_tracks[0]["segments"]))
            s01_seg = v_tracks[0]["segments"][0]
            self.assertEqual(500_000, s01_seg["source_timerange"]["start"])
            self.assertEqual(3_000_000, s01_seg["source_timerange"]["duration"])
            self.assertGreaterEqual(len(dc1["materials"].get("audio_fades") or []), 3)

            # Verify BGM loops full duration & carries ducking keyframes!
            a_tracks = [t for t in dc1["tracks"] if t["type"] == "audio"]
            bgm_segs = a_tracks[0]["segments"]
            self.assertGreaterEqual(len(bgm_segs), 4)
            self.assertTrue(any(seg.get("common_keyframes") for seg in bgm_segs))

            # Verify vertical 3-way safe zone on subtitles & ending cards!
            t_tracks = [t for t in dc1["tracks"] if t["type"] == "text"]
            for trk in t_tracks:
                for seg in trk["segments"]:
                    cy = seg["clip"]["transform"]["y"]
                    cx = seg["clip"]["transform"]["x"]
                    self.assertGreater(cy, -0.44, f"Text y={cy} violates bottom 28% safe zone")
                    self.assertLess(cy, 0.74, f"Text y={cy} violates top 13% safe zone")
                    self.assertLess(cx, 0.0, f"Text x={cx} should shift left away from right 16% button column")

            # Re-export via allow_draft_preview=True with same draft_name -> creates _修订2 without touching draft1!
            marker_file = draft1 / "manual_edit_marker.txt"
            marker_file.write_text("creator manual polish", encoding="utf-8")
            res2 = assemble_episode(
                slug,
                act="01",
                bgm_path="assets/audio/short_bgm.wav",
                ending_card="天亮之前",
                ending_subtext="别让沉默替你决定",
                export_jianying=True,
                draft_name="竖屏复合脏测_E01粗剪",
                draft_root=str(jy_root),
                allow_draft_preview=True,
                projects_root=self.projects,
            )
            self.assertTrue(res2["jianying_draft"]["exported"])
            self.assertTrue(res2["jianying_draft"]["incremented_copy"])
            draft2 = Path(res2["jianying_draft"]["draft_path"])
            self.assertTrue(draft2.name.endswith("_修订2"))
            self.assertTrue(marker_file.is_file(), "Original manually edited draft must NOT be overwritten!")
            self.assertTrue((draft2 / "draft_content.json").is_file())


if __name__ == "__main__":
    unittest.main()
