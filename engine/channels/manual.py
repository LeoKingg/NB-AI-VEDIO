from __future__ import annotations

from typing import Any

from .base import ArtifactRecord, ChannelAdapter


class ManualChannel(ChannelAdapter):
    def probe_capabilities(self) -> dict[str, Any]:
        return {"available": True, "submission": "copy-prompt", "ingest": "binary-upload"}

    def preflight(self, unit: dict[str, Any]) -> dict[str, Any]:
        return {"ready": bool(unit.get("prompt")), "unit_id": unit.get("id")}

    def submit(self, unit: dict[str, Any]) -> ArtifactRecord:
        return ArtifactRecord(str(unit["id"]), "manual", str(unit.get("model", "")))

    def poll(self, record: ArtifactRecord) -> dict[str, Any]:
        return {"status": "awaiting-manual-upload", "unit_id": record.unit_id}

    def download(self, record: ArtifactRecord) -> bytes:
        raise RuntimeError("Manual channel artifacts are uploaded by the creator")

