from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.channels import dreamina_cli as jimeng


class JimengStatusTests(unittest.TestCase):
    def test_connection_exposes_only_version_and_login_state(self):
        def completed(data):
            return subprocess.CompletedProcess([], 0, json.dumps(data), "")

        version = completed({"data": {"version": "1.0.12", "commit": "private"}, "status": "success"})
        for status in ("logged_in", "not_logged_in", "error"):
            with self.subTest(status=status), patch.object(jimeng, "_find_cli", return_value=Path("/tools/cli")), \
                 patch.object(jimeng.subprocess, "run", side_effect=[version, completed({
                     "status": status, "error": {"hint": "private"}, "challenge": "private",
                 })]) as call:
                expected = status if status != "error" else "unknown"
                self.assertEqual({"status": expected, "version": "1.0.12"}, jimeng.jimeng_connection())
                self.assertEqual(["version", "status"], [c.args[0][1] for c in call.call_args_list])
        with patch.object(jimeng, "_find_cli", return_value=None):
            self.assertEqual({"status": "missing"}, jimeng.jimeng_connection())

    def test_cli_search_skips_repository_and_relative_dirs(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            executable = directory / ("jimeng-novel.exe" if os.name == "nt" else "jimeng-novel")
            executable.write_bytes(b"")
            executable.chmod(0o755)
            repo = Path(jimeng.__file__).resolve().parents[2]
            with patch.object(jimeng, "_cli_directories", return_value=[".", str(repo), str(directory)]):
                self.assertEqual(executable.resolve(), jimeng._find_cli("jimeng-novel"))
                self.assertIsNone(jimeng._find_cli("studio.py"))
