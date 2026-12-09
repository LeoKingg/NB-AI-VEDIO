from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

import studio
from engine.ingest import ingest_bytes
from engine.linter import lint_manifest, summary
from engine.manifest import (
    init_project,
    load_manifest,
    lock_script,
    phase4_status,
    set_review,
    sync_units,
)
from engine.parser import parse_document
from engine.registry import RegistryError, freshness_issues, load_models, load_platforms
from engine.video_linter import lint_video_text


REPO_ROOT = Path(__file__).resolve().parent.parent
BLUEPRINT_PATH = REPO_ROOT / "skills/visual-storyboard-director/references/reference-blueprint.md"
MARKUP_SPEC_PATH = REPO_ROOT / "skills/visual-storyboard-director/references/storyboard-markup-spec.md"
SCRIPT_TEMPLATE_PATH = REPO_ROOT / "skills/visual-storyboard-director/references/script-pack-template.md"
VISUAL_BIBLE_PATH = REPO_ROOT / "skills/visual-storyboard-director/references/visual-bible-starter.md"
SEEDREAM_RECIPES_PATH = REPO_ROOT / "registry/models/seedream-5.5/recipes.md"
SEEDANCE_25_RECIPES_PATH = REPO_ROOT / "registry/models/seedance-2.5/recipes.md"
SEEDANCE_20_RECIPES_PATH = REPO_ROOT / "registry/models/seedance-2.0/recipes.md"

FIXED_STYLE_SENTENCE = "真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。"


