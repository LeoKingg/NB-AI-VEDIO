from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from copy import deepcopy
from pathlib import Path
from unittest import mock

from engine import script_workshop as ws
from engine.doctor import _find_ffmpeg
from engine.ingest import ingest_bytes
from engine.manifest import (
    ManifestError,
    archive_trial_act,
    gate2_audio_readiness,
    inherit_visual_base,
    init_project,
    list_projects,
    load_manifest,
    lock_actor_voice,
    lock_script,
    open_delivery_revision,
    phase4_by_act,
    phase4_status,
    promote_trial_unit,
    set_review,
    set_video_blind_audit,
    set_video_review,
    sync_units,
)
from engine.post_assembly import assemble_episode
from engine.reference_breakdown import save_breakdown
from engine.reference_replica import create_replica
from engine.runners import dreamina_runner
from engine.server import make_server
from engine.services import run_and_persist_lint
from engine.storage import REPO_ROOT
from engine.treatments import save_treatment_proposals, select_treatment
from engine.web_server.state_builder import build_state
from tests.test_reference_breakdown_v2 import SAMPLE_BREAKDOWN_V21_JSON
from tests.test_script_workshop_v2 import VALID_FULL_SCRIPT, VALID_OUTLINE_JSON


class Batch1FoundationAndGatesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.projects = Path(self.temp.name) / "projects"
        self.projects.mkdir(parents=True, exist_ok=True)

    def test_top_level_tracks_default_free_preview_and_serial_act_limit(self):
        # G1-S1 / G1-09: default init picks free_preview -> nano-banana-2.1, supports 2.39:1 and 60+ acts.
        p1 = init_project("short_free", "免费预览短片", projects_root=self.projects)
        self.assertEqual("free_preview", p1["project"]["budget_track"])
        self.assertEqual("boutique_short", p1["project"]["genre_track"])
        self.assertEqual("realistic", p1["project"]["style_mode"])
        self.assertEqual("nano-banana-2.1", p1["project"]["default_image_model"])

        p2 = init_project(
            "serial_comic",
            "六十集宽银幕漫剧",
            platform="cinema-239x1",
            budget_track="paid_hq",
            genre_track="serial_drama",
            style_mode="comic",
            projects_root=self.projects,
        )
        self.assertEqual("paid_hq", p2["project"]["budget_track"])
        self.assertEqual("serial_drama", p2["project"]["genre_track"])
        self.assertEqual("comic", p2["project"]["style_mode"])
        self.assertEqual("cinema-239x1", p2["project"]["platform"])
        self.assertEqual("seedream-5.5", p2["project"]["default_image_model"])

        brief_state = ws.workshop_action(
            {"project": "serial_comic", "action": "save_brief", "brief": {"act_count": 65}},
            self.projects,
        )
        self.assertEqual(65, brief_state["brief"]["act_count"])

    def test_gate1_lock_blocks_manual_overwrite_unifies_p0_and_updates_restore_lineage(self):
        init_project("g1_proj", "闸1门禁测试", projects_root=self.projects)
        # Incomplete manual script creates workshop state and must be blocked by unified P0 gate at lock time.
        ws.save_manual_script("g1_proj", "# 半成品\n只有一句话。", self.projects)
        with self.assertRaisesRegex(ManifestError, "锁本被拦截"):
            lock_script("g1_proj", self.projects)

        # Even without workshop state, pre-lock storyboard leak is blocked.
        init_project("g1_cli", "无工坊红线测试", projects_root=self.projects)
        (self.projects / "g1_cli" / "01_script_pack.md").write_text(
            "# 测试\nACT01-S01-START\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ManifestError, "锁本被拦截"):
            lock_script("g1_cli", self.projects)

        # Save valid v002 and v003, restore v002 and verify lineage + QA updated, then lock and block manual overwrite.
        ws.save_manual_script("g1_proj", VALID_FULL_SCRIPT, self.projects)
        v3_script = VALID_FULL_SCRIPT.replace("油烟帘后", "油烟帘后二稿")
        ws.save_manual_script("g1_proj", v3_script, self.projects)
        restored = ws.workshop_action(
            {"project": "g1_proj", "action": "restore_version", "version_id": "v002"},
            self.projects,
        )
        self.assertTrue(restored["last_restored_qa"]["ok"], restored["last_restored_qa"])
        self.assertTrue(restored["script_lineage"]["script_digest"])

        locked = lock_script("g1_proj", self.projects)
        self.assertTrue(locked["project"]["script_locked"])
        with self.assertRaisesRegex(ManifestError, "禁止通过手动保存覆盖整本"):
            ws.save_manual_script("g1_proj", "# 强行篡改\n新内容", self.projects)

    def test_adaptation_core_evidence_block_and_http_option_id_end_to_end(self):
        init_project("adapt_e2e", "改编端到端", projects_root=self.projects)
        root = self.projects / "adapt_e2e"
        ref = "reference/ref.mp4"
        (root / ref).write_bytes(b"mp4-stub")

        bd_missing = deepcopy(SAMPLE_BREAKDOWN_V21_JSON)
        bd_missing["core_diagnosis"]["evidence_coverage"]["missing_affects_core_plot"] = True
        save_breakdown("adapt_e2e", ref, bd_missing, projects_root=self.projects)

        # G1-09: core missing evidence blocks confirming adaptation config!
        with self.assertRaisesRegex(ManifestError, "证据缺失"):
            create_replica(
                "adapt_e2e",
                ref,
                profile="reskin",
                selected_direction_id="DIR-01",
                confirm=True,
                projects_root=self.projects,
            )

        # Confirm facts, then verify G1-08 HTTP end-to-end: apply_direction -> tweak -> save -> confirm.
        server = make_server("adapt_e2e", "127.0.0.1", 0, projects_root=self.projects)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def post(path, payload):
            req = urllib.request.Request(
                f"{base}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        post(
            "/api/reference-breakdown-save",
            {
                "project": "adapt_e2e",
                "file": ref,
                "action": "confirm_facts",
                "supplement_note": "创作者已确认缺失镜头对白",
                "mark_confirmed": True,
            },
        )
        applied = post(
            "/api/reference-replica",
            {
                "project": "adapt_e2e",
                "action": "apply_direction",
                "reference": ref,
                "direction_id": "DIR-01",
                "decision_selections": {},
            },
        )
        selections = applied["decision_selections"]
        first_did = next(iter(selections))
        # Simulate frontend editing one option via canonical option_id.
        selections[first_did] = {"action": "option", "option_id": "OPT-1", "custom_value": "", "note": "微调"}

        saved = post(
            "/api/reference-replica",
            {
                "project": "adapt_e2e",
                "action": "save_config",
                "reference": ref,
                "profile": "reskin",
                "selected_direction_id": "DIR-01",
                "decision_selections": selections,
            },
        )
        self.assertEqual("OPT-1", saved["replica"]["decision_selections"][first_did]["option_id"])
        self.assertFalse(saved["replica"]["creator_confirmed"])

        confirmed = post(
            "/api/reference-replica",
            {
                "project": "adapt_e2e",
                "action": "confirm",
                "reference": ref,
                "profile": "reskin",
                "selected_direction_id": "DIR-01",
                "decision_selections": selections,
            },
        )
        self.assertTrue(confirmed["replica"]["is_confirmed_current"])
        self.assertEqual("OPT-1", confirmed["replica"]["decision_selections"][first_did]["option_id"])

    def test_gate2_no_hero_forge_tier_ab_voice_lock_and_cross_episode_inherit(self):
        init_project("ep01", "第一集", platform="douyin-9x16", projects_root=self.projects)
        (self.projects / "ep01" / "01_script_pack.md").write_text(VALID_FULL_SCRIPT, encoding="utf-8")
        lock_script("ep01", self.projects)

        save_treatment_proposals(
            "ep01",
            [
                {"id": "T1", "archetype_id": "noir-pressure"},
                {"id": "T2", "archetype_id": "intimate-realist"},
            ],
            projects_root=self.projects,
        )
        m_prop = load_manifest("ep01", self.projects)
        self.assertEqual("9:16", m_prop["units"]["TREAT-T1-SAMPLE"]["aspect_ratio"])

        ingest_bytes("ep01", "TREAT-T1-SAMPLE", b"sample-img", "sample.jpg", projects_root=self.projects)
        select_treatment("ep01", "T1", mix_note="更克制一些", projects_root=self.projects)
        m_after = load_manifest("ep01", self.projects)
        self.assertNotIn("HERO-LOOKDEV", m_after["units"])

        # G2-S2 & G2-S4: A/B tier + voice lock + audio readiness.
        audio_rel = "assets/audio/lead_dry.wav"
        (self.projects / "ep01" / audio_rel).write_bytes(b"RIFF-WAV")
        sync_units(
            "ep01",
            [
                {"id": "ENT-LEAD", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-LEAD", "act": "00", "prompt": "Lead", "prompt_cn": "主角"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "refs": ["ENT-LEAD"], "prompt": "Hero", "prompt_cn": "定调"},
            ],
            projects_root=self.projects,
            entities=[
                {"id": "ACT-LEAD", "group": "actors", "name": "主角", "tier": "A"},
                {"id": "ACT-EXTRA", "group": "actors", "name": "路人", "tier": "B"},
                {"id": "PRP-MUG", "group": "props", "name": "日常杯", "tier": "B"},
            ],
        )
        ready_before, missing = gate2_audio_readiness(load_manifest("ep01", self.projects))
        self.assertFalse(ready_before)
        self.assertEqual(["ACT-LEAD"], missing)

        lock_actor_voice("ep01", "ACT-LEAD", tone_notes="低沉稳重男中音", ref_audio_path=audio_rel, projects_root=self.projects)
        ready_after, missing_after = gate2_audio_readiness(load_manifest("ep01", self.projects))
        self.assertTrue(ready_after)
        self.assertEqual([], missing_after)

        for uid in ("ENT-LEAD", "HERO-LOOKDEV"):
            ingest_bytes("ep01", uid, f"{uid}-ok".encode(), f"{uid}.png", projects_root=self.projects)
            set_review("ep01", uid, "approved", version="v1", projects_root=self.projects)

        # G2-S1: sequel inherits style, voice anchor/audio, entities, and approved units!
        ep02 = init_project("ep02", "第二集", platform="douyin-9x16", inherit_from="ep01", projects_root=self.projects)
        self.assertTrue(ep02["project"]["base_inherited"])
        self.assertEqual("ep01", ep02["project"]["inherited_from_project"])
        self.assertTrue(ep02["entities"]["actors"]["ACT-LEAD"]["voice_profile"]["locked"])
        self.assertTrue((self.projects / "ep02" / audio_rel).is_file())
        self.assertEqual("approved", ep02["units"]["HERO-LOOKDEV"]["review_status"])
        self.assertTrue((self.projects / "ep02" / "assets" / "generated" / "HERO-LOOKDEV_v1.png").is_file())

    def test_plan_lint_readonly_zombie_prune_and_stable_shot_uid(self):
        init_project("sb_demo", "分镜底座", projects_root=self.projects)
        (self.projects / "sb_demo" / "01_script_pack.md").write_text(VALID_FULL_SCRIPT, encoding="utf-8")
        lock_script("sb_demo", self.projects)
        manifest_file = self.projects / "sb_demo" / "manifest.json"
        before_bytes = manifest_file.read_bytes()

        # G3-06: plan mode with file is strictly memory-read-only!
        plan_md = self.projects / "sb_demo" / "draft_sb.md"
        plan_md.write_text(
            "<!-- PROMPT_START: ACT01-S01-START -->\n"
            "layer: shot\nact: 01\nshot_id: ACT01-S01\nshot_uid: U-ALPHA\n"
            "prompt: Test prompt\nprompt_cn: 测试提示词\n"
            "<!-- PROMPT_END -->\n",
            encoding="utf-8",
        )
        run_and_persist_lint("sb_demo", mode="plan", file=str(plan_md), projects_root=self.projects)
        self.assertEqual(before_bytes, manifest_file.read_bytes())

        # G3-S4 & G3-06: insert shot shifts S02 -> S03 via shot_uid while pruning unapproved zombie shot.
        sync_units(
            "sb_demo",
            [
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_uid": "UID-01", "prompt": "p1"},
                {"id": "ACT01-S02-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S02", "shot_uid": "UID-02", "prompt": "p2"},
                {"id": "ACT01-ZOMBIE-START", "layer": "shot", "act": "01", "shot_id": "ACT01-ZOMBIE", "shot_uid": "UID-Z", "prompt": "pz"},
            ],
            projects_root=self.projects,
        )
        ingest_bytes("sb_demo", "ACT01-S02-START", b"s02-img", "s02.png", projects_root=self.projects)
        set_review("sb_demo", "ACT01-S02-START", "approved", version="v1", projects_root=self.projects)

        # Renumber UID-02 to ACT01-S03-START, insert new ACT01-S02-START, remove ACT01-ZOMBIE-START.
        synced = sync_units(
            "sb_demo",
            [
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_uid": "UID-01", "prompt": "p1"},
                {"id": "ACT01-S02-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S02", "shot_uid": "UID-NEW", "prompt": "p_new"},
                {"id": "ACT01-S03-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S03", "shot_uid": "UID-02", "prompt": "p2"},
            ],
            projects_root=self.projects,
            prune_missing=True,
        )
        self.assertNotIn("ACT01-ZOMBIE-START", synced["units"])
        self.assertEqual("approved", synced["units"]["ACT01-S03-START"]["review_status"])
        self.assertEqual("v1", synced["units"]["ACT01-S03-START"]["approved_version"])
        self.assertEqual("pending", synced["units"]["ACT01-S02-START"]["review_status"])

        # Removing an approved shot without force_prune_approved is blocked.
        with self.assertRaisesRegex(ManifestError, "已过审镜头"):
            sync_units(
                "sb_demo",
                [{"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_uid": "UID-01", "prompt": "p1"}],
                projects_root=self.projects,
                prune_missing=True,
            )

    def test_batch_parent_lineage_preserves_approved_transitive_dirty_and_trial_isolation(self):
        init_project("g4_proj", "递归与试片", projects_root=self.projects)
        (self.projects / "g4_proj" / "01_script_pack.md").write_text(VALID_FULL_SCRIPT, encoding="utf-8")
        lock_script("g4_proj", self.projects)

        sync_units(
            "g4_proj",
            [
                {"id": "ENT-FACE", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-A", "act": "00", "prompt": "face"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "refs": ["ENT-FACE"], "prompt": "hero"},
                {"id": "ACT00-S01-START", "layer": "shot", "act": "00", "shot_id": "ACT00-S01", "keyframe_slot": "start", "refs": ["ENT-FACE"], "prompt": "trial"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "keyframe_slot": "start", "refs": ["ENT-FACE"], "prompt": "s1 start"},
                {"id": "ACT01-S01-END", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "keyframe_slot": "end", "refs": [], "depends_on": [], "prompt": "s1 end"},
                {"id": "ACT01-S02-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S02", "keyframe_slot": "start", "refs": ["ACT01-S01-END"], "prompt": "s2 inherits end"},
            ],
            projects_root=self.projects,
        )
        # G4-04: multi-candidate batch shares true parent_version and does NOT clear clean approved status.
        ingest_bytes("g4_proj", "ENT-FACE", b"f-v1", "f1.png", projects_root=self.projects)
        set_review("g4_proj", "ENT-FACE", "approved", version="v1", projects_root=self.projects)
        c1 = ingest_bytes("g4_proj", "ENT-FACE", b"cand-1", "c1.png", batch_group="bg-99", projects_root=self.projects)
        c2 = ingest_bytes("g4_proj", "ENT-FACE", b"cand-2", "c2.png", batch_group="bg-99", projects_root=self.projects)
        self.assertEqual("v1", c1["record"]["parent_version"])
        self.assertEqual("v1", c2["record"]["parent_version"])
        m_mid = load_manifest("g4_proj", self.projects)
        self.assertEqual("approved", m_mid["units"]["ENT-FACE"]["review_status"])
        self.assertEqual("v1", m_mid["units"]["ENT-FACE"]["approved_version"])

        for uid in ("HERO-LOOKDEV", "ACT00-S01-START", "ACT01-S01-START", "ACT01-S01-END", "ACT01-S02-START"):
            ingest_bytes("g4_proj", uid, uid.encode(), f"{uid}.png", projects_root=self.projects)
            set_review("g4_proj", uid, "approved", version="v1", projects_root=self.projects)

        # G4-05: approving new entity version transitively dirties HERO -> S01-START -> S01-END -> S02-START.
        after_dirty = set_review("g4_proj", "ENT-FACE", "approved", version="v2", projects_root=self.projects)
        for dep in ("HERO-LOOKDEV", "ACT01-S01-START", "ACT01-S01-END", "ACT01-S02-START"):
            self.assertTrue(after_dirty["units"][dep]["dirty"], dep)
            self.assertEqual("pending", after_dirty["units"][dep]["review_status"], dep)
            self.assertIsNone(after_dirty["units"][dep]["approved_version"], dep)

        # G4-S3: promote & archive act 00 trial shots cleanly.
        m_pre_p = load_manifest("g4_proj", self.projects)
        m_pre_p["units"]["ACT00-S01-START"]["review_status"] = "approved"
        m_pre_p["units"]["ACT00-S01-START"]["approved_version"] = "v1"
        m_pre_p["units"]["ACT00-S01-START"]["dirty"] = False
        from engine.project_state import save_manifest
        save_manifest("g4_proj", m_pre_p, self.projects)
        promoted = promote_trial_unit("g4_proj", "ACT00-S01-START", "02", projects_root=self.projects)
        self.assertEqual("promoted", promoted["units"]["ACT00-S01-START"]["trial_status"])
        self.assertIn("ACT02-S01-START", promoted["units"])
        archived = archive_trial_act("g4_proj", projects_root=self.projects)
        self.assertEqual("archived", archived["trial_acts"]["00"]["status"])
        self.assertNotIn("00", phase4_by_act(archived, project_root=self.projects / "g4_proj"))

    def test_dreamina_batch_total_ceiling_blind_audit_and_quote_cache(self):
        init_project("fin_demo", "财务安全测试", platform="cinema-16x9", projects_root=self.projects)
        proj = self.projects / "fin_demo"
        (proj / "01_script_pack.md").write_text("# 1\n- **全片固定风格句**：写实风格\n", encoding="utf-8")
        lock_script("fin_demo", self.projects)
        sync_units(
            "fin_demo",
            [
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "prompt": "写实风格定调", "prompt_cn": "写实风格定调"},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "prompt": "写实风格镜头1", "prompt_cn": "写实风格镜头1"},
                {"id": "ACT01-S02-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S02", "prompt": "写实风格镜头2", "prompt_cn": "写实风格镜头2"},
            ],
            projects_root=self.projects,
        )
        for uid in ("HERO-LOOKDEV", "ACT01-S01-START", "ACT01-S02-START"):
            ingest_bytes("fin_demo", uid, uid.encode(), f"{uid}.png", projects_root=self.projects)
            set_review("fin_demo", uid, "approved", version="v1", projects_root=self.projects)
        lint_ok = run_and_persist_lint("fin_demo", mode="ready", projects_root=self.projects)
        self.assertEqual("PASS", lint_ok["status"], lint_ok)

        (proj / "shots").mkdir(parents=True, exist_ok=True)
        (proj / "shots" / "E01.md").write_text(
            "# E01\n"
            "| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |\n|---|---|---|---|---|---|---|\n"
            "| S01 | 4s | 空镜 | 固定 | 无人 | 街口 | 无 |\n"
            "| S02 | 4s | 空镜 | 固定 | 无人 | 街口 | 无 |\n\n"
            "<!-- 生成参考\nS01: first-frame=unit:ACT01-S01-START\nS02: first-frame=unit:ACT01-S02-START\n-->\n\n"
            "## S01\n\n基础视觉风格：写实风格\n分镜1：4秒：固定机位街口。画面中无人出场，全程静默无任何台词。\n"
            "声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n\n"
            "## S02\n\n基础视觉风格：写实风格\n分镜1：4秒：固定机位街口。画面中无人出场，全程静默无任何台词。\n"
            "声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n",
            encoding="utf-8",
        )

        # 1) Blocked when blind audit missing!
        with self.assertRaisesRegex(ManifestError, "视频盲审未通过"):
            dreamina_runner.run_dreamina_batch("fin_demo", "shots/E01.md", act="01", confirm_ceiling=200, projects_root=self.projects)

        set_video_blind_audit("fin_demo", "shots/E01.md", "PASS", act="01", projects_root=self.projects)

        # 2) Blocked when quote_only hasn't cached live quotes yet!
        with mock.patch("engine.runners.dreamina_runner._run_dc") as m_dc:
            m_dc.return_value = (0, {"ok": True, "data": {"projectId": "cv-1"}}, "{}", "")
            with self.assertRaisesRegex(ManifestError, "未完成实价询价"):
                dreamina_runner.run_dreamina_batch("fin_demo", "shots/E01.md", act="01", confirm_ceiling=200, projects_root=self.projects)

        confirm_ceilings: list[int] = []
        ff = _find_ffmpeg()

        def fake_dc(dc_bin, args, env, *, timeout=180):
            if args[:2] == ["canvas", "create"]:
                return 0, {"ok": True, "data": {"projectId": "cv-fin"}}, "{}", ""
            if args[:2] == ["resource", "upload"]:
                return 0, {"ok": True, "data": {"resourceId": f"res-{args[args.index('--name') + 1]}"}}, "{}", ""
            if args[:3] == ["node", "create", "video"]:
                title = args[args.index("--title") + 1]
                return 0, {"ok": True, "data": {"nodeId": f"nd-{title[:7]}"}}, "{}", ""
            if args[:2] == ["node", "quote"]:
                return 0, {"ok": True, "data": {"minimumCreditCeiling": 60}}, "{}", ""
            if args[:2] == ["node", "confirm"]:
                confirm_ceilings.append(int(args[args.index("--credit-ceiling") + 1]))
                return 0, {"ok": True, "data": {"creditConfirmationToken": "tok"}}, "{}", ""
            if args[:2] == ["node", "run"]:
                return 0, {"ok": True, "data": {"operationRef": "op-1"}}, "{}", ""
            if args[:2] == ["operation", "status"]:
                return 0, {"ok": True, "data": {"status": "succeeded"}}, "{}", ""
            if args[:2] == ["node", "show"]:
                return 0, {"ok": True, "data": {"selectedResourceId": "vid-1"}}, "{}", ""
            if args[:2] == ["resource", "download"]:
                out_p = Path(args[args.index("--output") + 1])
                out_p.parent.mkdir(parents=True, exist_ok=True)
                if ff.get("found"):
                    subprocess.run([ff["path"], "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=160x90:d=1.0", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.0", "-c:v", "libx264", "-c:a", "aac", str(out_p)], check=True, capture_output=True)
                else:
                    out_p.write_bytes(b"mp4")
                return 0, {"ok": True}, "{}", ""
            raise AssertionError(f"Unexpected cmd: {args}")

        with mock.patch("engine.runners.dreamina_runner._run_dc", side_effect=fake_dc):
            q = dreamina_runner.run_dreamina_batch("fin_demo", "shots/E01.md", act="01", quote_only=True, projects_root=self.projects)
            self.assertEqual(120, q["total_credits"])

            # 3) Batch total (120) > confirm_ceiling (100) MUST block entire batch before spending 1 credit!
            with self.assertRaisesRegex(ManifestError, "超出授权总上限"):
                dreamina_runner.run_dreamina_batch("fin_demo", "shots/E01.md", act="01", confirm_ceiling=100, projects_root=self.projects)
            self.assertEqual([], confirm_ceilings)

            # 4) Within ceiling (120): each segment receives per-segment ceiling (60), NOT 120!
            ok = dreamina_runner.run_dreamina_batch("fin_demo", "shots/E01.md", act="01", confirm_ceiling=120, poll_interval=0.01, projects_root=self.projects)
            self.assertEqual(["succeeded", "succeeded"], [s["status"] for s in ok["segments"]])
            self.assertEqual([60, 60], confirm_ceilings)

    def test_gate4_assembly_hard_lock_and_controlled_revision(self):
        ff = _find_ffmpeg()
        if not ff.get("found"):
            self.skipTest("ffmpeg not installed")
        ffmpeg = ff["path"]

        init_project("g4_asm", "闸4交付控制", platform="cinema-16x9", projects_root=self.projects)
        proj = self.projects / "g4_asm"
        (proj / "01_script_pack.md").write_text(VALID_FULL_SCRIPT, encoding="utf-8")
        lock_script("g4_asm", self.projects)
        out_e01 = proj / "out" / "E01"
        out_e01.mkdir(parents=True, exist_ok=True)
        for name in ("S01.mp4", "S02.mp4"):
            subprocess.run(
                [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=1.0", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.0", "-c:v", "libx264", "-c:a", "aac", str(out_e01 / name)],
                check=True,
            )

        # S01 pending, S02 revise -> formal assemble MUST block!
        set_video_review("g4_asm", "E01/S02", "revise", note="剪掉前0.2秒", projects_root=self.projects)
        with self.assertRaisesRegex(ManifestError, "闸 4 拦截"):
            assemble_episode("g4_asm", act="01", export_jianying=False, projects_root=self.projects)

        # Draft preview works without sealing delivery!
        prev = assemble_episode("g4_asm", act="01", export_jianying=False, allow_draft_preview=True, projects_root=self.projects)
        self.assertEqual("preview_assembled", prev["status"])
        self.assertTrue(prev["master_mp4"].endswith("_preview.mp4"))
        self.assertEqual({}, load_manifest("g4_asm", self.projects)["deliveries"])

        # Approve all non-reshoot clips -> sealed delivery v1!
        set_video_review("g4_asm", "E01/S01", "approved", projects_root=self.projects)
        set_video_review("g4_asm", "E01/S02", "approved", projects_root=self.projects)
        res1 = assemble_episode("g4_asm", act="01", export_jianying=False, projects_root=self.projects)
        self.assertEqual(1, res1["delivery"]["revision"])
        self.assertEqual("delivered", res1["delivery"]["status"])

        # Re-assembling a sealed delivery without reopening is blocked!
        with self.assertRaisesRegex(ManifestError, "已完成闸 4 封版交付"):
            assemble_episode("g4_asm", act="01", export_jianying=False, projects_root=self.projects)

        # G6-S4: reopen into controlled revision -> builds _master_r2.mp4 & keeps v1 + history!
        rev = open_delivery_revision("g4_asm", "01", "平台审核微调字幕", projects_root=self.projects)
        self.assertEqual("revising", rev["status"])
        res2 = assemble_episode("g4_asm", act="01", export_jianying=False, projects_root=self.projects)
        self.assertEqual(2, res2["delivery"]["revision"])
        self.assertIn("_master_r2.mp4", res2["master_mp4"])
        self.assertEqual(1, len(res2["delivery"]["history"]))
        self.assertTrue((proj / res1["master_mp4"]).is_file())
        self.assertTrue((proj / res2["master_mp4"]).is_file())

    def test_isolated_historical_projects_upward_compatibility(self):
        real_projects = REPO_ROOT / "projects"
        if not real_projects.is_dir():
            self.skipTest("No historical projects directory present")
        iso_projects = Path(self.temp.name) / "isolated_real_projects"
        shutil.copytree(real_projects, iso_projects)

        checked = 0
        for child in sorted(iso_projects.iterdir()):
            if not (child / "manifest.json").is_file():
                continue
            slug = child.name
            m = load_manifest(slug, iso_projects)
            self.assertIn(m["project"]["budget_track"], {"free_preview", "paid_hq"})
            self.assertIn("style_layers", m["project"])
            self.assertIn("deliveries", m)
            phase4_status(m, project_root=child)
            phase4_by_act(m, project_root=child)
            st = build_state(slug, iso_projects)
            self.assertEqual(slug, st["manifest"]["project"]["slug"])
            checked += 1

        self.assertGreater(checked, 0)
        catalog = list_projects(iso_projects)
        self.assertEqual(checked, len(catalog))

    def test_transitional_old_darkroom_http_compatibility(self):
        # Verify old Darkroom HTTP payloads (omitting new tracks, sending selected_option_id) still succeed.
        init_project("old_ui", "过渡兼容测试", projects_root=self.projects)
        root = self.projects / "old_ui"
        ref = "reference/old_ref.mp4"
        (root / ref).write_bytes(b"mp4")
        save_breakdown("old_ui", ref, SAMPLE_BREAKDOWN_V21_JSON, projects_root=self.projects)

        server = make_server("old_ui", "127.0.0.1", 0, projects_root=self.projects)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def post(path, payload):
            req = urllib.request.Request(
                f"{base}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        # Old UI creates project without budget_track / genre_track / style_mode.
        created = post("/api/projects", {"title": "老前端新建剧目", "platform": "douyin-9x16"})
        self.assertEqual("free_preview", created["project"]["budget_track"])

        # Old UI submits selected_option_id instead of option_id.
        saved = post(
            "/api/reference-replica",
            {
                "project": "old_ui",
                "action": "save_config",
                "reference": ref,
                "profile": "reskin",
                "selected_direction_id": "DIR-01",
                "decision_selections": {"AD01": {"action": "option", "selected_option_id": "OPT-1", "note": "旧格式兼容"}},
            },
        )
        self.assertEqual("OPT-1", saved["replica"]["decision_selections"]["AD01"]["option_id"])

        with opener.open(f"{base}/api/state?project=old_ui", timeout=5) as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertEqual("old_ui", st["manifest"]["project"]["slug"])


if __name__ == "__main__":
    unittest.main()
