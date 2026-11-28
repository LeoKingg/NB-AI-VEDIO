import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import production_review as qa
from engine.ingest import ingest_bytes
from engine.manifest import ManifestError, init_project, load_manifest, lock_script, set_review, sync_units
from tests.test_production_prepare import BASE, HERO
from engine.parser import parse_document_text


class ArtifactReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.projects = Path(tmp.name).resolve()
        self.root = self.projects / "film"
        init_project("film", "测试片", projects_root=self.projects)
        (self.root / "01_script_pack.md").write_text("一扇木门关上。", encoding="utf8")
        lock_script("film", self.projects)
        units, arcs, entities = parse_document_text(BASE + HERO)
        sync_units("film", units, arcs, self.projects, entities)
        for uid in ("ENT-M", "HERO-LOOKDEV"):
            ingest_bytes("film", uid, uid.encode(), "still.png", projects_root=self.projects)
        set_review("film", "ENT-M", "approved", "v1", projects_root=self.projects)
        # Use the same lint path as the preparing UI.
        from engine import production_prepare as prep
        with patch.object(prep.codex_analysis, "read_chat_model", return_value="bound"), patch.object(
                prep, "_bound_thread", return_value="thread"), patch.object(
                prep, "_ask", return_value='{"verdict":"PASS","ids":["ENT-M"]}'):
            prep._prepare(self.root, "bases", "01", "cli", "thread")
        for name, value in (("_bound_thread", "thread"), ("_codex_cli", "cli"), ("read_chat_model", "selected")):
            mocked = patch.object(qa, name, return_value=value)
            mocked.start()
            self.addCleanup(mocked.stop)

    def run_job(self, kind, target, answer, **kwargs):
        queued = []
        with patch.object(qa.WORKERS, "submit", side_effect=lambda *args: queued.append(args)):
            for _ in range(2):
                start = qa.review_artifact("film", kind, target, self.projects, **kwargs)
                self.assertEqual("running", start["status"])
        self.assertEqual(1, len(queued))
        callback, *args = queued[0]
        with patch.object(qa, "analyze_images", side_effect=answer):
            callback(*args)
        return qa.get_artifact_review("film", kind, target, self.projects, **kwargs)

    def test_five_geometry_checks_on_selected_version_and_approved_reference(self):
        def inspect(cli, model, images, prompt, workdir):
            self.assertEqual(("cli", "selected"), (cli, model))
            self.assertEqual(["HERO-LOOKDEV_v1.png", "ENT-M_v1.png"], [p.name for p in images])
            return json.dumps({"checks": {name: "画面与参考相符" for name in qa.IMAGE_CHECKS}, "verdict": "PASS"})
        result = self.run_job("image", "HERO-LOOKDEV", inspect, version="v1")
        self.assertEqual("PASS", result["verdict"])
        self.assertEqual("pending", load_manifest("film", self.projects)["units"]["HERO-LOOKDEV"]["review_status"])
        ingest_bytes("film", "HERO-LOOKDEV", b"second", "updated.png", projects_root=self.projects)
        self.assertEqual("idle", qa.get_artifact_review("film", "image", "HERO-LOOKDEV", self.projects)["status"])
        self.assertEqual("done", qa.get_artifact_review("film", "image", "HERO-LOOKDEV", self.projects, version="v1")["status"])
        (self.root / "assets/generated/ENT-M_v1.png").write_bytes(b"modified")
        self.assertEqual("idle", qa.get_artifact_review("film", "image", "HERO-LOOKDEV", self.projects, version="v1")["status"])
        invalid = self.run_job("image", "HERO-LOOKDEV", lambda *args: '{"verdict":"PASS","checks":{}}')
        self.assertEqual(("failed", ""), (invalid["status"], invalid["verdict"]))

    def test_video_samples_gate_only_visuals_and_preserve_failed_verdict(self):
        out = self.root / "out/E01"
        out.mkdir()
        (out / "S01.mp4").write_bytes(b"test clip bytes")
        def sample(clip, workdir):
            self.assertEqual(out / "S01.mp4", clip)
            sheet = workdir / "real-sample.jpg"
            sheet.write_bytes(b"actual sampled frames")
            return [sheet], "0 秒与 2 秒"
        def inspect(cli, model, images, prompt, workdir):
            self.assertEqual(b"actual sampled frames", images[0].read_bytes())
            self.assertIn("亲耳听审", prompt)
            return json.dumps({"checks": dict.fromkeys(qa.VIDEO_CHECKS, "2 秒：门框变形"), "verdict": "FAIL"})
        with patch.object(qa, "prepare_analysis_material", side_effect=sample):
            result = self.run_job("video", "E01/S01", inspect)
        self.assertEqual(("done", "FAIL"), (result["status"], result["verdict"]))
        self.assertFalse(load_manifest("film", self.projects)["video_reviews"])
        (out / "S01.mp4").write_bytes(b"updated video")
        self.assertEqual("idle", qa.get_artifact_review("film", "video", "E01/S01", self.projects)["status"])
        with self.assertRaises(ManifestError):
            qa.review_artifact("film", "video", "../S01", self.projects)