class DocsAndRegistryIntegrityTests(unittest.TestCase):
    """Docs-as-Tests defense line: executes real templates & recipes through parser, linter, and video_linter."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"

    def tearDown(self):
        self.temp.cleanup()

    def _run_cli_lint(self, slug: str, mode: str, layer: str | None = None) -> int:
        argv = ["lint", slug, "--mode", mode, "--json"]
        if layer:
            argv.extend(["--layer", layer])
        with mock.patch("engine.storage.PROJECTS_ROOT", self.projects), redirect_stdout(io.StringIO()):
            try:
                return studio.main(argv)
            except SystemExit as exc:
                return int(exc.code)

    def test_reference_blueprint_end_to_end_and_multi_act_rolling_unlock(self):
        units, arcs, entities = parse_document(BLUEPRINT_PATH)
        by_id = {u["id"]: u for u in units}
        self.assertTrue({"ENT-LIN-FACE", "ENT-PHONE-REF", "ENT-TAXI-MASTER", "HERO-LOOKDEV", "ACT01-S01-START", "ACT01-S02-START", "ACT01-S02-END"}.issubset(by_id))

        # Verify key M1->M3 handoff fields & clean actor baseline (cross-episode reusable).
        self.assertEqual("none", by_id["ACT01-S01-START"]["audio_bridge"])
        self.assertEqual("ACT-LIN", by_id["ACT01-S01-START"]["speaker_id"])
        self.assertNotIn("湿", by_id["ENT-LIN-FACE"]["prompt"])
        ent_by_id = {e["id"]: e for e in entities}
        self.assertEqual("assets/audio/ACT-LIN_ref.wav", ent_by_id["ACT-LIN"]["ref_audio_path"])
        # Dual-slot total duration >= 4.0s.
        s02_total = by_id["ACT01-S02-START"]["est_duration_sec"] + by_id["ACT01-S02-END"]["est_duration_sec"]
        self.assertGreaterEqual(s02_total, 4.0)

        # Stage 0 -> Stage 1 real pipeline using studio.py lint gates.
        slug = "blueprint_e2e"
        init_project(slug, "雨夜出租车样板", platform="douyin-9x16", projects_root=self.projects)
        proj = self.projects / slug
        (proj / "01_script_pack.md").write_text(
            f"# 《雨夜出租车样板》\n- **全片固定风格句（逐字复用，严禁同义改写）**：`{FIXED_STYLE_SENTENCE}`\n\n真实对白与动作。\n",
            encoding="utf-8",
        )
        locked = lock_script(slug, self.projects)
        self.assertEqual(FIXED_STYLE_SENTENCE, locked["project"]["fixed_style_sentence"])

        # Stage 0A: sync entities & root assets -> plan lint passes (0 P0) and NEVER writes lint_status="PASS".
        stage0a_units = [u for u in units if u.get("layer") == "entity"]
        sync_units(slug, stage0a_units, {}, self.projects, entities=entities)
        self.assertEqual(0, self._run_cli_lint(slug, mode="plan", layer="entity"))
        after_plan = load_manifest(slug, self.projects)
        for u in stage0a_units:
            self.assertEqual("UNRUN", after_plan["units"][u["id"]]["lint_status"])

        # Ready lint on root entities passes, then ingest & approve Stage 0A assets.
        self.assertEqual(0, self._run_cli_lint(slug, mode="ready", layer="entity"))
        for u in stage0a_units:
            ingest_bytes(slug, u["id"], f"{u['id']}-img".encode(), f"{u['id']}.png", projects_root=self.projects)
            set_review(slug, u["id"], "approved", version="v1", projects_root=self.projects)

        # Stage 0B: L1 fast-track straight to HERO-LOOKDEV -> ready lint passes with 0 P0 deadlock!
        hero_units = [u for u in units if u.get("layer") == "hero"]
        sync_units(slug, hero_units, {}, self.projects)
        self.assertEqual(0, self._run_cli_lint(slug, mode="ready", layer="hero"))
        ingest_bytes(slug, "HERO-LOOKDEV", b"hero-img", "hero.png", projects_root=self.projects)
        set_review(slug, "HERO-LOOKDEV", "approved", version="v1", projects_root=self.projects)

        # Stage 1: sync Act 01 shots -> lint & approve start slots first (since ACT01-S02-END edits ACT01-S02-START).
        shot_units = [u for u in units if u.get("layer") == "shot"]
        start_shots = [u for u in shot_units if u.get("keyframe_slot", "start") != "end"]
        end_shots = [u for u in shot_units if u.get("keyframe_slot") == "end"]
        sync_units(slug, start_shots, arcs, self.projects)
        self.assertEqual(0, self._run_cli_lint(slug, mode="ready", layer="shot"))
        for u in start_shots:
            self.assertTrue(
                str(u["prompt"]).startswith(FIXED_STYLE_SENTENCE),
                f"Stage-1 shot {u['id']} must start verbatim with whole-film fixed style sentence",
            )
            ingest_bytes(slug, u["id"], f"{u['id']}-img".encode(), f"{u['id']}.png", projects_root=self.projects)
            set_review(slug, u["id"], "approved", version="v1", projects_root=self.projects)

        # Then sync & ready-lint dependent end-slot shots -> 0 P0!
        # G3-04 / G4-01: In-place edit / end-slot shots MUST NOT repeat Layer-1 style sentence at the start.
        sync_units(slug, end_shots, arcs, self.projects)
        self.assertEqual(0, self._run_cli_lint(slug, mode="ready", layer="shot"))
        for u in end_shots:
            self.assertFalse(
                str(u["prompt"]).startswith(FIXED_STYLE_SENTENCE),
                f"Stage-1 in-place end shot {u['id']} must not repeat whole-film style sentence",
            )
            ingest_bytes(slug, u["id"], f"{u['id']}-img".encode(), f"{u['id']}.png", projects_root=self.projects)
            set_review(slug, u["id"], "approved", version="v1", projects_root=self.projects)

        ready_act1, blockers_act1 = phase4_status(load_manifest(slug, self.projects), project_root=proj, act="01")
        self.assertTrue(ready_act1, blockers_act1)

        # Rolling multi-episode append: add unapproved Act 02 shot + new Act 02 entity -> Act 01 stays unlocked!
        sync_units(
            slug,
            [
                {"id": "ENT-EP2-LETTER", "layer": "entity", "entity_group": "props", "entity_id": "PRP-LETTER", "act": "00", "model": "seedream-5.5", "prompt": "纯灰底旧信封道具卡。"},
                {"id": "ACT02-S01-START", "layer": "shot", "act": "02", "shot_id": "ACT02-S01", "shot_order": 1, "keyframe_slot": "start", "model": "seedream-5.5", "refs": ["ENT-LIN-FACE", "ENT-EP2-LETTER"], "prompt": f"{FIXED_STYLE_SENTENCE}图1提供林晚，图2提供信封。"},
            ],
            {"02": ["第2集起势"]},
            self.projects,
            entities=[{"id": "PRP-LETTER", "group": "props", "name": "旧信封", "anchor_asset": "ENT-EP2-LETTER", "states": {"S0": "未拆"}}],
        )
        m_after = load_manifest(slug, self.projects)
        self.assertTrue(phase4_status(m_after, project_root=proj, act="01")[0])
        ready_act2, blockers_act2 = phase4_status(m_after, project_root=proj, act="02")
        self.assertFalse(ready_act2)
        self.assertIn("ACT02-S01-START", blockers_act2)
        self.assertIn("ENT-EP2-LETTER", blockers_act2)

    def test_templates_and_skills_contain_no_poison_pills_or_ghost_flags(self):
        poison_tokens = ("CLI 写 {{", "图1（{{", "图2（{{", "抖音安全区", "互动栏", "28%字幕区", "无文字水印", "无文字与水印")
        for path in (BLUEPRINT_PATH, MARKUP_SPEC_PATH):
            units, _, _ = parse_document(path)
            self.assertGreater(len(units), 0, f"Expected prompt units in {path}")
            for unit in units:
                prompt_text = str(unit.get("prompt") or "")
                prompt_cn = str(unit.get("prompt_cn") or "")
                for tok in poison_tokens:
                    self.assertNotIn(tok, prompt_text, f"Poison token {tok!r} in {path.name}:{unit['id']}")
                self.assertNotIn("纯中文提示词可省略本块", prompt_cn, f"Placeholder leaked into prompt_cn in {path.name}")

        # Seedream recipes code blocks must not mix web 图1 and CLI {{alias}}.
        seedream_text = SEEDREAM_RECIPES_PATH.read_text(encoding="utf-8")
        for block in re.findall(r"```text\n(.*?)```", seedream_text, re.DOTALL):
            for tok in ("CLI 写 {{", "图1（{{", "图2（{{", "图3（{{"):
                self.assertNotIn(tok, block, f"Mixed channel syntax {tok!r} in seedream-5.5/recipes.md")

        # Script template must obey zero-CLI rule; visual bible must not suggest BGM/score.
        script_tpl = SCRIPT_TEMPLATE_PATH.read_text(encoding="utf-8")
        self.assertNotIn("studio.py", script_tpl)
        self.assertNotIn("本文件写实", script_tpl)
        self.assertIn("45–120 秒", script_tpl)
        self.assertIn("悬念卡点", script_tpl)

        bible_text = VISUAL_BIBLE_PATH.read_text(encoding="utf-8")
        for forbidden in ("声景基调", "少配乐", "低音铺底"):
            self.assertNotIn(forbidden, bible_text)

        # Gatekeeper skill & rubrics must not retain M3-reserved labels, ghost CLI flags, or legacy local-transcoder ban.
        for gk_file in (REPO_ROOT / "skills/gatekeeper-finisher").rglob("*.md"):
            content = gk_file.read_text(encoding="utf-8")
            for ghost in ("M3 预留", "M3阶段预留", "--every 1", "--detect-subs", "seams", "不依赖本地命令行转码工具"):
                self.assertNotIn(ghost, content, f"Ghost/stale token {ghost!r} in {gk_file.relative_to(REPO_ROOT)}")

        # Batch 4 cleanup guards: no casting sheet, bleached-white, 10%, 双唇轻闭蓄势, 三分之二斜角, or 3D 粗白模 in active recipes/blueprint.
        for cleaned_path, banned_tokens in (
            (REPO_ROOT / "registry/models/nano-banana-2.1/recipes.md", ("film casting sheet", "bleached-white", "占画宽约10%", "双唇轻闭蓄势")),
            (SEEDREAM_RECIPES_PATH, ("占画宽约10%", "双唇轻闭蓄势", "三分之二斜角", "不含一次性雨湿、伤痕或泪痕")),
            (SEEDANCE_25_RECIPES_PATH, ("3D 粗白模", "林晚（V.O.）")),
            (BLUEPRINT_PATH, ("占画宽约10%", "双唇轻闭蓄势", "三分之二斜角")),
        ):
            txt = cleaned_path.read_text(encoding="utf-8")
            for tok in banned_tokens:
                self.assertNotIn(tok, txt, f"Batch 4 banned token {tok!r} still present in {cleaned_path.relative_to(REPO_ROOT)}")

    def test_seedance_25_and_20_recipes_pass_video_linter_zero_p0(self):
        # Build a valid approved project so full manifest/phase4 checks run during video lint.
        slug = "recipes_video_ok"
        init_project(slug, "视频配方实跑", platform="cinema-16x9", projects_root=self.projects)
        proj = self.projects / slug
        style = "真人实拍写实电影照片质感，35mm 彩色负片细颗粒，冷青雨夜窗光配暖钨台灯。"
        (proj / "01_script_pack.md").write_text(f"# 《测试》\n- **全片固定风格句**：{style}\n", encoding="utf-8")
        lock_script(slug, self.projects)
        sync_units(
            slug,
            [
                {"id": "ENT-LIN-FACE", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-LIN", "act": "00", "model": "seedream-5.5", "prompt": "林晚洁净锚图"},
                {"id": "HERO-LOOKDEV", "layer": "hero", "act": "00", "model": "seedream-5.5", "prompt": style},
                {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "keyframe_slot": "start", "model": "seedream-5.5", "refs": ["ENT-LIN-FACE"], "prompt": f"{style}首帧"},
                {"id": "ACT01-S01-END", "layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_order": 1, "keyframe_slot": "end", "model": "seedream-5.5", "refs": ["ACT01-S01-START"], "prompt": f"{style}尾帧"},
            ],
            projects_root=self.projects,
            entities=[{"id": "ACT-LIN", "group": "actors", "name": "林晚", "anchors": ["ENT-LIN-FACE"], "tone_notes": "沉静低缓女声", "ref_audio_path": "assets/audio/ACT-LIN_ref.wav"}],
        )
        (proj / "assets" / "audio" / "ACT-LIN_ref.wav").write_bytes(b"RIFF-fake-wav")
        for uid in ("ENT-LIN-FACE", "HERO-LOOKDEV", "ACT01-S01-START", "ACT01-S01-END"):
            ingest_bytes(slug, uid, f"{uid}-img".encode(), f"{uid}.png", projects_root=self.projects)
            set_review(slug, uid, "approved", version="v1", projects_root=self.projects)
        self.assertEqual(0, self._run_cli_lint(slug, mode="ready"))
        manifest = load_manifest(slug, self.projects)

        # 1. Extract REAL Recipe 1 block from registry/models/seedance-2.5/recipes.md and run video_linter!
        r25_text = SEEDANCE_25_RECIPES_PATH.read_text(encoding="utf-8")
        m = re.search(r"```text\n(.*?)```", r25_text, re.DOTALL)
        self.assertIsNotNone(m, "Recipe 1 code block missing in seedance-2.5/recipes.md")
        recipe1_body = m.group(1).replace("<整部戏逐字锁死的摄影机/胶片/色调句>。", style).replace("<整部戏逐字锁死的摄影机/胶片/色调句>", style)
        script_25 = (
            "# 《2.5配方实测》E01（Seedance 2.5）\n\n"
            "| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |\n|---|---|---|---|---|---|---|\n"
            "| S01 | 13s | 对峙 | 复合缓推 | 林晚、陈默 | 茶馆 | 林晚/陈默对白 |\n"
            "| S02 | 12s | 编辑 | 固定 | 男子 | 茶馆 | 无 |\n\n"
            "<!-- 生成参考\n"
            "S01: --ref 林晚=unit:ENT-LIN-FACE --ref 干声=file:assets/audio/ACT-LIN_ref.wav\n"
            "S02: first-frame=unit:ACT01-S01-START last-frame=unit:ACT01-S01-END\n"
            "-->\n\n"
            f"## S01\n\n{recipe1_body.strip()}\n\n"
            "## S02\n\n"
            f"基础视觉风格：{style}\n"
            "严格编辑视频1：保持视频1的构图、机位、光影与其余时段表演完全不变，仅在视频1 的 4s-6s 将右侧穿灰衣男子的动作从端杯喝咖啡修改为弯腰擦拭桌面，画面中所有出镜角色全程不说话。\n"
            "声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n"
        )
        res25 = lint_video_text(script_25, model_id="seedance-2.5", project_root=proj, manifest=manifest, act="01")
        self.assertEqual("PASS", res25["status"], res25["findings"])
        self.assertEqual(0, res25["p0"])

        # 2. Seedance 2.0 recipe syntax: {台词}, 镜头1/镜头2 without timestamps, and start+end dual-slot binding.
        self.assertIn("{今天不回去了}", SEEDANCE_20_RECIPES_PATH.read_text(encoding="utf-8"))
        script_20 = (
            "# 《2.0配方实测》E01（Seedance 2.0 Fast VIP）\n\n"
            "| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |\n|---|---|---|---|---|---|---|\n"
            "| S01 | 8s | 对白 | 缓推 | 林晚 | 茶馆 | 林晚：{今天不回去了} |\n\n"
            "<!-- 生成参考\n"
            "S01: first-frame=unit:ACT01-S01-START last-frame=unit:ACT01-S01-END\n"
            "-->\n\n"
            "## S01\n\n"
            f"基础视觉风格：{style}\n"
            "镜头1：中景缓推，她微抬头嘴唇随每个字清晰地一开一合轻声说 {今天不回去了}。\n"
            "镜头2：切特写，桌角雨水轻敲窗玻璃。<远处隐约传来公交车刹车声>\n"
            "声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。\n"
        )
        res20 = lint_video_text(script_20, model_id="seedance-2.0", project_root=proj, manifest=manifest, act="01")
        self.assertEqual("PASS", res20["status"], res20["findings"])
        self.assertEqual(0, res20["p0"])

    def test_registry_rules_regex_compilable_invalid_raises_and_freshness_fail_closed(self):
        # 1. All live registry model & platform cards must load cleanly, pass regex compile, and have valid dates.
        models = load_models()
        platforms = load_platforms()
        self.assertGreaterEqual(len(models), 5)
        self.assertGreaterEqual(len(platforms), 2)
        for mid, card in models.items():
            for bucket in ("hard_forbidden_patterns", "soft_warning_patterns"):
                for rule in card.get(bucket, []) or []:
                    re.compile(str(rule.get("pattern", "")), re.IGNORECASE)
            self.assertTrue(card.get("last_verified"), f"{mid} missing last_verified")
            self.assertGreater(int(card.get("stale_after_days", 0)), 0, f"{mid} invalid stale_after_days")
        self.assertEqual([], freshness_issues(today=date(2026, 12, 9)))

        # 2. Invalid regex in rules.json MUST raise RegistryError (never silently swallowed!).
        bad_reg = Path(self.temp.name) / "bad_registry"
        bad_dir = bad_reg / "models" / "broken-model"
        bad_dir.mkdir(parents=True)
        (bad_dir / "rules.json").write_text(
            json.dumps(
                {
                    "id": "broken-model",
                    "category": "image",
                    "status": "active",
                    "last_verified": "2026-11-27",
                    "stale_after_days": 45,
                    "hard_forbidden_patterns": [{"rule_id": "BROKEN", "pattern": "[unclosed", "message": "bad"}],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(RegistryError):
            load_models(bad_reg)
        with self.assertRaises(RegistryError):
            lint_manifest(
                {"schema_version": "1.0", "project": {"script_locked": True, "default_image_model": "broken-model"}, "entities": {}, "units": {"U1": {"id": "U1", "layer": "entity", "model": "broken-model", "prompt": "测试"}}},
                registry_root=bad_reg,
            )

        # 3. Freshness MUST fail-closed on missing last_verified, zero TTL, and future date.
        f_reg = Path(self.temp.name) / "fresh_reg"
        for name, payload in (
            ("missing_date", {"id": "missing_date", "stale_after_days": 30}),
            ("zero_ttl", {"id": "zero_ttl", "last_verified": "2026-11-27", "stale_after_days": 0}),
            ("future_date", {"id": "future_date", "last_verified": "2099-01-01", "stale_after_days": 30}),
        ):
            d = f_reg / "models" / name
            d.mkdir(parents=True)
            (d / "rules.json").write_text(json.dumps(payload), encoding="utf-8")
        issues = {item["id"]: item["message"] for item in freshness_issues(f_reg, today=date(2026, 11, 27))}
        self.assertIn("missing_date", issues)
        self.assertIn("zero_ttl", issues)
        self.assertIn("future_date", issues)

    def test_core_docs_line_and_char_budgets(self):
        # Measure by lines + characters (not UTF-8 bytes) so Chinese bilingual rules are not penalized 3x.
        for guide in sorted((REPO_ROOT / "registry/models").glob("*/guide.md")):
            text = guide.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertLessEqual(len(lines), 120, f"{guide.relative_to(REPO_ROOT)} exceeds 120-line budget ({len(lines)})")
            self.assertLessEqual(len(text), 4500, f"{guide.relative_to(REPO_ROOT)} exceeds 4500-char budget ({len(text)})")

        # recipes.md is an on-demand bilingual lookup library: relax ceiling to preserve prompt fidelity.
        # When a model's recipes exceed ~250 lines, split into a per-scenario recipes/ subdirectory.
        for recipe in sorted((REPO_ROOT / "registry/models").glob("*/recipes.md")):
            text = recipe.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertLessEqual(len(lines), 250, f"{recipe.relative_to(REPO_ROOT)} exceeds 250-line ceiling ({len(lines)}); consider splitting into recipes/")
            self.assertLessEqual(len(text), 20000, f"{recipe.relative_to(REPO_ROOT)} exceeds 20000-char ceiling ({len(text)}); consider splitting into recipes/")

        for skill in sorted((REPO_ROOT / "skills").glob("*/SKILL.md")):
            text = skill.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertLessEqual(len(lines), 80, f"{skill.relative_to(REPO_ROOT)} exceeds 80-line budget ({len(lines)})")
            self.assertLessEqual(len(text), 6000, f"{skill.relative_to(REPO_ROOT)} exceeds 6000-char budget ({len(text)})")


if __name__ == "__main__":
    unittest.main()
