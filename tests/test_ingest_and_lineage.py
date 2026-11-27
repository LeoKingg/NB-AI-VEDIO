from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from engine.ingest import attach_markup, ingest_bytes, scan_inbox
from engine.manifest import init_project, load_manifest, lock_script, set_review, sync_units


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"
        init_project("demo", "Demo", projects_root=self.projects)
        (self.projects / "demo" / "01_script_pack.md").write_text("# Demo\nScene\n", encoding="utf-8")
        lock_script("demo", self.projects)
        sync_units("demo", [{"id": "U1", "layer": "shot", "kind": "image", "model": "seedream-5.5", "prompt": "镜头"}], projects_root=self.projects)

    def tearDown(self):
        self.temp.cleanup()

    def test_versions_duplicates_lineage_markup_and_review(self):
        first = ingest_bytes("demo", "U1", b"png-one", "one.png", projects_root=self.projects)
        duplicate = ingest_bytes("demo", "U1", b"png-one", "same.png", projects_root=self.projects)
        second = ingest_bytes("demo", "U1", b"png-two", "two.png", projects_root=self.projects)
        self.assertEqual("v1", first["record"]["version"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual("v1", second["record"]["parent_version"])
        markup = Path(self.temp.name) / "mark.png"; markup.write_bytes(b"mark")
        relative = attach_markup("demo", "U1", markup, self.projects)
        self.assertIn(relative, load_manifest("demo", self.projects)["units"]["U1"]["aux_inputs"])
        data = set_review("demo", "U1", "fallback", fallback_route="bridge-to-seedream", projects_root=self.projects)
        self.assertEqual("bridge-to-seedream", data["units"]["U1"]["fallback_route"])
        data = set_review("demo", "U1", "approved", version="v2", projects_root=self.projects)
        self.assertEqual("v2", data["units"]["U1"]["approved_version"])

    def test_inbox_scanning(self):
        inbox = self.projects / "demo" / "inbox"; (inbox / "U1-first.png").write_bytes(b"a")
        results = scan_inbox("demo", self.projects)
        self.assertEqual("v1", results[0]["record"]["version"])


if __name__ == "__main__":
    unittest.main()

