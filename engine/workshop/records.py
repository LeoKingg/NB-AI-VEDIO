from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from ..storage import (
    ManifestError,
    atomic_write_json,
    atomic_write_text,
    sandbox_path,
    utcnow,
)
from ..project_state import normalize_act_id
from .constants import DRAFT_WRITE_LOCK, MAX_TEXT, STATE_REL, VERSIONS_REL, WORKSHOP_DIR
from .staleness import text_digest, has_meaningful_body, next_act_id, outline_version


def read_workshop_script(root: Path) -> str:
    path = sandbox_path(root, "01_script_pack.md")
    if not path.is_file():
        return ""
    if path.stat().st_size > MAX_TEXT:
        raise ManifestError("剧本超过单次改稿长度，请按幕整理后重试。")
    return path.read_text(encoding="utf-8-sig")


def _default_brief(script_locked: bool, nxt_act: str) -> dict[str, Any]:
    return {
        "mode": "append_act" if script_locked else "original",
        "target_act": nxt_act if script_locked else "01",
        "premise": "",
        "target_duration": "60-90秒",
        "act_count": 1,
        "tone": "",
        "style_hint": "",
        "ending_type": "aftertaste",
        "reference_file": "",
        "direction_id": "",
        "source_report_version": "",
        "keep_items": [],
        "swap_items": {"theme": "", "characters": "", "space": "", "prop": "", "hook_idea": ""},
        "apply_subtraction": True,
    }


def normalize_brief(raw: dict[str, Any], *, script_locked: bool, nxt_act: str) -> dict[str, Any]:
    base = _default_brief(script_locked, nxt_act)
    if not isinstance(raw, dict):
        return base
    mode = str(raw.get("mode") or base["mode"]).strip()
    if script_locked:
        mode = "append_act"
    elif mode not in {"original", "adaptation"}:
        mode = "adaptation" if raw.get("reference_file") else "original"
    target_act = normalize_act_id(str(raw.get("target_act") or base["target_act"])) or base["target_act"]
    if script_locked and int(target_act) < int(nxt_act):
        target_act = nxt_act
    try:
        act_count = max(1, min(200, int(raw.get("act_count") or 1)))
    except (TypeError, ValueError):
        act_count = 1
    ending_type = str(raw.get("ending_type") or "aftertaste").strip()
    if ending_type not in {"aftertaste", "cliffhanger"}:
        ending_type = "aftertaste"
    keep_raw = raw.get("keep_items")
    keep_items = [str(x).strip() for x in keep_raw if str(x).strip()] if isinstance(keep_raw, list) else []
    swap_raw = raw.get("swap_items") if isinstance(raw.get("swap_items"), dict) else {}
    swap_items = {
        key: str(swap_raw.get(key) or "").strip()[:600]
        for key in ("theme", "characters", "space", "prop", "hook_idea")
    }
    return {
        "mode": mode,
        "target_act": target_act,
        "premise": str(raw.get("premise") or "").strip()[:3000],
        "target_duration": str(raw.get("target_duration") or "60-90秒").strip()[:40],
        "act_count": act_count,
        "tone": str(raw.get("tone") or "").strip()[:200],
        "style_hint": str(raw.get("style_hint") or "").strip()[:400],
        "ending_type": ending_type,
        "reference_file": str(raw.get("reference_file") or "").strip(),
        "direction_id": str(raw.get("direction_id") or "").strip(),
        "source_report_version": str(raw.get("source_report_version") or "").strip(),
        "keep_items": keep_items[:20],
        "swap_items": swap_items,
        "apply_subtraction": bool(raw.get("apply_subtraction", True)),
    }


