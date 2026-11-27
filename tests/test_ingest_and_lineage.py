from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from engine.ingest import attach_markup, ingest_bytes, scan_inbox
from engine.manifest import ManifestError, init_project, load_manifest, lock_script, set_review, sync_units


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
        markup = Path(self.temp.name) / "mark.png"
        markup.write_bytes(b"mark")
        relative = attach_markup("demo", "U1", markup, self.projects)
        second = ingest_bytes("demo", "U1", b"png-two", "two.png", markup_file=relative, projects_root=self.projects)
        self.assertEqual("v1", first["record"]["version"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual("v1", second["record"]["parent_version"])
        self.assertEqual(relative, second["record"]["markup_file"])
        self.assertIn(relative, load_manifest("demo", self.projects)["units"]["U1"]["aux_inputs"])
        with self.assertRaises(ManifestError):
            ingest_bytes("demo", "U1", b"png-three", "three.png", markup_file="../escape.png", projects_root=self.projects)
        data = set_review("demo", "U1", "fallback", note="构图复杂切桥接", fallback_route="bridge-to-seedream", projects_root=self.projects)
        self.assertEqual("bridge-to-seedream", data["units"]["U1"]["fallback_route"])
        self.assertEqual("构图复杂切桥接", data["units"]["U1"]["review_note"])
        data = set_review("demo", "U1", "approved", version="v2", projects_root=self.projects)
        self.assertEqual("v2", data["units"]["U1"]["approved_version"])

    def test_inbox_scanning_and_prefix_boundary(self):
        inbox = self.projects / "demo" / "inbox"
        (inbox / "U1-first.png").write_bytes(b"a")
        (inbox / "U10-other.png").write_bytes(b"b")
        sub = inbox / "U1"
        sub.mkdir()
        (sub / "中文下载图.png").write_bytes(b"c")
        results = scan_inbox("demo", self.projects)
        by_name = {Path(item["file"]).name: item for item in results}
        self.assertEqual(
            {"v1", "v2"},
            {by_name["U1-first.png"]["record"]["version"], by_name["中文下载图.png"]["record"]["version"]},
        )
        self.assertIn("error", by_name["U10-other.png"])


if __name__ == "__main__":
    unittest.main()
