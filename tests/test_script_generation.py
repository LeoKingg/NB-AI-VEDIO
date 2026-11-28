import json
import os
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from engine import script_generation as script
from engine.manifest import ManifestError, init_project, load_manifest, lock_script


class ScriptGenerationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        init_project("movie", "吃鱼", platform="cinema-16x9", projects_root=self.projects)
        self.root = self.projects / "movie"
        self.file = self.root / "01_script_pack.md"
        self.original = self.file.read_text(encoding="utf-8")
        self.text = "# 吃鱼\n妈妈把手机摆在杯旁。\n全片固定风格句：自然肤色，暖白灯光。"
        self.thread = str(uuid.uuid4())
        env = patch.dict(os.environ, {"CODEX_THREAD_ID": self.thread})
        env.start()
        self.addCleanup(env.stop)
        for name, result in (("_codex_cli", Path("codex")), ("read_chat_model", "gpt-test"),
                             ("generate_text", self.text)):
            stub = patch.object(script, name, return_value=result)
            setattr(self, name, stub.start())
            self.addCleanup(stub.stop)

    def act(self, action="generate", **data):
        return script.script_generation_action({"project": "movie", "action": action, **data}, self.projects)

    def wait(self):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = script.get_script_generation("movie", self.projects)
            if job["status"] != "running":
                return job
            time.sleep(0.02)
        self.fail("剧本任务没有完成")

    def test_blank_script_uses_report_direction_revises_and_accepts(self):
        with patch.object(script, "get_analysis", return_value={"status": "done", "report": "生日桌和空碗"}) as ref:
            self.act(direction="全家福里总少寿星", reference="reference/生日.mp4")
        candidate = self.wait()
        self.assertEqual("ready", candidate["status"])
        ref.assert_called_once_with("movie", "reference/生日.mp4", self.projects)
        self.assertEqual("gpt-test", self.generate_text.call_args.args[1])
        material = json.loads(self.generate_text.call_args.args[2].split("\n", 1)[1])
        self.assertEqual("生日桌和空碗", material["已发布的对标拆解"])
        self.assertEqual("", material["待改的剧本"])
        self.assertEqual("全家福里总少寿星", material["创作者的要求"])
        self.assertEqual(self.original, self.file.read_text(encoding="utf-8"))
        updated = self.text.replace("杯旁", "饼干盒旁")
        self.generate_text.return_value = updated
        self.act(direction="换个支架", candidate_id=candidate["job_id"])
        revised = self.wait()
        material = json.loads(self.generate_text.call_args.args[2].split("\n", 1)[1])
        self.assertEqual(self.text, material["待改的剧本"])
        self.assertEqual(updated, revised["content"])
        self.assertEqual("accepted", self.act("accept", job_id=revised["job_id"])["status"])
        self.assertEqual("accepted", self.act("accept", job_id=revised["job_id"])["status"])
        self.assertEqual(updated, self.file.read_text(encoding="utf-8"))
        self.assertFalse(load_manifest("movie", self.projects)["project"]["script_locked"])
        self.assertEqual("自然肤色，暖白灯光。", lock_script("movie", self.projects)["project"]["fixed_style_sentence"])
        with self.assertRaisesRegex(ManifestError, "锁定"):
            self.act(direction="再改")

    def test_concurrent_click_reads_original_and_never_overwrites_external_edits(self):
        entered, release = threading.Event(), threading.Event()
        def waiting_model(*args):
            entered.set()
            self.assertTrue(release.wait(4))
            return self.text
        self.generate_text.side_effect = waiting_model
        self.file.write_text("第一版剧本。", encoding="utf-8")
        try:
            self.act(direction="改对白")
            self.assertTrue(entered.wait(3))
            self.assertEqual("running", self.act(direction="重复点击")["status"])
            self.file.write_text("导演正在另改这一版。", encoding="utf-8")
        finally:
            release.set()
        candidate = self.wait()
        self.generate_text.assert_called_once()
        self.assertTrue(candidate["outdated"])
        with self.assertRaisesRegex(ManifestError, "已被修改"):
            self.act("accept", job_id=candidate["job_id"])
        self.assertEqual("导演正在另改这一版。", self.file.read_text(encoding="utf-8"))

    def test_incomplete_result_reference_and_revision_failure(self):
        with patch.object(script, "get_analysis", return_value={"status": "idle"}):
            with self.assertRaisesRegex(ManifestError, "拆解"):
                self.act(direction="家庭", reference="reference/m.mp4")
        self.act(direction="两个人的晚饭")
        first = self.wait()
        self.generate_text.return_value = "只有标题"
        self.act(direction="改明快些", candidate_id=first["job_id"])
        second = self.wait()
        self.assertEqual(first["content"], second["content"])
        self.assertIn("上一版", second["message"])

    def test_interrupted_worker_is_retryable(self):
        script.atomic_write_json(self.root / script.STATE_FILE, {"job_id": "aborted", "status":"running"})
        self.assertEqual("failed", script.get_script_generation("movie", self.projects)["status"])
        self.act(direction="一个小故事")
        self.assertEqual("ready", self.wait()["status"])
