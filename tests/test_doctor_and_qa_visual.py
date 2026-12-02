from __future__ import annotations

import io
import json
import os
import py_compile
import struct
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import studio
from engine.doctor import run_doctor
from engine.manifest import ManifestError, init_project, load_manifest, sync_units, lock_script, update_project_config
from engine.qa_visual import build_qa_sheet, read_image_dims


REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_png(path: Path, width: int, height: int, rgb: tuple[int, int, int] = (40, 120, 200)) -> Path:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    path.write_bytes(png)
    return path


def _make_minimal_jpeg(path: Path, width: int, height: int) -> Path:
    # Minimal SOI + SOF0 marker + EOI sufficient for header dimension readers.
    sof0_payload = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
    sof0 = b"\xff\xc0" + struct.pack(">H", len(sof0_payload) + 2) + sof0_payload
    path.write_bytes(b"\xff\xd8" + sof0 + b"\xff\xd9")
    return path


class DoctorAndQaVisualTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.projects = Path(self.temp.name) / "projects"

    def tearDown(self):
        self.temp.cleanup()

    def test_update_project_config_and_cli_set_project(self):
        slug = "proj_cfg"
        init_project(slug, "配置测试", platform="cinema-16x9", image_model="seedream-5.5", projects_root=self.projects)
        updated = update_project_config(
            slug,
            image_model="nano-banana-2.1",
            video_model="seedance-2.5",
            platform="douyin-9x16",
            projects_root=self.projects,
        )
        self.assertEqual("nano-banana-2.1", updated["project"]["default_image_model"])
        self.assertEqual("seedance-2.5", updated["project"]["default_video_model"])
        self.assertEqual("douyin-9x16", updated["project"]["platform"])

        with self.assertRaises(ManifestError):
            update_project_config(slug, projects_root=self.projects)
        with self.assertRaises(ManifestError):
            update_project_config(slug, image_model="seedance-2.5", projects_root=self.projects)
        with self.assertRaises(ManifestError):
            update_project_config(slug, video_model="nonexistent-video", projects_root=self.projects)

        with mock.patch("engine.manifest.PROJECTS_ROOT", self.projects), redirect_stdout(io.StringIO()):
            rc = studio.main(["set-project", slug, "--image-model", "chatgpt-image"])
        self.assertEqual(0, rc)
        self.assertEqual("chatgpt-image", load_manifest(slug, self.projects)["project"]["default_image_model"])

    def test_run_doctor_detects_ssot_drift_and_clean_state(self):
        slug = "doc_check"
        init_project(slug, "体检测试", platform="cinema-16x9", image_model="seedream-5.5", projects_root=self.projects)
        proj = self.projects / slug
        (proj / "01_script_pack.md").write_text("# 剧本\n- **全片固定风格句**：写实风格。\n\n正文\n", encoding="utf-8")
        lock_script(slug, self.projects)
        sync_units(
            slug,
            [{"id": "ENT-ROOM", "layer": "entity", "entity_group": "spaces", "entity_id": "SPC-1", "act": "00", "model": "nano-banana-2.1", "prompt": "中文室内空景底图。"}],
            projects_root=self.projects,
        )
        (proj / "00_style_matrix.md").write_text("> 锁本基线：主力生图 `seedream-5.5`\n", encoding="utf-8")
        (proj / "00_geometry_fact_card.md").write_text("# 事实卡\n- **墙体与折角拓扑**：L型\n", encoding="utf-8")

        fake_cli_map = {
            "gflow": None,
            "dreamina-canvas": None,
            "jimeng-novel": None,
            "uv": None,
            "git": None,
            "gh": None,
        }
        with mock.patch("engine.doctor.find_external_cli", side_effect=lambda name: fake_cli_map.get(name)), \
             mock.patch("engine.doctor.jimeng_connection", return_value={"status": "missing"}):
            rep_bad = run_doctor(slug, projects_root=self.projects, probe_network=False)

        self.assertEqual("WARN", rep_bad["status"])
        self.assertTrue(rep_bad["project"]["model_drift"])
        self.assertFalse(rep_bad["project"]["style_matrix_drift"])
        self.assertFalse(rep_bad["project"]["geometry_fact_card"]["has_corner_landmarks"])
        self.assertFalse(rep_bad["project"]["geometry_fact_card"]["has_dynamic_time_anchors"])

        # Fix project config, style matrix, and 3-section geometry card -> drifts clear!
        update_project_config(slug, image_model="nano-banana-2.1", projects_root=self.projects)
        (proj / "00_style_matrix.md").write_text("> 锁本基线：主力生图 `nano-banana-2.1`\n", encoding="utf-8")
        (proj / "00_geometry_fact_card.md").write_text(
            "# 事实卡\n- **静态建筑拓扑**：L型\n- **四角边缘防缩放地标**：矮凳\n- **动态时间锚点**：挂钟与日历\n",
            encoding="utf-8",
        )
        with mock.patch("engine.doctor.find_external_cli", side_effect=lambda name: fake_cli_map.get(name)), \
             mock.patch("engine.doctor.jimeng_connection", return_value={"status": "missing"}):
            rep_ok = run_doctor(slug, projects_root=self.projects, probe_network=False)

        self.assertFalse(rep_ok["project"]["model_drift"])
        self.assertFalse(rep_ok["project"]["style_matrix_drift"])
        self.assertTrue(rep_ok["project"]["geometry_fact_card"]["has_static_topology"])
        self.assertTrue(rep_ok["project"]["geometry_fact_card"]["has_corner_landmarks"])
        self.assertTrue(rep_ok["project"]["geometry_fact_card"]["has_dynamic_time_anchors"])

    def test_read_image_dims_and_qa_sheet(self):
        tmp = Path(self.temp.name)
        png_path = _make_png(tmp / "sample.png", 320, 180, (20, 90, 180))
        jpg_path = _make_minimal_jpeg(tmp / "sample.jpg", 640, 360)
        self.assertEqual((320, 180), read_image_dims(png_path))
        self.assertEqual((640, 360), read_image_dims(jpg_path))
        self.assertIsNone(read_image_dims(tmp / "does_not_exist.png"))

        with self.assertRaises(ValueError):
            build_qa_sheet([], tmp / "empty.jpg")
        with self.assertRaises(FileNotFoundError):
            build_qa_sheet([{"path": str(tmp / "missing.png")}], tmp / "miss.jpg")

        if os.name == "nt":
            base_png = _make_png(tmp / "base.png", 160, 90, (30, 30, 30))
            shot_png = _make_png(tmp / "shot.png", 160, 90, (200, 80, 60))
            out_jpg = tmp / "qa_out.jpg"
            with redirect_stdout(io.StringIO()):
                rc = studio.main(
                    [
                        "qa-sheet",
                        "--out",
                        str(out_jpg),
                        "--images",
                        str(shot_png),
                        "--labels",
                        "S01",
                        "--base",
                        str(base_png),
                        "--tile-w",
                        "320",
                        "--tile-h",
                        "180",
                        "--title",
                        "Smoke QA",
                        "--json",
                    ]
                )
            self.assertEqual(0, rc)
            self.assertTrue(out_jpg.is_file())
            dims = read_image_dims(out_jpg)
            self.assertIsNotNone(dims)
            self.assertEqual(16 + 2 * (320 + 16), dims[0])
            self.assertGreater(dims[1], 180)

    def test_jianying_draft_template_compiles(self):
        tpl = REPO_ROOT / "skills/cli-runners/references/build_jianying_draft_template.py"
        self.assertTrue(tpl.is_file())
        py_compile.compile(str(tpl), doraise=True)


if __name__ == "__main__":
    unittest.main()
