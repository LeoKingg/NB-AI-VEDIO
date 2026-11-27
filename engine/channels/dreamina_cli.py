from __future__ import annotations

import shutil
import subprocess
from typing import Any

from .base import ArtifactRecord, ChannelAdapter


class DreaminaCLIChannel(ChannelAdapter):
    """Milestone 2 contract skeleton. It never reads local login credentials."""

    def probe_capabilities(self) -> dict[str, Any]:
        executable = shutil.which("dreamina")
        if not executable:
            return {"available": False, "reason": "dreamina executable not found"}
        result = subprocess.run([executable, "-h"], capture_output=True, text=True, timeout=10, check=False)
        return {"available": result.returncode == 0, "help": result.stdout[:2000]}

    def preflight(self, unit: dict[str, Any]) -> dict[str, Any]:
        return {"ready": False, "reason": "M2 requires an explicit balance preview and creator confirmation"}

    def submit(self, unit: dict[str, Any]) -> ArtifactRecord:
        raise RuntimeError("Dreamina automatic submission is reserved for Milestone 2")

    def poll(self, record: ArtifactRecord) -> dict[str, Any]:
        raise RuntimeError("Dreamina polling is reserved for Milestone 2")

    def download(self, record: ArtifactRecord) -> bytes:
        raise RuntimeError("Dreamina download is reserved for Milestone 2")

