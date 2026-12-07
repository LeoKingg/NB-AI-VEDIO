from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


START_RE = re.compile(r"<!--\s*PROMPT_START:\s*([A-Za-z0-9_.-]+)\s*-->")
END_RE = re.compile(r"<!--\s*PROMPT_END\s*-->")
ARC_START_RE = re.compile(r"<!--\s*VISUAL_ARC_START:\s*([A-Za-z0-9_.-]+)\s*-->")
ARC_END_RE = re.compile(r"<!--\s*VISUAL_ARC_END\s*-->")
ENTITY_START_RE = re.compile(r"<!--\s*ENTITY_START:\s*([A-Za-z0-9_.-]+)\s*-->")
ENTITY_END_RE = re.compile(r"<!--\s*ENTITY_END\s*-->")

KNOWN_UNIT_KEYS = {
    "layer",
    "entity_group",
    "entity_id",
    "act",
    "shot_id",
    "shot_order",
    "keyframe_slot",
    "title",
    "model",
    "aspect_ratio",
    "resolution",
    "refs",
    "depends_on",
    "aux_inputs",
    "est_duration_sec",
    "speaker_id",
    "dialogue_excerpt",
    "shot_function",
    "planned_camera_move",
    "audio_bridge",
    "cut_note",
    "motion_intent",
    "state_tags",
    "state_transitions",
    "ref_excludes",
    "prompt",
    "prompt_cn",
    "notes",
    "kind",
}
MULTILINE_KEYS = {"prompt", "prompt_cn", "notes", "motion_intent", "cut_note", "dialogue_excerpt"}
STRING_KEYS = {
    "layer",
    "entity_group",
    "entity_id",
    "act",
    "shot_id",
    "keyframe_slot",
    "title",
    "model",
    "aspect_ratio",
    "resolution",
    "speaker_id",
    "dialogue_excerpt",
    "shot_function",
    "planned_camera_move",
    "audio_bridge",
    "cut_note",
    "motion_intent",
    "kind",
    "group",
    "name",
    "master_asset",
    "anchor_asset",
    "tone_notes",
    "ref_audio_path",
}
KNOWN_ENTITY_KEYS = {
    "group",
    "name",
    "anchors",
    "tone_notes",
    "ref_audio_path",
    "voice_profile",
    "master_asset",
    "angle_plates",
    "anchor_asset",
    "states",
}


class ParseError(ValueError):
    pass


def _parse_mapping(inner: str) -> dict[str, str]:
    inner = inner.strip()
    if not inner:
        return {}
    try:
        parsed = json.loads("{" + inner + "}")
        if isinstance(parsed, dict):
            return {str(k).strip(): str(v).strip() for k, v in parsed.items()}
    except json.JSONDecodeError:
        pass
    mapping: dict[str, str] = {}
    for pair in inner.split(","):
        if not pair.strip():
            continue
        if ":" not in pair:
            raise ParseError(f"Invalid mapping entry: {pair!r}")
        raw_k, raw_v = pair.split(":", 1)
        mapping[raw_k.strip().strip("\"'")] = raw_v.strip().strip("\"'")
    return mapping


def _scalar(value: str, key: str = "") -> Any:
    value = value.strip()
    if not value:
        return ""
    if value.lower() == "null":
        return None
    if value.lower() == "none":
        return "none" if key == "audio_bridge" else None
    if value.startswith("{") and value.endswith("}"):
        return _parse_mapping(value[1:-1])
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(part).strip() for part in parsed]
        except json.JSONDecodeError:
            pass
        return [part.strip().strip("\"'") for part in inner.split(",") if part.strip()]
    if key in STRING_KEYS:
        return value.strip("\"'")
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return value.strip("\"'")


def _strip_indent(lines: list[str]) -> str:
    non_empty = [line for line in lines if line.strip()]
    if not non_empty:
        return ""
    min_indent = min(len(line) - len(line.lstrip(" ")) for line in non_empty)
    return "\n".join(line[min_indent:] if len(line) >= min_indent else line for line in lines).strip()


