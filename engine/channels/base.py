from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class ArtifactRecord:
    unit_id: str
    channel: str
    model: str
    submit_id: str | None = None
    file: str | None = None


class ChannelAdapter(ABC):
    @abstractmethod
    def probe_capabilities(self) -> dict[str, Any]: ...

    @abstractmethod
    def preflight(self, unit: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def submit(self, unit: dict[str, Any]) -> ArtifactRecord: ...

    @abstractmethod
    def poll(self, record: ArtifactRecord) -> dict[str, Any]: ...

    @abstractmethod
    def download(self, record: ArtifactRecord) -> bytes: ...