def normalize_outline(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ManifestError("故事蓝图必须是 JSON 对象。")
    actors = []
    for idx, item in enumerate(raw.get("actors") or [], start=1):
        if not isinstance(item, dict):
            continue
        actors.append({
            "id": str(item.get("id") or f"ACT-{idx:02d}").strip(),
            "name": str(item.get("name") or "").strip(),
            "baseline_look": str(item.get("baseline_look") or "").strip(),
            "voice_anchor": str(item.get("voice_anchor") or "").strip(),
            "ref_audio_path": str(item.get("ref_audio_path") or "").strip(),
            "motivation": str(item.get("motivation") or "").strip(),
        })
    spaces = []
    for idx, item in enumerate(raw.get("spaces") or [], start=1):
        if not isinstance(item, dict):
            continue
        spaces.append({
            "id": str(item.get("id") or f"SPC-{idx:02d}").strip(),
            "name": str(item.get("name") or "").strip(),
            "topology_and_lights": str(item.get("topology_and_lights") or "").strip(),
        })
    props = []
    for idx, item in enumerate(raw.get("props") or [], start=1):
        if not isinstance(item, dict):
            continue
        props.append({
            "id": str(item.get("id") or f"PRP-{idx:02d}").strip(),
            "name": str(item.get("name") or "").strip(),
            "s0": str(item.get("s0") or "").strip(),
            "s1": str(item.get("s1") or "").strip(),
        })
    acts = []
    for idx, item in enumerate(raw.get("acts") or [], start=1):
        if not isinstance(item, dict):
            continue
        beats = []
        for bidx, beat in enumerate(item.get("beats") or [], start=1):
            if not isinstance(beat, dict):
                continue
            beats.append({
                "beat_id": str(beat.get("beat_id") or f"B{bidx:02d}").strip(),
                "phase": str(beat.get("phase") or "推进").strip(),
                "summary": str(beat.get("summary") or "").strip(),
                "visual_subtext": str(beat.get("visual_subtext") or "").strip(),
                "dialogue_hint": str(beat.get("dialogue_hint") or "").strip(),
            })
        h4 = item.get("handoff_4d") if isinstance(item.get("handoff_4d"), dict) else None
        handoff_4d = None
        if h4:
            handoff_4d = {
                "appearance": str(h4.get("appearance") or "").strip(),
                "emotion_voice": str(h4.get("emotion_voice") or "").strip(),
                "blocking_gaze": str(h4.get("blocking_gaze") or "").strip(),
                "space_prop": str(h4.get("space_prop") or "").strip(),
            }
        acts.append({
            "act_id": normalize_act_id(str(item.get("act_id") or idx)) or f"{idx:02d}",
            "title": str(item.get("title") or f"第 {idx:02d} 幕").strip(),
            "hook_3s": str(item.get("hook_3s") or "").strip(),
            "beats": beats,
            "ending": str(item.get("ending") or "").strip(),
            "handoff_4d": handoff_4d,
        })
    adaptation_table = []
    for item in (raw.get("adaptation_table") or []):
        if not isinstance(item, dict):
            continue
        adaptation_table.append({
            "ref_beat": str(item.get("ref_beat") or "").strip(),
            "kept_skeleton": str(item.get("kept_skeleton") or "").strip(),
            "adapted_plot": str(item.get("adapted_plot") or "").strip(),
            "decision_refs": [str(x).strip() for x in (item.get("decision_refs") or []) if str(x or "").strip()]
            if isinstance(item.get("decision_refs"), list)
            else ([str(item.get("decision_refs")).strip()] if str(item.get("decision_refs") or "").strip() else []),
        })

    outline: dict[str, Any] = {
        "logline": str(raw.get("logline") or "").strip(),
        "fixed_style_sentence": str(raw.get("fixed_style_sentence") or "").strip(),
        "asset_style_sentence": str(raw.get("asset_style_sentence") or "").strip(),
        "mood_and_anti_ai": str(raw.get("mood_and_anti_ai") or "").strip(),
        "actors": actors,
        "spaces": spaces,
        "props": props,
        "acts": acts,
        "adaptation_table": adaptation_table,
        "updated_at": utcnow(),
    }
    if not outline["logline"] and not outline["acts"]:
        raise ManifestError("故事蓝图至少需要包含一句话片核（logline）或分幕节拍（acts）。")
    outline["outline_version"] = outline_version(outline)
    return outline


def _pending_draft(loaded):
    if "pending_draft" in loaded:
        draft = loaded["pending_draft"]
        return draft if isinstance(draft, dict) and draft.get("content") else None
    legacy = loaded.get("active_job")
    if not isinstance(legacy, dict) or legacy.get("kind") != "script" or legacy.get("status") != "ready" or not legacy.get("content"):
        return None
    return {"draft_id": legacy.get("job_id"), **{key: legacy.get(key, "") for key in
            ("content", "base_digest", "scope", "version_id", "message", "source")}}


def read_workshop_state(root: Path, manifest: dict[str, Any], script_text: str) -> dict[str, Any]:
    path = sandbox_path(root, STATE_REL)
    locked = bool(manifest["project"].get("script_locked"))
    nxt = next_act_id(script_text, manifest)
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            loaded = {}
    else:
        loaded = {}
    if not isinstance(loaded, dict):
        loaded = {}
    saved_brief = loaded.get("brief") if isinstance(loaded.get("brief"), dict) else {}
    brief = normalize_brief(saved_brief, script_locked=locked, nxt_act=nxt)
    has_body = has_meaningful_body(script_text)
    step = int(loaded.get("step") or (3 if has_body else 1))
    if locked and has_body and saved_brief.get("mode") != "append_act":
        step = 3
    step = max(1, min(3, step))
    ol_conf = loaded.get("outline_confirmation") if isinstance(loaded.get("outline_confirmation"), dict) else {}
    return {
        "schema_version": "2.1",
        "step": step,
        "free_reference": str(loaded.get("free_reference") or ""),
        "brief": brief,
        "outline": loaded.get("outline") if isinstance(loaded.get("outline"), dict) else None,
        "outline_confirmation": {
            "confirmed": bool(ol_conf.get("confirmed", False)),
            "confirmed_at": str(ol_conf.get("confirmed_at") or ""),
            "confirmed_outline_version": str(ol_conf.get("confirmed_outline_version") or ""),
            "source_report_version": str(ol_conf.get("source_report_version") or ""),
            "source_config_version": str(ol_conf.get("source_config_version") or ""),
        },
        "script_lineage": loaded.get("script_lineage") if isinstance(loaded.get("script_lineage"), dict) else {},
        "last_restored_qa": loaded.get("last_restored_qa") if isinstance(loaded.get("last_restored_qa"), dict) else None,
        "semantic_review": loaded.get("semantic_review") if isinstance(loaded.get("semantic_review"), dict) else None,
        "versions": loaded.get("versions") if isinstance(loaded.get("versions"), list) else [],
        "pending_draft": _pending_draft(loaded),
    }


def save_workshop_state(root: Path, state: dict[str, Any]) -> None:
    sandbox_path(root, WORKSHOP_DIR).mkdir(parents=True, exist_ok=True)
    atomic_write_json(sandbox_path(root, STATE_REL), state)


def record_version(
    root: Path,
    state: dict[str, Any],
    content: str,
    *,
    source: str,
    scope: str = "full",
    summary: str = "",
    qa: dict[str, Any] | None = None,
) -> dict[str, Any]:
    versions_dir = sandbox_path(root, VERSIONS_REL)
    versions_dir.mkdir(parents=True, exist_ok=True)
    versions = list(state.get("versions") or [])
    digest = text_digest(content)
    if versions:
        last_path = sandbox_path(root, versions[-1]["file"])
        if last_path.is_file() and text_digest(last_path.read_text(encoding="utf-8")) == digest:
            return versions[-1]
    next_num = max((int(v["version_id"][1:]) for v in versions), default=0) + 1
    vid = f"v{next_num:03d}"
    rel = f"{VERSIONS_REL}/{vid}.md"
    atomic_write_text(sandbox_path(root, rel), content)
    record = {
        "version_id": vid,
        "file": rel,
        "created_at": utcnow(),
        "source": source,
        "scope": scope,
        "summary": summary or source,
        "digest": digest,
        "p0": len((qa or {}).get("p0") or []),
        "p1": len((qa or {}).get("p1") or []),
    }
    versions.append(record)
    state["versions"] = versions[-30:]
    return record


def latest_saved_draft(root, state):
    for version in reversed(state["versions"]):
        try:
            content = sandbox_path(root, version["file"]).read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            continue
        if has_meaningful_body(content):
            return {"version_id": version["version_id"], "content": content}
    return None


def reader_sources(root, state, script_text):
    draft = state.get("pending_draft") or {}
    candidate = draft.get("content")
    saved = None
    if not candidate and not has_meaningful_body(script_text):
        saved = latest_saved_draft(root, state)
    return candidate or (saved or {}).get("content"), saved


def reader_snapshot(state, script_text, locked, candidate):
    versions = state["versions"]

    def describe(text, fallback):
        digest = text_digest(text)
        record = next((v for v in reversed(versions) if v.get("digest") == digest), {})
        return {"version": record.get("version_id") or fallback, "digest": digest}

    formal = describe(script_text, "正文") if has_meaningful_body(script_text) else None
    draft = describe(candidate, "候选稿") if candidate else None
    pending = state.get("pending_draft") or {}
    key = [locked, text_digest(script_text), draft, pending.get("draft_id"),
           versions[-1]["version_id"] if versions else ""]
    return {"formal": formal, "candidate": draft, "key": text_digest(json.dumps(key, sort_keys=True))}


@contextmanager
def draft_write_lock(root):
    with DRAFT_WRITE_LOCK:
        yield