def _parse_block(unit_id: str, body: str) -> dict[str, Any]:
    unit: dict[str, Any] = {"id": unit_id}
    multiline: str | None = None
    buffers: dict[str, list[str]] = {}
    for raw in body.splitlines():
        line = raw.rstrip()
        header = re.match(r"^([a-zA-Z][a-zA-Z0-9_]*):\s*(.*)$", line)
        if header and header.group(1) in KNOWN_UNIT_KEYS:
            key, value = header.groups()
            if key in MULTILINE_KEYS and value in {"", "|", ">"}:
                multiline = key
                buffers[key] = []
            else:
                multiline = None
                unit[key] = _scalar(value, key=key)
            continue
        if multiline is not None:
            buffers[multiline].append(line)
        elif header:
            # Allow custom metadata headers only when NOT inside a multiline prompt/notes body.
            key, value = header.groups()
            unit[key] = _scalar(value, key=key)
    for key, lines in buffers.items():
        unit[key] = _strip_indent(lines)
    unit.setdefault("layer", "shot")
    unit.setdefault("kind", "image")
    unit.setdefault("refs", [])
    if not isinstance(unit["refs"], list):
        unit["refs"] = [str(unit["refs"])] if unit["refs"] else []
    unit.setdefault("depends_on", list(unit["refs"]))
    if not isinstance(unit["depends_on"], list):
        unit["depends_on"] = [str(unit["depends_on"])] if unit["depends_on"] else []
    unit.setdefault("aux_inputs", [])
    unit.setdefault("keyframe_slot", "start")
    if "state_tags" in unit and unit["state_tags"] is not None and not isinstance(unit["state_tags"], dict):
        raise ParseError(f"state_tags for {unit_id} must be a mapping like {{PRP-PHONE: S0}}")
    if "state_transitions" in unit and unit["state_transitions"] is not None and not isinstance(unit["state_transitions"], dict):
        raise ParseError(f"state_transitions for {unit_id} must be a mapping like {{PRP-PHONE: 'S0->S1 | event'}}")
    if "ref_excludes" in unit and unit["ref_excludes"] is not None and not isinstance(unit["ref_excludes"], dict):
        raise ParseError(f"ref_excludes for {unit_id} must be a mapping like {{ENT-LIN-FACE: '不继承旧道具'}}")
    return unit


def _parse_entity_block(entity_id: str, body: str) -> dict[str, Any]:
    entity: dict[str, Any] = {"id": entity_id}
    for raw in body.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        header = re.match(r"^([a-zA-Z][a-zA-Z0-9_]*):\s*(.*)$", line)
        if header and header.group(1) in KNOWN_ENTITY_KEYS:
            key, value = header.groups()
            entity[key] = _scalar(value, key=key)
    if not entity.get("group"):
        raise ParseError(f"Entity block {entity_id} requires a 'group' (actors, spaces, or props)")
    return entity


def parse_document_text(text: str) -> tuple[list[dict[str, Any]], dict[str, list[str]], list[dict[str, Any]]]:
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

    entities: list[dict[str, Any]] = []
    cursor = 0
    while match := ENTITY_START_RE.search(text, cursor):
        end = ENTITY_END_RE.search(text, match.end())
        if not end:
            raise ParseError(f"Missing ENTITY_END for {match.group(1)}")
        entities.append(_parse_entity_block(match.group(1), text[match.end():end.start()]))
        cursor = end.end()

    return units, arcs, entities


def parse_storyboard_text(text: str) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    units, arcs, _ = parse_document_text(text)
    return units, arcs


def parse_document(path: Path) -> tuple[list[dict[str, Any]], dict[str, list[str]], list[dict[str, Any]]]:
    try:
        return parse_document_text(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ParseError(f"Cannot read storyboard {path}: {exc}") from exc
