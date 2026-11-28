from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from engine import reference_analysis as analysis
from engine.manifest import ManifestError, delete_project, init_project, load_manifest


class ReferenceAnalysisTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        self.root = self.projects / "film"
        init_project("film", "港口来信", projects_root=self.projects)
        self.video = "reference/港口的船.mp4"
        (self.root / self.video).write_bytes(b"source")
        self.thread = str(uuid.uuid4())
        env = patch.dict(os.environ, {"CODEX_THREAD_ID": self.thread})
        env.start()
        self.addCleanup(env.stop)
        self.assertEqual(self.thread, analysis.bind_current_chat(self.projects))
        self.cli = Path("/trusted/codex")
        self.report = "# 港口\n远景中可见一艘船。"
        self.mock("_codex_cli", return_value=self.cli)
        self.read_model = self.mock("read_chat_model", return_value="chat-model")
        self.prepare = self.mock("prepare_analysis_material", side_effect=self.frames)
        self.analyze = self.mock("analyze_images", return_value=self.report)
        pool = ThreadPoolExecutor(max_workers=4)
        self.mock("WORKERS", new=pool)
        self.addCleanup(pool.shutdown, wait=True)

    def mock(self, name, **options):
        replacement = patch.object(analysis, name, **options)
        self.addCleanup(replacement.stop)
        return replacement.start()

    @staticmethod
    def frames(source, temp):
        sheet = temp / "samples.jpg"
        sheet.write_bytes(source.read_bytes())
        return [sheet], "样本 00:03.4"

    def request(self, file=None):
        return analysis.request_analysis("film", file or self.video, self.projects)

    def state(self, file=None):
        return analysis.get_analysis("film", file or self.video, self.projects)

    def wait(self, status, file=None):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            state = self.state(file)
            if state["status"] == status:
                return state
            time.sleep(0.02)
        self.fail(f"等待 {status} 超时，最后状态为 {state}")

    def test_click_uses_selected_model_and_film_then_publishes_and_cleans_up(self):
        manifest = (self.root / "manifest.json").read_bytes()
        (self.root / "reference" / "contact.jpg").write_bytes(b"another film")
        self.assertEqual("idle", self.state()["status"])
        self.assertEqual("queued", self.request()["status"])
        self.assertEqual(self.report, self.wait("done")["report"])
        self.assertEqual("done", self.request()["status"])
        self.read_model.assert_called_once_with(self.cli, self.thread)
        self.assertTrue((self.root / self.video).samefile(self.prepare.call_args.args[0]))
        cli, model, images, prompt, workdir = self.analyze.call_args.args
        self.assertEqual((self.cli, "chat-model"), (cli, model))
        self.assertEqual([workdir / "samples.jpg"], images)
        for fragment in ("00:03.4", "港口来信", "9:16", "不生成剧本、分镜或锁本"):
            self.assertIn(fragment, prompt)
        self.assertFalse(workdir.exists())
        self.assertEqual(manifest, (self.root / "manifest.json").read_bytes())
        with patch.object(analysis, "_codex_cli", return_value=None):
            self.assertEqual(self.report, self.state()["report"])

    def test_concurrent_clicks_only_call_the_model_once(self):
        release, entered = threading.Event(), threading.Event()

        def slow_review(*args):
            entered.set()
            self.assertTrue(release.wait(6))
            return self.report

        self.analyze.side_effect = slow_review
        with ThreadPoolExecutor(4) as clicks:
            try:
                results = list(clicks.map(lambda _: self.request(), range(4)))
                self.assertTrue(entered.wait(4))
                self.assertTrue(all(result["status"] in {"queued", "running"} for result in results))
                self.assertNotIn("report", self.state())
                self.assertEqual("running", self.state()["status"])
            finally:
                release.set()
        self.wait("done")
        self.analyze.assert_called_once()

    def test_unavailable_model_fails_without_fallback_and_retry_can_succeed(self):
        self.read_model.side_effect = ManifestError("无法确认所选模型。")
        self.request()
        self.assertEqual("无法确认所选模型。", self.wait("failed")["message"])
        self.analyze.assert_not_called()
        self.read_model.side_effect = None
        self.assertEqual("queued", self.request()["status"])
        self.wait("done")

    def seed_job(self, status, report=None):
        (self.root / analysis.JOBS).mkdir(exist_ok=True)
        created = load_manifest("film", self.projects)["project"]["created_at"]
        identity = analysis._source_identity(self.root, self.video, created)
        job = str(uuid.uuid4())
        with analysis._database(self.root) as db:
            db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?,?,?,?)",
                       (job, self.thread, self.video, identity, status, "历史任务", report, time.time()))
        return job

    def test_completed_reports_survive_upgrade_and_interrupted_jobs_can_retry(self):
        self.seed_job("done", "已保存原报告。")
        self.assertEqual("已保存原报告。", self.request()["report"])
        self.analyze.assert_not_called()
        for old_status in ("queued", "submitting", "running", "auto_running", "auto_queued"):
            with self.subTest(old_status=old_status):
                job = self.seed_job(old_status)
                if old_status == "auto_running":
                    locks = self.projects / analysis.WORKER_LOCKS
                    locks.mkdir(exist_ok=True)
                    (locks / f"{job}.lock").write_bytes(b"\x00")
                self.assertEqual("failed", self.state()["status"])
                self.assertEqual("queued", self.request()["status"])
                self.wait("done")
        self.assertEqual(5, self.analyze.call_count)

    def test_source_cannot_be_replaced_during_inference(self):
        def replace(*args):
            (self.root / self.video).write_bytes(b"replacement footage")
            return self.report

        self.analyze.side_effect = replace
        self.request()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with analysis._database(self.root, readonly=True) as db:
                stale = db.execute("SELECT status,report FROM jobs").fetchone()
            if stale["status"] == "failed":
                break
            time.sleep(0.02)
        self.assertEqual(("failed", None), tuple(stale))
        self.assertEqual("idle", self.state()["status"])
        self.analyze.side_effect = None
        self.request()
        self.wait("done")

    def test_another_server_owns_the_job_until_its_process_exits(self):
        job = self.seed_job("auto_running")
        locks = self.projects / analysis.WORKER_LOCKS
        locks.mkdir()
        script = (
            "import sys\n"
            "from pathlib import Path\n"
            "from engine.reference_analysis import _try_lock\n"
            "lock = _try_lock(Path(sys.argv[1]), create=True)\n"
            "print('held' if lock else 'busy', flush=True)\n"
            "sys.stdin.read(1)\n"
        )
        with subprocess.Popen([sys.executable, "-c", script, str(locks / f"{job}.lock")],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as server:
            try:
                self.assertEqual("held", server.stdout.readline().strip())
                self.assertEqual("running", self.request()["status"])
                self.read_model.assert_not_called()
            finally:
                server.kill()
        self.assertEqual("failed", self.state()["status"])
        self.assertEqual("queued", self.request()["status"])
        self.wait("done")

    def test_rebinding_during_analysis_does_not_publish_report_into_new_chat(self):
        new_thread = str(uuid.uuid4())

        def rebind(*args):
            with patch.dict(os.environ, {"CODEX_THREAD_ID": new_thread}):
                analysis.bind_current_chat(self.projects)
            return self.report

        self.analyze.side_effect = rebind
        self.request()
        analysis.WORKERS.shutdown(wait=True)
        self.assertEqual("idle", self.state()["status"])
        with analysis._database(self.root, readonly=True) as db:
            row = db.execute("SELECT thread,status,report FROM jobs").fetchone()
        self.assertEqual((self.thread, "failed", None), tuple(row))

    def test_removed_project_can_be_recreated_during_inference(self):
        def recreate(*args):
            delete_project("film", self.projects)
            init_project("film", "新的剧目", projects_root=self.projects)
            (self.root / self.video).write_bytes(b"other film")
            return "先前剧目的报告"

        self.analyze.side_effect = recreate
        self.request()
        analysis.WORKERS.shutdown(wait=True)
        self.assertEqual("新的剧目", load_manifest("film", self.projects)["project"]["title"])
        self.assertEqual("idle", self.state()["status"])
        self.assertFalse((self.root / analysis.JOBS).exists())

    def test_cross_project_limit_applies_even_with_more_execution_threads(self):
        files = []
        for index in range(3):
            slug = f"film-{index}"
            init_project(slug, slug, projects_root=self.projects)
            (self.projects / slug / self.video).write_bytes(b"film")
            files.append(slug)
        ready, release = threading.Event(), threading.Event()
        counter_lock = threading.Lock()
        active = peak = 0

        def slow(*args):
            nonlocal active, peak
            with counter_lock:
                active += 1
                peak = max(active, peak)
                if active == analysis.MAX_WORKERS:
                    ready.set()
            try:
                self.assertTrue(release.wait(6))
            finally:
                with counter_lock:
                    active -= 1
            return self.report

        self.analyze.side_effect = slow
        try:
            for slug in files:
                analysis.request_analysis(slug, self.video, self.projects)
            self.assertTrue(ready.wait(4))
            states = [analysis.get_analysis(slug, self.video, self.projects)["status"] for slug in files]
            self.assertCountEqual(["running", "running", "queued"], states)
        finally:
            release.set()
        analysis.WORKERS.shutdown(wait=True)
        self.assertEqual(analysis.MAX_WORKERS, peak)
        for slug in files:
            self.assertEqual("done", analysis.get_analysis(slug, self.video, self.projects)["status"])

    def test_validation_and_binding(self):
        for source in ("../demo.mp4", "reference/../manifest.json", "out/film.mp4", "reference/contact/a.mp4",
                       "reference/missing.mp4", None):
            with self.subTest(source=source), self.assertRaises(ManifestError):
                analysis.request_analysis("film", source, self.projects)
        (self.projects / analysis.BINDING).write_text("{}", encoding="utf-8")
        self.assertEqual("unavailable", self.request()["status"])
        self.read_model.assert_not_called()
        self.assertFalse((self.root / analysis.JOBS).exists())
