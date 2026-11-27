from __future__ import annotations

import re
from pathlib import Path
from typing import Any


START_RE = re.compile(r"<!--\s*PROMPT_START:\s*([A-Za-z0-9_.-]+)\s*-->")
END_RE = re.compile(r"<!--\s*PROMPT_END\s*-->")
ARC_START_RE = re.compile(r"<!--\s*VISUAL_ARC_START:\s*([A-Za-z0-9_.-]+)\s*-->")
ARC_END_RE = re.compile(r"<!--\s*VISUAL_ARC_END\s*-->")


class ParseError(ValueError):
    pass


def _scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if value.lower() in {"null", "none"}:
        return None
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        return [] if not inner else [part.strip().strip("\"'") for part in inner.split(",")]
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return value.strip("\"'")


def _parse_block(unit_id: str, body: str) -> dict[str, Any]:
    unit: dict[str, Any] = {"id": unit_id}
    multiline: str | None = None
    buffers: dict[str, list[str]] = {}
    for raw in body.splitlines():
        line = raw.rstrip()
        header = re.match(r"^([a-zA-Z][a-zA-Z0-9_]*):\s*(.*)$", line)
        if header:
            key, value = header.groups()
            if key in {"prompt", "prompt_cn", "notes", "motion_intent", "cut_note"} and value in {"", "|"}:
                multiline = key
                buffers[key] = []
            else:
                multiline = None
                unit[key] = _scalar(value)
            continue
        if multiline is not None:
            buffers[multiline].append(line)
    for key, lines in buffers.items():
        unit[key] = "\n".join(lines).strip()
    unit.setdefault("layer", "shot")
    unit.setdefault("kind", "image")
    unit.setdefault("refs", [])
    unit.setdefault("depends_on", list(unit["refs"]))
    unit.setdefault("aux_inputs", [])
    unit.setdefault("keyframe_slot", "start")
    return unit


def parse_storyboard_text(text: str) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    units: list[dict[str, Any]] = []
    cursor = 0
    while match := START_RE.search(text, cursor):
        end = END_RE.search(text, match.end())
        if not end:
            raise ParseError(f"Missing PROMPT_END for {match.group(1)}")
        units.append(_parse_block(match.group(1), text[match.end():end.start()]))
        cursor = end.end()
    arcs: dict[str, list[str]] = {}
    cursor = 0
    while match := ARC_START_RE.search(text, cursor):
        end = ARC_END_RE.search(text, match.end())
        if not end:
            raise ParseError(f"Missing VISUAL_ARC_END for {match.group(1)}")
        lines = []
        for raw in text[match.end():end.start()].splitlines():
            cleaned = raw.strip().lstrip("-* ").strip()
            if cleaned:
                lines.append(cleaned)
        arcs[match.group(1)] = lines
        cursor = end.end()
    return units, arcs


def parse_storyboard(path: Path) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    try:
        return parse_storyboard_text(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ParseError(f"Cannot read storyboard {path}: {exc}") from exc

