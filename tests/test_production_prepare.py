import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import production_prepare as prep
from engine.ingest import ingest_bytes
from engine.manifest import ManifestError, init_project, load_manifest, lock_script, set_review, sync_units
from tests.test_video_linter_and_post import VALID_VIDEO_MD


def unit(uid, layer, extra="", prompt="暗房内的木门紧闭，门边放着一杯温水。"):
    act = "01" if layer == "shot" else "00"
    return (f"<!-- PROMPT_START: {uid} -->\nlayer: {layer}\nact: {act}\n"
            f"aspect_ratio: 16:9\nresolution: 2K\nmodel: seedream-5.5\n{extra}"
            f"prompt: |\n  {prompt}\n<!-- PROMPT_END -->\n")


BASE = unit("ENT-M", "entity", "entity_group: spaces\nentity_id: ROOM\n")
HERO = unit("HERO-LOOKDEV", "hero", "refs: [ENT-M]\n", "{{ENT-M}} 的窗边，少年靠墙坐。")
SHOTS = "".join(unit(f"ACT01-S01{n}-START", "shot",
                     f"refs: [HERO-LOOKDEV]\nshot_id: ACT01-S01{n}\nshot_order: {i}\nkeyframe_slot: start\n",
                     "{{HERO-LOOKDEV}} 的右侧留白，少年望着窗外。")
                for i, n in enumerate(("W", "C"), 1))


class PrepareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.projects = Path(tmp.name).resolve()
        self.root = self.projects / "film"
        init_project("film", "测试", platform="cinema-16x9", video_model="seedance-2.0", projects_root=self.projects)
        self.script = self.root / "01_script_pack.md"
        self.script.write_text("第一幕，少年推开老巷的木门，向林晚告别。", encoding="utf8")
        for name, result in (("_codex_cli", "cli"), ("_bound_thread", "thread"), ("codex_analysis.read_chat_model", "selected")):
            mocked = patch("engine.production_prepare." + name, return_value=result)
            mocked.start()
            self.addCleanup(mocked.stop)

    def lock(self):
        lock_script("film", self.projects)

    def prepare(self, stage, draft):
        calls = []
        def ask(cli, model, prompt, images):
            self.assertEqual(("cli", "selected"), (cli, model))
            calls.append((prompt, images))
            if "你是独立只读质检" in prompt:
                ids = json.loads(prompt.splitlines()[-1])["ids"]
                return json.dumps({"ids": ids, "verdict": "PASS", "note": ""})
            return draft
        with patch.object(prep, "_ask", side_effect=ask):
            prep._prepare(self.root, stage, "01", "cli", "thread")
        return calls

    def approve(self, uid):
        ingest_bytes("film", uid, uid.encode(), "actual.png", projects_root=self.projects)
        set_review("film", uid, "approved", version="v1", projects_root=self.projects)

    def test_locked_to_video_gates_and_receipts_through_real_sync_lint(self):
        with patch.object(prep, "_ask") as ask, self.assertRaisesRegex(ManifestError, "锁本"):
            prep.request_prepare("film", "bases", projects_root=self.projects)
        ask.assert_not_called()
        self.lock()
        self.assertEqual(2, len(self.prepare("bases", BASE)))
        prep.require_semantic_approval("film", "bases", "ENT-M", self.projects)
        with self.assertRaisesRegex(ManifestError, "挑片"):
            self.prepare("hero", HERO)
        self.approve("ENT-M")
        calls = self.prepare("hero", HERO)
        self.assertEqual([self.root / "assets/generated/ENT-M_v1.png"], calls[0][1])
        self.assertEqual(calls[0][1], calls[1][1])
        with self.assertRaisesRegex(ManifestError, "主视觉"):
            self.prepare("shots", SHOTS)
        self.approve("HERO-LOOKDEV")
        self.prepare("shots", SHOTS)
        self.approve("ACT01-S01W-START")
        with self.assertRaisesRegex(ManifestError, "ACT01-S01C"):
            self.prepare("video", VALID_VIDEO_MD)
        self.approve("ACT01-S01C-START")
        self.assertEqual(2, len(self.prepare("video", VALID_VIDEO_MD)))
        prep.require_semantic_approval("film", "video", "01", self.projects)
        self.assertTrue(all(s["done"] for s in prep.get_prepare("film", projects_root=self.projects)["steps"]))
        path = self.root / "shots/E01.md"
        path.write_text(path.read_text(encoding="utf8") + "新意见", encoding="utf8")
        with self.assertRaisesRegex(ManifestError, "盲审"):
            prep.require_semantic_approval("film", "video", "01", self.projects)
        with self.assertRaisesRegex(ManifestError, "本幕"):
            prep.require_semantic_approval("film", "video", "02", self.projects)

    def test_duplicate_request_and_failed_lint_publish_no_prompt_or_review(self):
        self.lock()
        queued = []
        def submit(*args):
            queued.append(args)
        with patch.object(prep.WORKERS, "submit", side_effect=submit):
            for _ in range(2):
                self.assertEqual("running", prep.request_prepare("film", "bases", projects_root=self.projects)["status"])
        self.assertEqual(1, len(queued))
        callback, *args = queued[0]
        with patch.object(prep, "_ask", return_value=BASE.replace("2K", "100K")) as ask:
            callback(*args)
        self.assertEqual(2, ask.call_count)
        self.assertTrue(all("你是独立只读质检" not in c.args[2] for c in ask.call_args_list))
        self.assertEqual("failed", prep.get_prepare("film", projects_root=self.projects)["status"])
        self.assertFalse((self.root / "00_base_assets.md").exists())
        self.assertFalse(load_manifest("film", self.projects)["units"])

    def test_legacy_draft_is_reviewed_only_and_stale_model_result_is_not_published(self):
        self.lock()
        path = self.root / "00_base_assets.md"
        path.write_text(BASE, encoding="utf8")
        with patch.object(prep, "_ask", return_value='{"ids":[],"verdict":"PASS"}'), self.assertRaisesRegex(ManifestError, "盲审"):
            prep._prepare(self.root, "bases", "01", "cli", "thread")
        self.assertEqual(BASE, path.read_text(encoding="utf8"))
        self.assertFalse(load_manifest("film", self.projects)["units"])
        def stale(*args):
            self.script.write_text("剧本有更新", encoding="utf8")
            return '{"ids":["ENT-M"],"verdict":"PASS"}'
        with patch.object(prep, "_ask", side_effect=stale), self.assertRaisesRegex(ManifestError, "变化"):
            prep._prepare(self.root, "bases", "01", "cli", "thread")
        self.assertEqual(1, len(self.prepare("bases", "不可覆盖")))
        self.approve("ENT-M")
        data = load_manifest("film", self.projects)
        self.assertEqual(1, len(self.prepare("bases", "不可覆盖定稿")))
        self.assertEqual(data["units"], load_manifest("film", self.projects)["units"])
        spec = prep._spec(data["units"]["ENT-M"])
        sync_units("film", [{**spec, "prompt": "新画面"}], projects_root=self.projects)
        with self.assertRaisesRegex(ManifestError, "盲审"):
            prep.require_semantic_approval("film", "bases", "ENT-M", self.projects)
