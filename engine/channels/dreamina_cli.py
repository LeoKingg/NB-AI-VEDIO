from __future__ import annotations

import shutil
import subprocess
from typing import Any

from .base import ArtifactRecord, ChannelAdapter


class DreaminaCLIChannel(ChannelAdapter):
    """Jimeng / Dreamina CLI channel adapter.

    Probes the active `jimeng-novel` CLI first (falling back to legacy `dreamina`),
    and enforces explicit credit estimation and creator approval before submission.
    It never reads or exports local credential files directly.
    """

    CLI_CANDIDATES = ("jimeng-novel", "dreamina")

    def probe_capabilities(self) -> dict[str, Any]:
        for name in self.CLI_CANDIDATES:
            executable = shutil.which(name)
            if not executable:
                continue
            result = subprocess.run([executable, "--help"], capture_output=True, text=True, timeout=10, check=False)
            output = (result.stdout or result.stderr or "")[:2000]
            return {
                "available": result.returncode == 0,
                "cli": name,
                "path": executable,
                "help": output,
            }
        return {"available": False, "cli": None, "reason": "neither jimeng-novel nor dreamina executable found on PATH"}

    def preflight(self, unit: dict[str, Any]) -> dict[str, Any]:
        cap = self.probe_capabilities()
        if not cap.get("available"):
            return {"ready": False, "reason": cap.get("reason", "CLI unavailable")}
        return {
            "ready": False,
            "cli": cap["cli"],
            "unit_id": unit.get("id"),
            "reason": "Run `jimeng-novel credit estimate` and get explicit creator confirmation before submission",
        }

    def submit(self, unit: dict[str, Any]) -> ArtifactRecord:
        raise RuntimeError("Direct auto-submit is gated behind explicit `jimeng-novel credit estimate` confirmation")

    def poll(self, record: ArtifactRecord) -> dict[str, Any]:
        raise RuntimeError("Use `jimeng-novel node result` for asynchronous task polling")

    def download(self, record: ArtifactRecord) -> bytes:
        raise RuntimeError("Use `jimeng-novel node result --out <dir>` for asset download")
