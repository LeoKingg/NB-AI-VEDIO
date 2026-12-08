from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from engine.linter import active_observations_for_models, lint_manifest, summary
from engine.parser import parse_document_text, parse_storyboard_text
from engine.registry import RegistryError, load_models, load_platforms, validate_model_patterns


def model_card(model_id="mock-model-z", max_refs=1):
    return {
        "id": model_id,
        "category": "image",
        "status": "active",
        "last_verified": "2026-11-27",
        "stale_after_days": 45,
        "capabilities": {
            "languages": ["zh", "en"],
            "max_refs": max_refs,
            "resolutions": ["1K", "2K"],
            "aspect_ratios": ["9:16", "16:9"],
            "require_cn_translation_when_en": True,
        },
        "advisory": {"soft_min_chars": 10, "soft_max_chars": 400, "check_ref_role_assignment": True},
        "hard_forbidden_patterns": [],
        "soft_warning_patterns": [{"rule_id": "SOFT", "pattern": "8K", "message": "soft"}],
        "hooks": ["camera_prestaging_advisory"],
    }


class RegistryAndLinterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.registry = Path(self.temp.name) / "registry"
        folder = self.registry / "models" / "mock-model-z"
        folder.mkdir(parents=True)
        (folder / "rules.json").write_text(json.dumps(model_card()), encoding="utf-8")
        (folder / "guide.md").write_text("guide", encoding="utf-8")

    def test_invalid_combined_advisory_fails_closed(self):
        with self.assertRaises(RegistryError):
            validate_model_patterns({"soft_warning_patterns": [{"rule_id": "combo", "all_patterns": ["valid", "["]}]})

    def tearDown(self):
        self.temp.cleanup()

    def manifest(self, prompt="A full English narrative prompt for testing", prompt_cn="", include_hero=True):
        units = {
            "U1": {
                "id": "U1",
                "layer": "shot",
                "kind": "image",
                "model": "mock-model-z",
                "aspect_ratio": "9:16",
                "resolution": "2K",
                "prompt": prompt,
                "prompt_cn": prompt_cn,
                "refs": [],
            }
        }
        if include_hero:
            units["HERO-LOOKDEV"] = {
                "id": "HERO-LOOKDEV",
                "layer": "hero",
                "kind": "image",
                "model": "mock-model-z",
                "aspect_ratio": "9:16",
                "resolution": "2K",
                "prompt": "写实定调帧",
                "refs": [],
                "review_status": "approved",
                "approved_version": "v1",
                "dirty": False,
                "versions": [{"version": "v1", "file": "assets/generated/HERO-LOOKDEV_v1.png"}],
            }
        return {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "mock-model-z"},
            "entities": {"actors": {}, "spaces": {}, "props": {}},
            "units": units,
        }

    def test_dynamic_model_discovery_needs_no_engine_change(self):
        self.assertIn("mock-model-z", load_models(self.registry))
        self.assertEqual("PASS", summary(lint_manifest(self.manifest("中文真实电影中近景，暖黄台灯侧光。"), self.registry))["status"])

    def test_chinese_prompt_with_acronyms_does_not_false_trigger_bilingual(self):
        prompt = "35mm 眼平中景，夜雨街道停着一辆黑色 SUV，车厢内弱 LED 顶光与 iPhone 屏幕冷蓝反光照亮半张侧脸，POV 纵深自然胶片颗粒。"
        result = summary(lint_manifest(self.manifest(prompt, prompt_cn=""), self.registry))
        rules = {item["rule_id"] for item in result["findings"]}
        self.assertEqual("PASS", result["status"])
        self.assertNotIn("ENG-BILINGUAL", rules)

    def test_p0_gates_and_p1_advisory(self):
        data = self.manifest("English narrative film still TODO 8K")
        data["project"]["script_locked"] = False
        data["units"]["U1"]["refs"] = ["MISSING", "SECOND"]
        data["units"]["U1"]["aspect_ratio"] = "16:10"
        data["units"]["U1"]["resolution"] = "4K"
        result = summary(lint_manifest(data, self.registry))
        rules = {item["rule_id"] for item in result["findings"]}
        self.assertTrue(
            {
                "ENG-SCRIPT-LOCK",
                "ENG-TODO",
                "ENG-MAX-REFS",
                "ENG-MISSING-REF",
                "ENG-BILINGUAL",
                "ENG-ASPECT-RATIO",
                "ENG-RESOLUTION",
                "SOFT",
            }.issubset(rules)
        )
        self.assertEqual("FAIL", result["status"])
        passed = summary(lint_manifest(self.manifest("A moody 50mm rainy night film still.", "雨夜 50mm 电影静帧"), self.registry))
        self.assertEqual("PASS", passed["status"])

    def test_ready_mode_blocks_unapproved_hero_dirty_ref_dangling_and_abstract_refs(self):
        # Missing HERO-LOOKDEV blocks shot in ready mode, warns P1 in plan mode.
        no_hero = self.manifest("中文写实电影中近景，暖灯斜照。", include_hero=False)
        ready_no_hero = {f.rule_id for f in lint_manifest(no_hero, self.registry, mode="ready")}
        plan_no_hero = {f.rule_id for f in lint_manifest(no_hero, self.registry, mode="plan")}
        self.assertIn("ENG-HERO-NOT-APPROVED", ready_no_hero)
        self.assertIn("ADV-HERO-PENDING", plan_no_hero)
        self.assertNotIn("ENG-HERO-NOT-APPROVED", plan_no_hero)

        # Dirty upstream entity, unbuilt declared anchor, abstract entity ID, and unknown speaker_id all trigger P0 in ready mode.
        data = self.manifest("图1提供人物，50mm 中近景。")
        data["entities"]["actors"]["ACT-A"] = {"name": "林晚", "anchors": ["ENT-DIRTY", "ENT-UNBUILT"]}
        data["units"]["ENT-DIRTY"] = {
            "id": "ENT-DIRTY",
            "layer": "entity",
            "model": "mock-model-z",
            "prompt": "人物洁净基准锚",
            "refs": [],
            "review_status": "approved",
            "approved_version": "v1",
            "dirty": True,
            "versions": [{"version": "v1", "file": "assets/generated/ENT-DIRTY_v1.png"}],
        }
        data["units"]["U1"]["refs"] = ["ENT-DIRTY"]
        data["units"]["U1"]["speaker_id"] = "ACT-UNKNOWN"
        rules_dirty = {f.rule_id for f in lint_manifest(data, self.registry, mode="ready")}
        self.assertIn("ENG-REF-DIRTY", rules_dirty)
        self.assertIn("ENG-UNKNOWN-SPEAKER", rules_dirty)

        data["units"]["U1"]["refs"] = ["ENT-UNBUILT"]
        data["units"]["U1"]["speaker_id"] = "ACT-A"
        rules_unbuilt = {f.rule_id for f in lint_manifest(data, self.registry, mode="ready")}
        self.assertIn("ENG-REF-NO-UNIT", rules_unbuilt)
        self.assertNotIn("ENG-UNKNOWN-SPEAKER", rules_unbuilt)

        data["units"]["U1"]["refs"] = ["ACT-A"]
        rules_abstract = {f.rule_id for f in lint_manifest(data, self.registry, mode="ready")}
        self.assertIn("ENG-REF-ABSTRACT-ENTITY", rules_abstract)

        # Parser preserves audio_bridge: none as literal "none" (not None) and parses speaker_id.
        parsed_units, _, _ = parse_document_text(
            "<!-- PROMPT_START: S1 -->\nlayer: shot\nspeaker_id: ACT-A\naudio_bridge: none\nprompt: |\n测试画面。\n<!-- PROMPT_END -->\n"
        )
        self.assertEqual("none", parsed_units[0]["audio_bridge"])
        self.assertEqual("ACT-A", parsed_units[0]["speaker_id"])

    def test_stub_m3_video_model_blocked_for_m1_image(self):
        data = self.manifest("测试镜头")
        data["units"]["U1"]["model"] = "seedance-2.5"
        result = summary(lint_manifest(data))
        rules = {item["rule_id"] for item in result["findings"]}
        self.assertEqual("FAIL", result["status"])
        self.assertIn("ENG-MODEL-STAGE", rules)

    def test_storyboard_markup_parser_preserves_english_colon_lines_and_entities(self):
        text = """
<!-- ENTITY_START: PRP-PHONE -->
group: props
name: 裂屏手机
states: {S0: 亮屏未接来电, S1: 黑屏反扣}
<!-- ENTITY_END -->

<!-- VISUAL_ARC_START: 01 -->
- 起势
- 余韵
<!-- VISUAL_ARC_END -->

<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
act: 01
shot_id: ACT01-S01
shot_order: 1
refs: [ENT-A, ENT-B]
est_duration_sec: 4.0
state_tags: {PRP-PHONE: S0}
planned_camera_move: rack-focus
prompt: |
Subject: A tired woman in a dark charcoal wool coat sitting in the left third.
Lighting: Cool blue phone screen glow from below, warm wet sodium streetlights outside.
Camera: 50mm shallow depth of field.
prompt_cn: |
主体：穿炭灰羊毛大衣的疲惫女性坐在画面左三分之一。
光线：下方手机屏幕冷蓝反光，窗外雨夜暖黄路灯。
镜头：50mm 浅景深。
<!-- PROMPT_END -->
"""
        units, arcs, entities = parse_document_text(text)
        self.assertEqual(["起势", "余韵"], arcs["01"])
        self.assertEqual("01", units[0]["act"])
        self.assertEqual(["ENT-A", "ENT-B"], units[0]["refs"])
        self.assertEqual(4.0, units[0]["est_duration_sec"])
        self.assertEqual({"PRP-PHONE": "S0"}, units[0]["state_tags"])
        self.assertIn("Subject: A tired woman", units[0]["prompt"])
        self.assertIn("Lighting: Cool blue", units[0]["prompt"])
        self.assertIn("Camera: 50mm", units[0]["prompt"])
        self.assertNotIn("Subject", units[0])
        self.assertEqual("亮屏未接来电", entities[0]["states"]["S0"])
        # Backwards-compatible 2-tuple helper remains intact.
        compat_units, compat_arcs = parse_storyboard_text(text)
        self.assertEqual(1, len(compat_units))
        self.assertEqual(["起势", "余韵"], compat_arcs["01"])

    def test_referenced_unit_ready_vs_plan_mode_and_prestaging_hook(self):
        root = Path(self.temp.name) / "project"
        root.mkdir()
        data = self.manifest("图1提供角色，图2提供雨夜空间，50mm 浅景深中近景。")
        data["units"]["REF"] = {"id": "REF", "layer": "entity", "model": "mock-model-z", "prompt": "参考角色锚图", "refs": [], "versions": []}
        data["units"]["U1"].update({"refs": ["REF"], "shot_id": "ACT01-S01", "keyframe_slot": "start", "planned_camera_move": "rack-focus"})

        # In planning mode, unapproved upstream reference is P1 (non-blocking), and rack-focus hook emits P1 advisory.
        plan_res = summary(lint_manifest(data, self.registry, root, mode="plan"))
        plan_rules = {item["rule_id"] for item in plan_res["findings"]}
        self.assertEqual("PASS", plan_res["status"])
        self.assertIn("ADV-REF-PENDING", plan_rules)
        self.assertIn("ADV-PRESTAGE-END", plan_rules)

        # In ready mode, unapproved upstream reference is P0 blocking.
        ready_rules = {item.rule_id for item in lint_manifest(data, self.registry, root, mode="ready")}
        self.assertIn("ENG-REF-NOT-APPROVED", ready_rules)

        # Approving REF on disk and adding sibling end slot clears both.
        asset = root / "assets" / "ref.png"
        asset.parent.mkdir()
        asset.write_bytes(b"image")
        data["units"]["REF"].update({"approved_version": "v1", "versions": [{"version": "v1", "file": "assets/ref.png"}]})
        data["units"]["U1-END"] = {
            "id": "U1-END",
            "layer": "shot",
            "shot_id": "ACT01-S01",
            "keyframe_slot": "end",
            "model": "mock-model-z",
            "prompt": "焦点移至后景虚化人物清晰呈现。",
            "refs": ["REF"],
        }
        after_rules = {item.rule_id for item in lint_manifest(data, self.registry, root, mode="ready")}
        self.assertNotIn("ENG-REF-NOT-APPROVED", after_rules)
        self.assertNotIn("ENG-REF-NOT-ON-DISK", after_rules)
        self.assertNotIn("ADV-PRESTAGE-END", after_rules)

    def test_linter_warns_nb_weak_reframe_verb_and_unexcluded_multistate_prop(self):
        root = Path(self.temp.name) / "nb_proj"
        root.mkdir()
        (root / "assets").mkdir()
        (root / "assets" / "hall.jpg").write_bytes(b"hall")
        (root / "assets" / "prop.jpg").write_bytes(b"prop")
        (root / "assets" / "hero.jpg").write_bytes(b"hero")
        data = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "nano-banana-2.1"},
            "entities": {
                "spaces": {"SPC-HALL": {"name": "大堂", "master_asset": "ENT-HALL"}},
                "props": {"PRP-BOWL": {"name": "热面", "anchor_asset": "ENT-BOWL", "states": {"S0": "热面", "S1": "加蛋"}}},
            },
            "units": {
                "ENT-HALL": {
                    "id": "ENT-HALL", "layer": "entity", "entity_group": "spaces", "entity_id": "SPC-HALL",
                    "model": "nano-banana-2.1", "aspect_ratio": "16:9", "resolution": "1K",
                    "prompt": "Wide empty noodle shop hall.", "prompt_cn": "大堂空景。",
                    "review_status": "approved", "approved_version": "v1",
                    "versions": [{"version": "v1", "file": "assets/hall.jpg"}],
                },
                "ENT-BOWL": {
                    "id": "ENT-BOWL", "layer": "entity", "entity_group": "props", "entity_id": "PRP-BOWL",
                    "model": "nano-banana-2.1", "aspect_ratio": "16:9", "resolution": "1K",
                    "prompt": "Bowl and egg.", "prompt_cn": "面碗与卤蛋。",
                    "review_status": "approved", "approved_version": "v1",
                    "versions": [{"version": "v1", "file": "assets/prop.jpg"}],
                },
                "HERO-LOOKDEV": {
                    "id": "HERO-LOOKDEV", "layer": "hero", "model": "nano-banana-2.1",
                    "aspect_ratio": "16:9", "resolution": "1K",
                    "prompt": "Hero tone.", "prompt_cn": "定调。",
                    "review_status": "approved", "approved_version": "v1",
                    "versions": [{"version": "v1", "file": "assets/hero.jpg"}],
                },
                "SHOT-WEAK": {
                    "id": "SHOT-WEAK", "layer": "shot", "act": "01", "lens_mm": 85, "shot_size": "MCU",
                    "model": "nano-banana-2.1", "aspect_ratio": "16:9", "resolution": "1K",
                    "refs": ["ENT-HALL", "ENT-BOWL"],
                    "prompt": "Image 1 sets the room; Image 2 supplies the bowl.",
                    "prompt_cn": "图1设定房间，图2提供面碗。",
                },
                "SHOT-GOOD": {
                    "id": "SHOT-GOOD", "layer": "shot", "act": "01", "lens_mm": 85, "shot_size": "MCU",
                    "model": "nano-banana-2.1", "aspect_ratio": "16:9", "resolution": "1K",
                    "refs": ["ENT-HALL", "ENT-BOWL"],
                    "ref_excludes": {"ENT-BOWL": "不继承小碟卤蛋"},
                    "prompt": "Combine the provided images into a 85mm close-up, ignoring the egg in Image 2.",
                    "prompt_cn": "重构85mm近景，忽略图2卤蛋。",
                },
            },
        }
        res = summary(lint_manifest(data, project_root=root, mode="ready"))
        weak_rules = {f["rule_id"] for f in res["findings"] if f.get("unit_id") == "SHOT-WEAK"}
        good_rules = {f["rule_id"] for f in res["findings"] if f.get("unit_id") == "SHOT-GOOD"}
        self.assertIn("NB-REFRAME-WEAK-VERB", weak_rules)
        self.assertIn("NB-PROP-STATES-NO-EXCLUDE", weak_rules)
        self.assertNotIn("NB-REFRAME-WEAK-VERB", good_rules)
        self.assertNotIn("NB-PROP-STATES-NO-EXCLUDE", good_rules)

    def test_cli_alias_refs_and_space_asset_consistency_advisories(self):
        # Real seedream-5.5 card supports {{alias}} when refs exist, and flags space-plate bokeh, meta-flip, negative-recall.
        data = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "seedream-5.5"},
            "entities": {"actors": {}, "spaces": {"SPC-BISTRO": {"master_asset": "ENT-MASTER"}}, "props": {}},
            "units": {
                "ENT-MASTER": {
                    "id": "ENT-MASTER",
                    "layer": "entity",
                    "entity_group": "spaces",
                    "entity_id": "SPC-BISTRO",
                    "kind": "image",
                    "model": "seedream-5.5",
                    "aspect_ratio": "16:9",
                    "resolution": "2K",
                    "prompt": "写实室内空间空景，前景虚化木桌，左窗内绝不出现长吧台，左右翻转透视。",
                    "refs": [],
                    "versions": [],
                },
                "ENT-SLICE": {
                    "id": "ENT-SLICE",
                    "layer": "entity",
                    "entity_group": "spaces",
                    "entity_id": "SPC-BISTRO",
                    "kind": "image",
                    "model": "seedream-5.5",
                    "aspect_ratio": "16:9",
                    "resolution": "2K",
                    "prompt": "以 {{主母板}} 为母版延展同一空间三排四列细木格窗与折角木门，全画面清晰可读。",
                    "refs": ["ENT-MASTER"],
                    "versions": [],
                },
                "SHOT-1": {
                    "id": "SHOT-1",
                    "layer": "shot",
                    "kind": "image",
                    "model": "seedream-5.5",
                    "aspect_ratio": "16:9",
                    "resolution": "2K",
                    "prompt": "{{主母板}} 提供靠窗空间，{{林夏}} 居中偏左，50mm 浅景深前景虚化松枝三明治构图。",
                    "refs": ["ENT-MASTER", "ENT-SLICE"],
                    "versions": [],
                },
                "BAD-DRAFT": {
                    "id": "BAD-DRAFT",
                    "layer": "shot",
                    "kind": "image",
                    "model": "seedream-5.5",
                    "aspect_ratio": "16:9",
                    "resolution": "2K",
                    "prompt": "未绑定参考图的 {{待填主体}} 占位符草稿。",
                    "refs": [],
                    "versions": [],
                },
            },
        }
        findings = lint_manifest(data, mode="plan")
        by_unit: dict[str, set[str]] = {}
        for f in findings:
            by_unit.setdefault(str(f.unit_id), set()).add(f.rule_id)

        self.assertIn("ADV-SCENE-ASSET-BOKEH", by_unit["ENT-MASTER"])
        self.assertIn("ADV-META-FLIP", by_unit["ENT-MASTER"])
        self.assertIn("ADV-NEGATIVE-RECALL", by_unit["ENT-MASTER"])
        # Valid {{alias}} on seedream-5.5 with refs must NOT trigger ENG-TODO or ADV-REF-ROLE.
        self.assertNotIn("ENG-TODO", by_unit.get("ENT-SLICE", set()))
        self.assertNotIn("ADV-SCENE-ASSET-BOKEH", by_unit.get("ENT-SLICE", set()))
        self.assertNotIn("ENG-TODO", by_unit.get("SHOT-1", set()))
        self.assertNotIn("ADV-REF-ROLE", by_unit.get("SHOT-1", set()))
        # Shot layer using bokeh/shallow DOF must NOT trigger ADV-SCENE-ASSET-BOKEH.
        self.assertNotIn("ADV-SCENE-ASSET-BOKEH", by_unit.get("SHOT-1", set()))
        # Draft {{待填...}} without refs MUST still be P0 ENG-TODO.
        self.assertIn("ENG-TODO", by_unit["BAD-DRAFT"])

    def test_observations_preflight_advisory_matches_active_models_only(self):
        obs_path = Path(self.temp.name) / "observations.md"
        obs_path.write_text(
            "# L1\n\n"
            "### `OBS-001`｜活跃观察\n"
            "- **状态**：`observing`（验证进度：`1/3`）\n"
            "- **涉及模型 / 环节**：`mock-model-z`（Stage 1）\n\n"
            "### `OBS-002`｜满三次待晋升\n"
            "- **状态**：`ready-for-candidate`（验证进度：`3/3`）\n"
            "- **涉及模型 / 环节**：`mock-model-z`（Stage 0）\n\n"
            "### `OBS-003`｜通用分镜条目\n"
            "- **状态**：`hypothesis`（验证进度：`0/3`）\n"
            "- **涉及模型 / 环节**：Stage 1 分镜\n\n"
            "### `OBS-004`｜已晋升应忽略\n"
            "- **状态**：`promoted`\n"
            "- **涉及模型 / 环节**：`mock-model-z`\n\n"
            "### `OBS-005`｜已淘汰应忽略\n"
            "- **状态**：`discarded`\n"
            "- **涉及模型 / 环节**：`mock-model-z`\n\n"
            "### `OBS-006`｜其他模型应忽略\n"
            "- **状态**：`observing`\n"
            "- **涉及模型 / 环节**：`seedance-2.5`\n",
            encoding="utf-8",
        )
        active = active_observations_for_models({"mock-model-z"}, observations_path=obs_path, include_generic=True)
        self.assertEqual(["OBS-001", "OBS-002", "OBS-003"], [x["id"] for x in active])

        res = summary(
            lint_manifest(
                self.manifest("中文写实电影中近景，暖灯斜照。"),
                registry_root=self.registry,
                observations_path=obs_path,
            )
        )
        self.assertEqual("PASS", res["status"])
        obs_findings = [f for f in res["findings"] if f["rule_id"] == "ADV-OBS-PREFLIGHT"]
        self.assertEqual(1, len(obs_findings))
        msg = obs_findings[0]["message"]
        self.assertIn("OBS-001(observing)", msg)
        self.assertIn("OBS-002(ready-for-candidate)", msg)
        self.assertIn("OBS-003(hypothesis)", msg)
        self.assertIn("OBS-002 已满 3/3", msg)
        self.assertNotIn("OBS-004", msg)
        self.assertNotIn("OBS-005", msg)
        self.assertNotIn("OBS-006", msg)

    def test_retrospective_advisory_rules_hit_and_avoid_false_positives(self):
        proj = Path(self.temp.name) / "retro_proj"
        proj.mkdir()
        (proj / "00_style_matrix.md").write_text("> 基线：主力生图 `seedream-5.5`\n", encoding="utf-8")
        (proj / "00_geometry_fact_card.md").write_text(
            "# 事实卡\n- **动态时间锚点**：右墙挂钟仅锁位置禁锁读数。\n",
            encoding="utf-8",
        )
        manifest = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "nano-banana-2.1"},
            "entities": {"actors": {}, "spaces": {}, "props": {}},
            "units": {
                "PROP-BAD": {
                    "id": "PROP-BAD",
                    "layer": "entity",
                    "entity_group": "props",
                    "model": "nano-banana-2.1",
                    "prompt": "Overhead film prop sheet on neutral grey backdrop.",
                    "prompt_cn": "俯拍道具图。",
                    "review_status": "approved",
                    "approved_version": "v1",
                    "versions": [{"version": "v1", "file": "assets/generated/p.png"}],
                },
                "SHOT-BAD": {
                    "id": "SHOT-BAD",
                    "layer": "shot",
                    "act": "01",
                    "model": "nano-banana-2.1",
                    "refs": ["PROP-BAD"],
                    "prompt": (
                        "Edit Image 1 directly. Turn the window outside into night and switch the pendant lamp on. "
                        "Extract the man from Image 2 and the woman from Image 3 and seat them at the table. "
                        "Place utility bills on the tabletop, keep the wall clock unchanged, and show the postcard "
                        "with curled edges underneath the clear glass."
                    ),
                    "prompt_cn": "中文对照。",
                },
                "SHOT-GOOD": {
                    "id": "SHOT-GOOD",
                    "layer": "shot",
                    "act": "01",
                    "model": "nano-banana-2.1",
                    "refs": ["PROP-BAD"],
                    "prompt": (
                        "Edit Image 1 directly as the locked night-room plate. Adjust the wall clock hands to 11:20. "
                        "Keep the faded postcard flat underneath the thick 8mm glass slab."
                    ),
                    "prompt_cn": "中文对照。",
                },
            },
        }
        # Point PROP-BAD file onto disk so ready mode does not emit ENG-REF-NOT-ON-DISK.
        (proj / "assets" / "generated").mkdir(parents=True)
        (proj / "assets" / "generated" / "p.png").write_bytes(b"img")

        findings = lint_manifest(manifest, project_root=proj, observations_path=Path(self.temp.name) / "missing_obs.md")
        by_unit: dict[str, set[str]] = {}
        for f in findings:
            by_unit.setdefault(str(f.unit_id), set()).add(f.rule_id)

        self.assertIn("ADV-MODEL-DRIFT", by_unit.get("None", set()))
        self.assertIn("ADV-PROP-META-WORDS", by_unit["PROP-BAD"])
        self.assertIn("ADV-GLASS-CURLED-CONFLICT", by_unit["SHOT-BAD"])
        self.assertIn("ADV-EDIT-OVERLOAD", by_unit["SHOT-BAD"])
        self.assertIn("ADV-TIME-ANCHOR-MISSING", by_unit["SHOT-BAD"])
        # Compliant SHOT-GOOD must NOT trigger any of the four unit-level advisories.
        for rule in ("ADV-PROP-META-WORDS", "ADV-GLASS-CURLED-CONFLICT", "ADV-EDIT-OVERLOAD", "ADV-TIME-ANCHOR-MISSING"):
            self.assertNotIn(rule, by_unit.get("SHOT-GOOD", set()))

    def test_cinema_239x1_platform_and_ai_plastic_advisory(self):
        platforms = load_platforms()
        self.assertIn("cinema-239x1", platforms)
        self.assertEqual("21:9", platforms["cinema-239x1"]["aspect_ratio"])
        self.assertEqual("2.39:1", platforms["cinema-239x1"]["target_cinema_ratio"])

        data = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "nano-banana-2.1", "platform": "cinema-239x1"},
            "entities": {"actors": {}, "spaces": {}, "props": {}},
            "units": {
                "HERO-LOOKDEV": {
                    "id": "HERO-LOOKDEV",
                    "layer": "hero",
                    "act": "00",
                    "model": "nano-banana-2.1",
                    "aspect_ratio": "21:9",
                    "resolution": "2K",
                    "refs": [],
                    "prompt": "Live-action 35mm still, subtle chromatic aberration on window frames, realistic skin.",
                    "prompt_cn": "真人实拍 35mm 静帧，窗框边缘极轻微色散，自然肤质。",
                },
                "SHOT-PLASTIC": {
                    "id": "SHOT-PLASTIC",
                    "layer": "shot",
                    "act": "01",
                    "model": "nano-banana-2.1",
                    "aspect_ratio": "21:9",
                    "resolution": "2K",
                    "refs": [],
                    "prompt": "Unreal Engine look masterpiece, raw chromatic aberration everywhere.",
                    "prompt_cn": "虚幻引擎质感，全局色散。",
                },
            },
        }
        findings = lint_manifest(data, mode="plan", observations_path=Path(self.temp.name) / "missing_obs.md")
        by_unit: dict[str, set[str]] = {}
        for f in findings:
            by_unit.setdefault(str(f.unit_id), set()).add(f.rule_id)
        self.assertNotIn("ADV-AI-PLASTIC-TERMS", by_unit.get("HERO-LOOKDEV", set()))
        self.assertIn("ADV-AI-PLASTIC-TERMS", by_unit.get("SHOT-PLASTIC", set()))

    def test_prop_state_machine_continuity_and_ref_excludes(self):
        doc = """
<!-- ENTITY_START: ACT-A -->
group: actors
name: 旅人甲
anchors: [ENT-A-ROOT]
<!-- ENTITY_END -->

<!-- ENTITY_START: PRP-UMBRELLA -->
group: props
name: 黑油纸伞
anchor_asset: ENT-UMB-REF
states: {S0: 甲独持, S1: 乙独持且甲空手}
<!-- ENTITY_END -->

<!-- PROMPT_START: ENT-A-ROOT -->
layer: entity
entity_group: actors
entity_id: ACT-A
act: 00
model: seedream-5.5
aspect_ratio: 16:9
resolution: 2K
refs: []
prompt: 纯灰底双视图，旅人甲身穿深青布袍，右手握着闭合黑油纸伞。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
act: 01
shot_id: ACT01-S01
shot_order: 1
keyframe_slot: start
model: seedream-5.5
aspect_ratio: 16:9
resolution: 2K
refs: [ENT-A-ROOT]
state_tags: {PRP-UMBRELLA: S0}
prompt: 图1提供旅人甲站于檐下持伞。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT01-S02-START -->
layer: shot
act: 01
shot_id: ACT01-S02
shot_order: 2
keyframe_slot: start
model: seedream-5.5
aspect_ratio: 16:9
resolution: 2K
refs: [ENT-A-ROOT]
state_tags: {PRP-UMBRELLA: S1}
state_transitions: {PRP-UMBRELLA: "S0->S1 | 旅人甲递伞给旅人乙并松手"}
ref_excludes: {ENT-A-ROOT: "仅继承旅人甲面貌与布袍，不继承旧黑油纸伞"}
prompt: 图1仅继承旅人甲面貌与布袍，旅人甲松手后空手站在廊下。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT01-S03-START -->
layer: shot
act: 01
shot_id: ACT01-S03
shot_order: 3
keyframe_slot: start
model: seedream-5.5
aspect_ratio: 16:9
resolution: 2K
refs: [ENT-A-ROOT]
state_tags: {PRP-UMBRELLA: S1}
prompt: 图1提供旅人甲在桥头回望。
<!-- PROMPT_END -->
"""
        units, _, entities = parse_document_text(doc)
        actors = {e["id"]: e for e in entities if e["group"] == "actors"}
        props = {e["id"]: e for e in entities if e["group"] == "props"}
        manifest = {
            "schema_version": "1.0",
            "project": {"script_locked": True, "default_image_model": "seedream-5.5"},
            "entities": {"actors": actors, "spaces": {}, "props": props},
            "units": {u["id"]: u for u in units},
        }
        # Valid transition S0->S1 passes 0 P0, and S03 triggers P1 ADV-REF-PROP-CARRYOVER (since ENT-A-ROOT mentions 黑油纸伞 without ref_excludes).
        res_ok = summary(lint_manifest(manifest, mode="plan", observations_path=Path(self.temp.name) / "missing_obs.md"))
        self.assertEqual("PASS", res_ok["status"], res_ok["findings"])
        s02_rules = {f["rule_id"] for f in res_ok["findings"] if f["unit_id"] == "ACT01-S02-START"}
        s03_rules = {f["rule_id"] for f in res_ok["findings"] if f["unit_id"] == "ACT01-S03-START"}
        self.assertNotIn("ADV-REF-PROP-CARRYOVER", s02_rules)
        self.assertIn("ADV-REF-PROP-CARRYOVER", s03_rules)

        # Adding ref_excludes to S03 clears ADV-REF-PROP-CARRYOVER.
        manifest["units"]["ACT01-S03-START"]["ref_excludes"] = {"ENT-A-ROOT": "不继承定妆照手持黑油纸伞"}
        res_clean = summary(lint_manifest(manifest, mode="plan", observations_path=Path(self.temp.name) / "missing_obs.md"))
        s03_rules_clean = {f["rule_id"] for f in res_clean["findings"] if f["unit_id"] == "ACT01-S03-START"}
        self.assertNotIn("ADV-REF-PROP-CARRYOVER", s03_rules_clean)

        # Unexplained state reset S1 -> S0 in S03 triggers P0 ENG-STATE-CONTINUITY.
        manifest["units"]["ACT01-S03-START"]["state_tags"] = {"PRP-UMBRELLA": "S0"}
        res_reset = summary(lint_manifest(manifest, mode="plan", observations_path=Path(self.temp.name) / "missing_obs.md"))
        self.assertEqual("FAIL", res_reset["status"])
        self.assertIn("ENG-STATE-CONTINUITY", {f["rule_id"] for f in res_reset["findings"] if f["unit_id"] == "ACT01-S03-START"})

        # Explicit return transition S1->S0 clears ENG-STATE-CONTINUITY.
        manifest["units"]["ACT01-S03-START"]["state_transitions"] = {"PRP-UMBRELLA": "S1->S0 | 旅人乙将伞归还旅人甲"}
        res_return = summary(lint_manifest(manifest, mode="plan", observations_path=Path(self.temp.name) / "missing_obs.md"))
        self.assertEqual("PASS", res_return["status"], res_return["findings"])

        # Same-shot conflict between state_tags and state_transitions target triggers P0 ENG-STATE-TRANSITION.
        manifest["units"]["ACT01-S03-START"]["state_tags"] = {"PRP-UMBRELLA": "S1"}
        res_conflict = summary(lint_manifest(manifest, mode="plan", observations_path=Path(self.temp.name) / "missing_obs.md"))
        self.assertEqual("FAIL", res_conflict["status"])
        self.assertIn("ENG-STATE-TRANSITION", {f["rule_id"] for f in res_conflict["findings"] if f["unit_id"] == "ACT01-S03-START"})


if __name__ == "__main__":
    unittest.main()
