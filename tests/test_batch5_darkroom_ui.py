from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from engine.ingest import attach_markup_bytes, ingest_bytes
from engine.project_state import (
    init_project,
    load_manifest,
    save_manifest,
    save_video_qa,
    set_unit_qa_tags,
)
from engine.treatments import save_treatment_proposals
from engine.server import make_server

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0bIDATx\x9cc``\x00\x00"
    b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
)


class Batch5DarkroomUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.projects = Path(self.tmp.name) / "projects"
        self.projects.mkdir(parents=True, exist_ok=True)
        self.server = make_server(None, port=0, projects_root=self.projects)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _post_json(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.opener.open(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_batch5_http_endpoints_rematch_markup_batch_approvals_and_five_state_video(self):
        # G1-09: create project with explicit budget_track / genre_track / style_mode
        created = self._post_json(
            "/api/projects",
            {
                "title": "第五批暗房测试剧",
                "platform": "douyin-9x16",
                "budget_track": "free_preview",
                "genre_track": "serial_drama",
                "style_mode": "comic",
            },
        )
        slug = created["slug"]
        self.assertEqual(created["project"]["budget_track"], "free_preview")
        self.assertEqual(created["project"]["genre_track"], "serial_drama")

        # G2-01: treatment rematch round-2 loop
        save_treatment_proposals(
            slug,
            [
                {"id": "T1", "title": "冷峻悬疑", "feeling_summary": "低饱和冷光", "style_sentence": "35mm胶片质感"},
                {"id": "T2", "title": "暖调人间", "feeling_summary": "暖钨丝肤色", "style_sentence": "柔光实拍质感"},
            ],
            projects_root=self.projects,
        )
        rematch = self._post_json(
            "/api/treatments/rematch",
            {"project": slug, "mix_note": "保留 T1 构图，叠加 T2 暖肤色"},
        )
        self.assertEqual(rematch["status"], "rematch_requested")
        self.assertEqual(rematch["round"], 2)
        self.assertIn("T1", rematch["handoff_prompt"])

        # G4-06 & G4-S4: markup toggle/delete + green non-key batch approve
        mf = load_manifest(slug, projects_root=self.projects)
        mf["units"]["ACT01-S01-START"] = {"layer": "shot", "act": "01", "shot_id": "ACT01-S01", "shot_tier": "key", "prompt": "key shot", "status": "pending", "attempts": []}
        mf["units"]["ACT01-S02-START"] = {"layer": "shot", "act": "01", "shot_id": "ACT01-S02", "shot_tier": "standard", "prompt": "std shot", "status": "pending", "attempts": []}
        save_manifest(slug, mf, projects_root=self.projects)
        ingest_bytes(slug, "ACT01-S01-START", PNG_1X1, "s01.png", projects_root=self.projects)
        ingest_bytes(slug, "ACT01-S02-START", PNG_1X1, "s02.png", projects_root=self.projects)
        set_unit_qa_tags(slug, "ACT01-S01-START", "v1", ["构图稳"], verdict="pass", projects_root=self.projects)
        set_unit_qa_tags(slug, "ACT01-S02-START", "v1", ["绿灯"], verdict="pass", projects_root=self.projects)

        mk_rel = attach_markup_bytes(slug, "ACT01-S01-START", PNG_1X1, "m1.png", projects_root=self.projects)
        toggled = self._post_json(
            "/api/unit-markup",
            {"project": slug, "unit_id": "ACT01-S01-START", "file": mk_rel, "action": "toggle"},
        )
        self.assertIn(mk_rel, toggled["disabled_aux_inputs"])
        deleted = self._post_json(
            "/api/unit-markup",
            {"project": slug, "unit_id": "ACT01-S01-START", "file": mk_rel, "action": "delete"},
        )
        self.assertNotIn(mk_rel, deleted["aux_inputs"])

        batch_shots = self._post_json("/api/review/batch-approve", {"project": slug, "act": "01"})
        self.assertEqual(batch_shots["approved_ids"], ["ACT01-S02-START"])
        self.assertEqual(batch_shots["skipped_key_ids"], ["ACT01-S01-START"])

        # G6-05 & G6-07: five-state video review + silent green-QA video batch approve
        out_e01 = self.projects / slug / "out" / "E01"
        out_e01.mkdir(parents=True, exist_ok=True)
        (out_e01 / "S01.mp4").write_bytes(b"fake-mp4-1")
        (out_e01 / "S02.mp4").write_bytes(b"fake-mp4-2")
        save_video_qa(slug, "E01/S01", {"status": "PASS"}, projects_root=self.projects)
        save_video_qa(slug, "E01/S02", {"status": "PASS"}, projects_root=self.projects)

        # Five-state statuses accepted with trim_start/trim_end
        r_trim = self._post_json(
            "/api/video-review",
            {"project": slug, "clip_id": "E01/S01", "status": "revise", "note": "裁掉前0.5s", "trim_start": 0.5, "trim_end": 4.2},
        )
        self.assertEqual(r_trim["review"]["trim_start"], 0.5)
        self.assertEqual(r_trim["review"]["trim_end"], 4.2)
        for st in ("audio_only", "fallback_still"):
            r_st = self._post_json(
                "/api/video-review",
                {"project": slug, "clip_id": "E01/S01", "status": st, "note": f"test {st}"},
            )
            self.assertEqual(r_st["review"]["status"], st)

        batch_vids = self._post_json("/api/video-review/batch-approve", {"project": slug, "act": "01"})
        self.assertIn("E01/S02", batch_vids["approved_ids"])

    def test_batch5_static_ui_contracts_present(self):
        html = Path("engine/web/index.html").read_text(encoding="utf-8")
        self.assertIn("npBudgetTrack", html)
        self.assertIn("scriptModeTabs", html)
        self.assertIn("gflow-nano-banana", html)
        self.assertIn("assemblyResultDialog", html)

        bp = Path("engine/web/js/views/blueprint.js").read_text(encoding="utf-8")
        self.assertNotIn("wsSwapTheme", bp)
        self.assertIn("wsAdaptRedirectBox", bp)

        assets = Path("engine/web/js/views/assets.js").read_text(encoding="utf-8")
        self.assertIn("treatment-thumbs", assets)
        self.assertIn("requestTreatmentRematch", assets)

        director = Path("engine/web/js/views/director.js").read_text(encoding="utf-8")
        self.assertIn("quad-qa-tags", director)
        self.assertIn("batchApproveGreenShots", director)
        self.assertIn("toggleUnitMarkup", director)
        self.assertIn("二八重点镜", director)

        videos = Path("engine/web/js/views/videos.js").read_text(encoding="utf-8")
        self.assertIn("videoActSelect", videos)
        self.assertIn("vtrim-start", videos)
        self.assertIn("audio_only", videos)
        self.assertIn("fallback_still", videos)
        self.assertIn("batchApproveGreenVideos", videos)
        self.assertIn("assemblyResultDialog", videos)

        actions = Path("engine/web/js/actions.js").read_text(encoding="utf-8")
        self.assertIn("preservedNote", actions)


if __name__ == "__main__":
    unittest.main()
