import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from engine import production_generation as generation
from engine.ingest import ingest_bytes
from engine.manifest import (ManifestError, init_project, load_manifest, lock_script, save_manifest,
                             set_review, set_video_review, sync_units)


class TestGeneration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name).resolve()
        self.root = self.projects / "movie"
        init_project("movie", "生日", projects_root=self.projects)
        (self.root / "01_script_pack.md").write_text("# 生日\n一家人合影。", encoding="utf-8")
        lock_script("movie", self.projects)
        config = self.root / ".jimeng"
        config.mkdir()
        (config / "config.json").write_text('{"projectId":"42","space":{"team_id":"0"}}', encoding="utf-8")
        self.unit = {"id": "ENT-MOM", "layer": "entity", "entity_group": "actors", "entity_id": "ACT-MOM",
                     "act": "00", "title": "妈妈", "model": "seedream-5.5", "aspect_ratio": "3:4",
                     "resolution": "2K", "prompt": "中性灰底的人物定妆照，短发女人穿着棉衬衣。", "refs": []}
        sync_units("movie", [self.unit], projects_root=self.projects)
        self.args = ("movie", "image", "ENT-MOM")
        self.price = 6
        self.launched = []
        self.poll_state = "succeeded"
        self.lose_ack = False
        self.changed = False
        self.output = b"image-generation-1"
        self.kind = "image"
        self.commands = []
        cli = patch.object(generation, "call_jimeng", side_effect=self.remote)
        cli.start()
        self.addCleanup(cli.stop)
        self.blind = patch("engine.production_prepare.require_semantic_approval")
        self.blind.start()
        self.addCleanup(self.blind.stop)

    def remote(self, directory, binding, cmd):
        self.assertEqual(directory, self.root)
        self.assertEqual(binding["project"], "42")
        self.commands.append(cmd)
        action = " ".join(cmd[:2])
        if action == "node create":
            return {"nodeId": "100"}
        if action == "node get":
            return {"nodeId": "100", "config": {"title": "changed" if self.changed else "original"},
                    "state": {"status": "idle"}}
        if action == "credit estimate":
            return {"items": [{"nodeId": "100", "priceStatus": "available", "estimatedCredits": self.price}],
                    "total": self.price, "balance": 50}
        if action == "node run":
            self.launched.append(cmd)
            if self.lose_ack:
                raise ManifestError("超时")
            return {"key": "a", "status": "submitted", "runId": "123"}
        if action == "node result":
            folder = Path(cmd[cmd.index("--out") + 1])
            file = folder / ("frame.png" if self.kind == "image" else "segment.mp4")
            file.write_bytes(self.output)
            return {"items": [{"status": self.poll_state, "runId": "123", "localPath": str(file),
                               "credits": {"deducted": 6}}]}
        self.fail(f"Unexpected command {cmd[:2]}")

    def quote(self):
        return generation.quote_generation(*self.args, projects_root=self.projects)

    def confirm(self, ticket):
        return generation.confirm_generation(*self.args, ticket, self.projects)

    def poll(self):
        return generation.poll_generation(*self.args, projects_root=self.projects)

    def test_root_asset_quote_once_then_publish_and_recover_on_reload(self):
        quote = self.quote()
        self.assertEqual((quote["status"], quote["credits"], quote["balance"]), ("quoted", 6, 50))
        self.assertEqual(self.launched, [])
        with ThreadPoolExecutor(2) as clients:
            results = list(clients.map(self.confirm, [quote["quote_id"]] * 2))
        self.assertTrue(all(i["status"] in ("submitting", "running") for i in results))
        self.assertEqual(1, len(self.launched))
        self.assertEqual("running", self.quote()["status"])
        report = self.poll()
        self.assertEqual(report["status"], "done")
        self.assertEqual(6, report["deducted"])
        self.assertEqual((self.root / report["file"]).read_bytes(), self.output)
        unit = load_manifest("movie", self.projects)["units"]["ENT-MOM"]
        self.assertEqual("pending", unit["review_status"])
        self.assertEqual("jimeng-novel", unit["versions"][0]["channel"])
        self.assertEqual(report, generation.generation_status(*self.args, projects_root=self.projects))
        self.assertEqual(report, self.confirm(quote["quote_id"]))
        self.assertEqual(report, self.poll())
        self.assertEqual(1, len(self.launched))

    def test_quotes_expire_on_price_or_material_or_cloud_config_changes(self):
        quote = self.quote()
        self.price += 1
        with self.assertRaisesRegex(ManifestError, "实时报价"):
            self.confirm(quote["quote_id"])
        self.price -= 1
        self.changed = True
        with self.assertRaisesRegex(ManifestError, "设置已修改"):
            self.confirm(quote["quote_id"])
        self.changed = False
        self.unit["prompt"] += " 衣袖挽起。"
        sync_units("movie", [self.unit], projects_root=self.projects)
        with self.assertRaisesRegex(ManifestError, "制作内容"):
            self.confirm(quote["quote_id"])
        self.assertFalse(self.launched)

    def test_duplicate_quotes_share_a_node_and_price_change_issues_new_ticket(self):
        with ThreadPoolExecutor(2) as clients:
            first, second = list(clients.map(lambda _: self.quote(), range(2)))
        self.assertEqual(first, second)
        self.assertEqual(1, sum(c[:2] == ["node", "create"] for c in self.commands))
        self.price = 9
        latest = self.quote()
        self.assertNotEqual(first["quote_id"], latest["quote_id"])
        self.assertEqual(9, latest["credits"])
        with self.assertRaisesRegex(ManifestError, "报价已失效"):
            self.confirm(first["quote_id"])
        self.assertFalse(self.launched)

    def test_lost_ack_never_resubmits_and_pending_task_cannot_be_requoted(self):
        ticket = self.quote()["quote_id"]
        self.lose_ack = True
        self.assertEqual("uncertain", self.confirm(ticket)["status"])
        self.poll_state = "idle"
        self.assertEqual("uncertain", self.poll()["status"])
        self.assertEqual(ticket, self.quote()["quote_id"])
        self.assertEqual("uncertain", self.confirm(ticket)["status"])
        self.poll_state = "succeeded"
        self.assertEqual("done", self.poll()["status"])
        self.assertEqual(1, len(self.launched))

    def test_unknown_price_and_lock_or_blind_review_cannot_be_bypassed(self):
        self.blind.stop()
        with self.assertRaisesRegex(ManifestError, "盲审"):
            self.quote()
        self.assertEqual([], self.commands)
        self.blind.start()
        self.price = None
        with self.assertRaisesRegex(ManifestError, "价格和余额"):
            self.quote()
        data = load_manifest("movie", self.projects)
        data["project"]["script_locked"] = False
        save_manifest("movie", data, self.projects)
        with self.assertRaisesRegex(ManifestError, "锁本"):
            self.quote()
        self.assertFalse(self.launched)

    def test_video_preflight_uses_actual_approved_frame_and_stores_retake(self):
        model = "seedream-5.5"
        sync_units("movie", [{"id": "HERO-LOOKDEV", "layer": "hero", "model": model, "prompt": "主视觉"},
                             {"id": "ACT01-S01-START", "layer": "shot", "act": "01", "model": model,
                              "shot_id": "ACT01-S01", "keyframe_slot": "start", "prompt": "起始场景"}],
                   projects_root=self.projects)
        for uid in ("HERO-LOOKDEV", "ACT01-S01-START"):
            ingest_bytes("movie", uid, b"frame", "key.png", projects_root=self.projects)
            set_review("movie", uid, "approved", version="v1", projects_root=self.projects)
        data = load_manifest("movie", self.projects)
        for uid in ("HERO-LOOKDEV", "ACT01-S01-START"):
            data["units"][uid]["lint_status"] = "PASS"
        data["project"]["fixed_style_sentence"] = "自然真实光影与生活肌理。"
        save_manifest("movie", data, self.projects)
        script = (self.root / "shots" / "E01.md")
        script.write_text("""# 第一幕 Seedance 2.5
| 段 | 时长 | 功能 | 主运镜 | 出场人物 | 场景 | 台词 |
|---|---|---|---|---|---|---|
| S01 | 4s | 留白 | 固定 | 无人 | 空巷 | 无 |
<!-- 生成参考
S01: first-frame=unit:ACT01-S01-START
-->
## S01
基础视觉风格：自然真实光影与生活肌理。
画面具体需要展示的内容：
本片段场景设定在：冷雨空巷。生成一个由以下 1 个分镜组成的视频。
分镜1：4秒：50mm 平视中近景，固定机位，镜头位置和方向不变。细雨落在门槛，水洼泛起涟漪。画面中无人出场，全程静默无任何台词。
声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。
""", encoding="utf-8")
        self.args = ("movie", "video", "E01/S01")
        self.kind = "video"
        self.output = b"new-clip"
        dest = self.root / "out/E01/S01.mp4"
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(b"old-clip")
        set_video_review("movie", "E01/S01", "approved", projects_root=self.projects)
        q = self.quote()
        creation = self.commands[0]
        self.assertIn("resolution=720p", creation)
        self.assertIn("duration=4", creation)
        self.assertIn("--first-frame", creation)
        self.assertTrue(creation[creation.index("--first-frame") + 1].endswith("_v1.png"))
        self.confirm(q["quote_id"])
        result = self.poll()
        self.assertEqual("out/E01/S01.mp4", result["file"])
        self.assertEqual(self.output, dest.read_bytes())
        old, = (dest.parent / "old").glob("*.mp4")
        self.assertEqual(b"old-clip", old.read_bytes())
        reviews = load_manifest("movie", self.projects)["video_reviews"]
        self.assertEqual("pending", reviews["E01/S01"]["status"])
