"""Reference Replica & Entry A Adaptation Config V2.1: single authoritative adaptation config, linkage checks, pure-text guardrail, and route splitting."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .manifest import (
    MANIFEST_LOCK,
    ManifestError,
    atomic_write_json,
    load_manifest,
    project_dir,
    sandbox_path,
    utcnow,
)
from .reference_breakdown import breakdown_report_version, load_breakdown
from .script_workshop import (
    PLAYBOOK_PATH,
    TEMPLATE_PATH,
    VISUAL_BIBLE_PATH,
    _read_guide,
    _read_script,
    _read_state,
    _save_state,
)


SCHEMA_VERSION = "2.1"
REPLICA_FILE = "reference_replica.json"
PROFILES = ("faithful", "reskin")
DIALOGUE_POLICIES = ("keep", "rewrite_same_beat", "silent")
DECISION_ACTIONS = ("unconfirmed", "keep", "option", "custom", "delete")

LINKAGE_SEMANTIC_DIMENSIONS: list[dict[str, str]] = [
    {"id": "identity_relation_consistency", "label": "人物身份及关系是否一致"},
    {"id": "desire_motivation_validity", "label": "人物欲望、行为及动机是否成立"},
    {"id": "conflict_origin_fit", "label": "冲突起因是否符合新设定"},
    {"id": "core_prop_function", "label": "核心道具是否仍能承担原有或新设计的叙事功能"},
    {"id": "reveal_twist_naturalness", "label": "信息揭示及反转是否自然"},
    {"id": "emotion_coherence", "label": "人物情绪与预期观众情绪是否连贯"},
    {"id": "ending_causality", "label": "结局是否与前文因果关系自洽"},
    {"id": "ai_production_cost", "label": "是否存在不必要的高成本制片要求"},
    {"id": "independent_expression", "label": "是否具有独立的情节、对白及表达，而非机械换皮"},
]

DIALOGUE_RULES = {
    "keep": "保留原片台词的原意与停顿。有逐字稿时可参照原话，缺少逐字稿时依据画面动作与可读字幕写自然的对白。",
    "rewrite_same_beat": "保持原片情绪转折的时机，按新人物和场景重写对白，保留 ≥30% 视觉潜台词。",
    "silent": "全片无人物对白，用动作、眼神、道具变化与实景音效传达情绪。",
}


def _clean_text(value: Any, limit: int = 2000) -> str:
    return str(value or "").strip()[:limit]


def _clean_str_list(value: Any, limit: int = 40) -> list[str]:
    if isinstance(value, list):
        out = [str(v).strip() for v in value if str(v or "").strip()]
        return out[:limit]
    if isinstance(value, str) and value.strip():
        return [part.strip(" -•\t") for part in value.splitlines() if part.strip(" -•\t")][:limit]
    return []


def _map_camera_move_token(raw: str) -> str:
    text = (raw or "").lower()
    if any(k in text for k in ("移焦", "rack", "变焦")):
        return "rack-focus"
    if any(k in text for k in ("环绕", "arc", "绕")):
        return "arc"
    if any(k in text for k in ("升降", "crane", "俯冲", "拉升")):
        return "crane"
    if any(k in text for k in ("手持", "handheld", "晃")):
        return "handheld"
    if any(k in text for k in ("跟拍", "follow", "追踪", "跟镜")):
        return "follow"
    if any(k in text for k in ("横移", "侧移", "track", "平移")):
        return "track"
    if any(k in text for k in ("摇", "pan", "tilt", "扫")):
        return "pan"
    if any(k in text for k in ("拉", "后撤", "dolly-out", "拉远")):
        return "dolly-out"
    if any(k in text for k in ("推", "前推", "dolly-in", "逼近")):
        return "dolly-in"
    return "locked"


def _normalize_overrides(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize override fields without truncating or discarding structured custom keys."""
    src = raw if isinstance(raw, dict) else {}
    policy = str(src.get("dialogue_policy") or "keep").strip()
    if policy not in DIALOGUE_POLICIES:
        policy = "keep"
    normalized: dict[str, Any] = {
        "style_override": _clean_text(src.get("style_override"), 800),
        "actor_swap": _clean_text(src.get("actor_swap"), 800),
        "space_swap": _clean_text(src.get("space_swap"), 800),
        "prop_swap": _clean_text(src.get("prop_swap"), 800),
        "dialogue_policy": policy,
    }
    # Preserve any additional structured override keys without dropping them
    for key, val in src.items():
        if key in normalized or not isinstance(key, str) or not key.strip():
            continue
        if isinstance(val, (str, int, float, bool)):
            cleaned = _clean_text(val, 1000) if isinstance(val, str) else val
            if cleaned != "":
                normalized[key] = cleaned
        elif isinstance(val, list):
            normalized[key] = _clean_str_list(val)
        elif isinstance(val, dict):
            normalized[key] = val
    return normalized


def _normalize_decision_selections(
    raw_selections: Any,
    breakdown: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Normalize per-decision creator choices. Never auto-confirms AI recommendations."""
    menu = ((breakdown or {}).get("adaptation_blueprint") or {}).get("decision_menu") or []
    menu_by_id = {
        str(item.get("decision_id") or "").strip(): item
        for item in menu
        if isinstance(item, dict) and str(item.get("decision_id") or "").strip()
    }

    entries: list[tuple[str, Any]] = []
    if isinstance(raw_selections, dict):
        entries = [(str(k).strip(), v) for k, v in raw_selections.items() if str(k).strip()]
    elif isinstance(raw_selections, list):
        for item in raw_selections:
            if isinstance(item, dict):
                did = str(item.get("decision_id") or item.get("id") or "").strip()
                if did:
                    entries.append((did, item))

    result: dict[str, dict[str, Any]] = {}
    for did, raw_val in entries:
        menu_item = menu_by_id.get(did) or {}
        options_by_id = {
            str(o.get("option_id") or "").strip(): o
            for o in (menu_item.get("options") or [])
            if isinstance(o, dict) and str(o.get("option_id") or "").strip()
        }
        if isinstance(raw_val, str):
            tok = raw_val.strip()
            if tok in ("", "待确认", "unconfirmed"):
                action, option_id, custom_value, note = "unconfirmed", "", "", ""
            elif tok in ("keep", "保留", "保留原设定"):
                action, option_id, custom_value, note = "keep", "", "", ""
            elif tok in ("delete", "删除"):
                action, option_id, custom_value, note = "delete", "", "", ""
            elif tok in options_by_id:
                action, option_id, custom_value, note = "option", tok, "", ""
            else:
                action, option_id, custom_value, note = "custom", "", tok, ""
        elif isinstance(raw_val, dict):
            action = str(raw_val.get("action") or "unconfirmed").strip().lower()
            if action not in DECISION_ACTIONS:
                if raw_val.get("custom_value"):
                    action = "custom"
                elif raw_val.get("option_id"):
                    action = "option"
                else:
                    action = "unconfirmed"
            option_id = _clean_text(raw_val.get("option_id"), 100)
            custom_value = _clean_text(raw_val.get("custom_value"), 1000)
            note = _clean_text(raw_val.get("note"), 500)
        else:
            continue

        opt_obj = options_by_id.get(option_id) or {}
        option_label = _clean_text(
            (raw_val.get("option_label") if isinstance(raw_val, dict) else "") or opt_obj.get("label"),
            200,
        )
        result[did] = {
            "decision_id": did,
            "dimension": _clean_text(menu_item.get("dimension") or (raw_val.get("dimension") if isinstance(raw_val, dict) else ""), 100),
            "attribute_type": _clean_text(menu_item.get("attribute_type") or (raw_val.get("attribute_type") if isinstance(raw_val, dict) else ""), 60),
            "action": action,
            "option_id": option_id if action == "option" else "",
            "option_label": option_label if action == "option" else "",
            "custom_value": custom_value if action == "custom" else "",
            "note": note,
            "is_ai_recommended": bool(action == "option" and option_id and option_id == str(menu_item.get("ai_recommended_option") or "").strip()),
        }

    # Ensure every menu item appears explicitly as unconfirmed if creator hasn't picked it yet
    for did, menu_item in menu_by_id.items():
        if did not in result:
            result[did] = {
                "decision_id": did,
                "dimension": _clean_text(menu_item.get("dimension"), 100),
                "attribute_type": _clean_text(menu_item.get("attribute_type"), 60),
                "action": "unconfirmed",
                "option_id": "",
                "option_label": "",
                "custom_value": "",
                "note": "",
                "is_ai_recommended": False,
            }
    return result


def apply_direction_to_selections(
    breakdown: dict[str, Any],
    direction_id: str,
    existing_selections: dict[str, dict[str, Any]] | None = None,
    *,
    overwrite_custom: bool = False,
) -> dict[str, Any]:
    """Apply a direction's preset_decisions while protecting existing custom creator inputs by default."""
    blueprint = (breakdown or {}).get("adaptation_blueprint") or {}
    directions = blueprint.get("directions") or []
    direction = next((d for d in directions if isinstance(d, dict) and str(d.get("id") or "") == direction_id), None)
    if direction is None:
        raise ManifestError(f"找不到整体改编方案：{direction_id}。")

    current = _normalize_decision_selections(existing_selections or {}, breakdown)
    presets = direction.get("preset_decisions") if isinstance(direction.get("preset_decisions"), dict) else {}
    preserved_custom_ids: list[str] = []
    updated = json.loads(json.dumps(current, ensure_ascii=False))

    for did, preset_opt in presets.items():
        existing_entry = updated.get(did) or {}
        if not overwrite_custom and existing_entry.get("action") == "custom" and existing_entry.get("custom_value"):
            preserved_custom_ids.append(did)
            continue
        updated[did] = {"decision_id": did, "action": "option", "option_id": str(preset_opt).strip()}

    normalized = _normalize_decision_selections(updated, breakdown)
    return {
        "direction": direction,
        "decision_selections": normalized,
        "preserved_custom_ids": preserved_custom_ids,
    }


def _build_reference_shots(breakdown: dict[str, Any]) -> list[dict[str, Any]]:
    shots = breakdown.get("shots") or []
    mapped: list[dict[str, Any]] = []
    for idx, shot in enumerate(shots, start=1):
        if not isinstance(shot, dict):
            continue
        ref_sid = str(shot.get("shot_id") or f"S{idx:02d}").strip()
        start = round(float(shot.get("start_sec") or 0.0), 2)
        end = round(float(shot.get("end_sec") or start), 2)
        dur = round(float(shot.get("duration_sec") or max(0.0, end - start)), 2)
        cam_move = _clean_text(shot.get("camera_angle_move") or shot.get("camera_movement"), 160) or "未确认"
        mapped.append({
            "order": idx,
            "ref_shot_id": ref_sid,
            "start_sec": start,
            "end_sec": end,
            "duration_sec": dur,
            "timecode_status": _clean_text(shot.get("timecode_status"), 40) or "confirmed",
            "frame_file": _clean_text(shot.get("frame_file"), 260),
            "shot_size": _clean_text(shot.get("shot_size"), 80) or "未确认",
            "camera_angle": _clean_text(shot.get("camera_angle"), 120),
            "composition": _clean_text(shot.get("composition"), 240),
            "camera_movement": _clean_text(shot.get("camera_movement"), 120),
            "camera_angle_move": cam_move,
            "planned_camera_move": _map_camera_move_token(cam_move),
            "characters_in_frame": _clean_text(shot.get("characters_in_frame"), 240),
            "scene": _clean_text(shot.get("scene"), 160),
            "costume_makeup": _clean_text(shot.get("costume_makeup"), 240),
            "props_state": _clean_text(shot.get("props_state"), 240),
            "visual_action": _clean_text(shot.get("visual_action"), 600),
            "expression_micro_acting": _clean_text(shot.get("expression_micro_acting"), 300),
            "eyeline_interaction": _clean_text(shot.get("eyeline_interaction"), 240),
            "speaker": _clean_text(shot.get("speaker"), 120),
            "dialogue": _clean_text(shot.get("dialogue"), 400),
            "narration": _clean_text(shot.get("narration"), 300),
            "voiceover_offscreen": _clean_text(shot.get("voiceover_offscreen"), 300),
            "ambient_sound": _clean_text(shot.get("ambient_sound"), 200),
            "sfx": _clean_text(shot.get("sfx"), 200),
            "music": _clean_text(shot.get("music"), 200),
            "silence_pause": _clean_text(shot.get("silence_pause"), 200),
            "sound_evidence_source": _clean_text(shot.get("sound_evidence_source"), 80),
            "dialogue_or_caption": _clean_text(shot.get("dialogue_or_caption"), 400),
            "transition": _clean_text(shot.get("transition"), 120),
            "sound_bridge": _clean_text(shot.get("sound_bridge"), 200),
            "emotional_effect": _clean_text(shot.get("emotional_effect"), 240),
            "narrative_role": _clean_text(shot.get("narrative_role"), 300),
            "evidence_source": _clean_text(shot.get("evidence_source"), 80),
        })
    return mapped


def _sanitize_breakdown_for_prompt(breakdown: dict[str, Any]) -> dict[str, Any]:
    """Return full V2.1 text-only breakdown intelligence for LLM authoring (ZERO image paths)."""
    clean_shots = []
    for shot in (breakdown.get("shots") or []):
        if not isinstance(shot, dict):
            continue
        clean_shots.append({k: v for k, v in shot.items() if k != "frame_file"})
    return {
        "schema_version": breakdown.get("schema_version") or "2.0",
        "report_version": breakdown.get("report_version") or breakdown_report_version(breakdown),
        "review_status": breakdown.get("review_status") or "ready_for_review",
        "transcript_source": breakdown.get("transcript_source") or "none",
        "core_diagnosis": breakdown.get("core_diagnosis") or {},
        "beats": breakdown.get("beats") or [],
        "visual_dna_and_subtraction": breakdown.get("visual_dna_and_subtraction") or {},
        "adaptation_blueprint": breakdown.get("adaptation_blueprint") or {},
        "shots": clean_shots,
    }


def compute_replica_config_version(replica: dict[str, Any] | None) -> str:
    """Deterministic fingerprint of substantive adaptation decisions (excludes volatile timestamps/status)."""
    if not isinstance(replica, dict):
        return ""
    canonical = {
        "source_file": replica.get("source_file") or "",
        "profile": replica.get("profile") or "faithful",
        "selected_direction_id": replica.get("selected_direction_id") or "",
        "decision_selections": replica.get("decision_selections") or {},
        "retained_functions": replica.get("retained_functions") or [],
        "dropped_functions": replica.get("dropped_functions") or [],
        "linkage_adjustments": replica.get("linkage_adjustments") or [],
        "overrides": replica.get("overrides") or {},
        "note": replica.get("note") or "",
    }
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:12]


def run_mechanical_linkage_check(
    replica: dict[str, Any],
    breakdown: dict[str, Any] | None,
) -> dict[str, Any]:
    """Deterministic structural linkage check ONLY (never uses hardcoded keywords for creative judgment)."""
    conflicts: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def add_conflict(
        code: str,
        message: str,
        *,
        decision_id: str = "",
        linked_elements: list[str] | None = None,
        affected_beats: list[str] | None = None,
        minimal_fix: str = "",
        blocking: bool = True,
    ) -> None:
        item = {
            "code": code,
            "severity": "error" if blocking else "warning",
            "decision_id": decision_id,
            "linked_elements": linked_elements or [],
            "affected_beats": affected_beats or [],
            "message": message,
            "minimal_fix": minimal_fix,
        }
        if blocking:
            conflicts.append(item)
        else:
            warnings.append(item)

    if breakdown is None:
        add_conflict("MISSING_BREAKDOWN", "找不到关联的原片拆解报告。", minimal_fix="请先完成并保存原片拆解报告。")
        return {"ok": False, "conflicts": conflicts, "warnings": warnings}

    current_report_ver = breakdown.get("report_version") or breakdown_report_version(breakdown)
    saved_report_ver = str(replica.get("report_version") or "").strip()
    if saved_report_ver and current_report_ver and saved_report_ver != current_report_ver:
        add_conflict(
            "REPORT_VERSION_MISMATCH",
            f"原片拆解报告已更新（当前版本 {current_report_ver}，改编配置基于旧版 {saved_report_ver}），请重新核对改编配置。",
            minimal_fix="审阅最新原片拆解报告并重新确认改编配置。",
            blocking=True,
        )

    blueprint = breakdown.get("adaptation_blueprint") or {}
    directions = blueprint.get("directions") or []
    dir_ids = {str(d.get("id") or "") for d in directions if isinstance(d, dict) and d.get("id")}
    selected_dir = str(replica.get("selected_direction_id") or "").strip()
    if selected_dir and dir_ids and selected_dir not in dir_ids:
        add_conflict(
            "INVALID_DIRECTION_REF",
            f"选中的整体改编方案「{selected_dir}」不在当前原片拆解方案列表中。",
            minimal_fix="请选择当前拆解报告中存在的整体方案或清空整体方案。",
        )

    menu = blueprint.get("decision_menu") or []
    menu_by_id = {
        str(m.get("decision_id") or "").strip(): m
        for m in menu
        if isinstance(m, dict) and str(m.get("decision_id") or "").strip()
    }
    selections = replica.get("decision_selections") if isinstance(replica.get("decision_selections"), dict) else {}
    dropped_fns = set(replica.get("dropped_functions") or [])
    linkage_adj = replica.get("linkage_adjustments") or []

    modified_ids: set[str] = set()
    confirmed_any_choice = False

    for did, sel in selections.items():
        if not isinstance(sel, dict):
            continue
        action = str(sel.get("action") or "unconfirmed").strip()
        menu_item = menu_by_id.get(did)
        if menu_by_id and menu_item is None:
            add_conflict(
                "INVALID_DECISION_REF",
                f"改编决策编号 {did} 不存在于当前原片改编菜单中。",
                decision_id=did,
                minimal_fix="移除无效的改编决策编号��重新保存配置。",
            )
            continue
        if action != "unconfirmed":
            confirmed_any_choice = True
        if action in {"option", "custom", "delete"}:
            modified_ids.add(did)

        linked_el = list((menu_item or {}).get("linked_elements") or [])
        linked_bt = list((menu_item or {}).get("linked_beats") or [])
        if action == "option":
            opt_id = str(sel.get("option_id") or "").strip()
            valid_opts = {
                str(o.get("option_id") or "").strip()
                for o in ((menu_item or {}).get("options") or [])
                if isinstance(o, dict) and o.get("option_id")
            }
            if not opt_id or (valid_opts and opt_id not in valid_opts):
                add_conflict(
                    "INVALID_OPTION_REF",
                    f"决策 {did} 选中的方案编号「{opt_id or '空'}」无效。",
                    decision_id=did,
                    linked_elements=linked_el,
                    affected_beats=linked_bt,
                    minimal_fix="从当前候选选项中选择有效项，或改为自定义替换。",
                )
        elif action == "custom":
            if not str(sel.get("custom_value") or "").strip():
                add_conflict(
                    "EMPTY_CUSTOM_REPLACEMENT",
                    f"决策 {did} 选择了「自定义替换」，但未填写具体替换内容。",
                    decision_id=did,
                    linked_elements=linked_el,
                    affected_beats=linked_bt,
                    minimal_fix="填写具体自定义替换方案，或改选保留/候选方案。",
                )
        elif action == "delete":
            can_delete = bool((menu_item or {}).get("can_delete", True))
            attr_type = str((menu_item or {}).get("attribute_type") or "")
            if attr_type == "core_narrative_function":
                if not dropped_fns and not str(sel.get("note") or "").strip():
                    add_conflict(
                        "CORE_FUNCTION_DROPPED_UNACKNOWLEDGED",
                        f"决策 {did} 属于「核心叙事功能」，删除或放弃前须明示放弃项及替代设计说明。",
                        decision_id=did,
                        linked_elements=linked_el,
                        affected_beats=linked_bt,
                        minimal_fix="在「明确放弃的叙事功能」或该项备注中写明放弃原因及新的情绪/剧情替代方案。",
                        blocking=False,
                    )
            elif not can_delete:
                add_conflict(
                    "DELETE_NOT_ALLOWED",
                    f"决策 {did} 承担必要剧情支撑，不能直接删除而不提供替代设定。",
                    decision_id=did,
                    linked_elements=linked_el,
                    affected_beats=linked_bt,
                    minimal_fix="改为保留原设定、选择候选方案或填写自定义替换。",
                    blocking=True,
                )

    # Structural dependency graph check for linked_adaptation items
    for did, menu_item in menu_by_id.items():
        deps = [str(d).strip() for d in (menu_item.get("depends_on") or []) if str(d).strip()]
        if not deps:
            continue
        changed_deps = [d for d in deps if d in modified_ids]
        if not changed_deps:
            continue
        sel = selections.get(did) or {}
        action = str(sel.get("action") or "unconfirmed").strip()
        if action == "unconfirmed":
            rules = "；".join(menu_item.get("linkage_rules") or [])
            add_conflict(
                "LINKAGE_DEPENDENCY_UNCONFIRMED",
                f"上游联动项 {'、'.join(changed_deps)} 已修改，但依赖项 {did}（{menu_item.get('dimension', '')}）尚未确认是否同步调整。",
                decision_id=did,
                linked_elements=list(menu_item.get("linked_elements") or []),
                affected_beats=list(menu_item.get("linked_beats") or []),
                minimal_fix=rules or f"请核对 {did} 并显式选择同步替换、自定义或确认保留原设定。",
                blocking=False,
            )
        elif action == "keep" and not str(sel.get("note") or "").strip() and not linkage_adj:
            rules = "；".join(menu_item.get("linkage_rules") or [])
            add_conflict(
                "LINKAGE_KEEP_NEEDS_REVIEW",
                f"上游联动项 {'、'.join(changed_deps)} 已修改，而依赖项 {did} 仍选择「保留原设定」，建议检查两者是否自洽。",
                decision_id=did,
                linked_elements=list(menu_item.get("linked_elements") or []),
                affected_beats=list(menu_item.get("linked_beats") or []),
                minimal_fix=rules or f"核对 {did} 是否需同步调整，或在联动调整记录中说明保持自洽的理由。",
                blocking=False,
            )

    if replica.get("profile") == "reskin" and menu_by_id and not confirmed_any_choice and not selected_dir:
        ov = replica.get("overrides") or {}
        has_ov = any(str(ov.get(k) or "").strip() for k in ("style_override", "actor_swap", "space_swap", "prop_swap"))
        if not has_ov and not str(replica.get("note") or "").strip():
            add_conflict(
                "NO_ADAPTATION_CHOICES",
                "原创二创 / 换设定模式下尚未选择任何整体方向、逐项决策或自定义替换。",
                minimal_fix="选择一套整体改编方向，或在逐项改编菜单中确认具体保留/替换项。",
                blocking=False,
            )

    return {
        "ok": len(conflicts) == 0,
        "conflicts": conflicts,
        "warnings": warnings,
    }


def _normalize_semantic_linkage_review(raw: Any, *, config_version: str, report_version: str) -> dict[str, Any]:
    """Normalize AI's 9-dimension semantic linkage review (never fabricates creative judgments)."""
    if not isinstance(raw, dict):
        return {
            "status": "pending",
            "checked_config_version": "",
            "checked_report_version": "",
            "stale": False,
            "reviewed_by": "",
            "independent_context": False,
            "context_disclosure": "尚未执行 AI 9 项改编联动语义检查。",
            "summary": "",
            "dimensions": [],
            "conflicts": [],
            "reviewed_at": "",
        }
    dim_map = {d["id"]: d["label"] for d in LINKAGE_SEMANTIC_DIMENSIONS}
    dims: list[dict[str, Any]] = []
    for item in (raw.get("dimensions") or []):
        if not isinstance(item, dict):
            continue
        did = _clean_text(item.get("id") or item.get("dimension"), 80)
        verdict = _clean_text(item.get("verdict") or "warn", 20).lower()
        if verdict not in {"pass", "warn", "fail"}:
            verdict = "warn"
        dims.append({
            "id": did,
            "label": _clean_text(item.get("label") or dim_map.get(did) or did, 120),
            "verdict": verdict,
            "analysis": _clean_text(item.get("analysis"), 800),
            "refs": _clean_str_list(item.get("refs")),
            "minimal_fix": _clean_text(item.get("minimal_fix"), 500),
        })

    conflicts: list[dict[str, Any]] = []
    for item in (raw.get("conflicts") or []):
        if not isinstance(item, dict):
            continue
        conflicts.append({
            "decision_id": _clean_text(item.get("decision_id"), 40),
            "linked_elements": _clean_str_list(item.get("linked_elements")),
            "affected_beats": _clean_str_list(item.get("affected_beats")),
            "dimension": _clean_text(item.get("dimension"), 80),
            "issue": _clean_text(item.get("issue") or item.get("message"), 600),
            "minimal_fix": _clean_text(item.get("minimal_fix"), 600),
            "creator_acknowledged": bool(item.get("creator_acknowledged", False)),
        })

    status = _clean_text(raw.get("status"), 30).lower()
    if status not in {"pending", "reviewed", "conflicts_found", "passed"}:
        status = "conflicts_found" if conflicts else ("passed" if dims else "pending")

    checked_cfg = _clean_text(raw.get("checked_config_version") or config_version, 40)
    checked_rep = _clean_text(raw.get("checked_report_version") or report_version, 40)
    independent = bool(raw.get("independent_context", False))
    disclosure = _clean_text(raw.get("context_disclosure"), 400) or (
        "独立只读审查上下文完成。" if independent else "当前宿主未提供独立只读上下文，本次语义联动检查在同上下文中完成，请创作者重点复核。"
    )
    return {
        "status": status,
        "checked_config_version": checked_cfg,
        "checked_report_version": checked_rep,
        "stale": bool(checked_cfg and config_version and checked_cfg != config_version)
        or bool(checked_rep and report_version and checked_rep != report_version),
        "reviewed_by": _clean_text(raw.get("reviewed_by") or "dialog-agent", 80),
        "independent_context": independent,
        "context_disclosure": disclosure,
        "summary": _clean_text(raw.get("summary"), 1000),
        "dimensions": dims,
        "conflicts": conflicts,
        "reviewed_at": _clean_text(raw.get("reviewed_at")) or utcnow(),
    }


def _enrich_replica_runtime(replica: dict[str, Any], root: Path) -> dict[str, Any]:
    """Attach live report_version comparison, mechanical linkage check, and confirmation currency."""
    data = dict(replica)
    source_file = str(data.get("source_file") or "").strip()
    breakdown, _ = load_breakdown(root, source_file) if source_file else (None, "")
    current_report_ver = breakdown.get("report_version") or breakdown_report_version(breakdown) if breakdown else ""
    cfg_ver = compute_replica_config_version(data)
    data["config_version"] = cfg_ver
    data["current_report_version"] = current_report_ver
    data["is_report_stale"] = bool(
        data.get("report_version") and current_report_ver and data["report_version"] != current_report_ver
    )
    data["is_confirmed_current"] = bool(
        data.get("creator_confirmed")
        and data.get("confirmed_config_version") == cfg_ver
        and (not current_report_ver or data.get("confirmed_report_version") == current_report_ver)
    )
    mech = run_mechanical_linkage_check(data, breakdown)
    existing_lc = data.get("linkage_check") if isinstance(data.get("linkage_check"), dict) else {}
    sem = existing_lc.get("semantic_review")
    if isinstance(sem, dict) and sem.get("status") != "pending":
        sem = dict(sem)
        sem["stale"] = bool(
            (sem.get("checked_config_version") and sem["checked_config_version"] != cfg_ver)
            or (sem.get("checked_report_version") and current_report_ver and sem["checked_report_version"] != current_report_ver)
        )
    else:
        sem = _normalize_semantic_linkage_review(None, config_version=cfg_ver, report_version=current_report_ver)
    data["linkage_check"] = {
        "mechanical": mech,
        "semantic_review": sem,
    }
    return data


def _confirmed_adaptation_summary(replica: dict[str, Any]) -> dict[str, Any]:
    """Build structured, lossless adaptation summary for downstream blueprint & screenplay prompts."""
    return {
        "source_file": replica.get("source_file") or "",
        "report_version": replica.get("report_version") or "",
        "config_version": replica.get("config_version") or compute_replica_config_version(replica),
        "profile": replica.get("profile") or "faithful",
        "creator_confirmed": bool(replica.get("creator_confirmed")),
        "is_confirmed_current": bool(replica.get("is_confirmed_current", replica.get("creator_confirmed"))),
        "selected_direction_id": replica.get("selected_direction_id") or "",
        "selected_direction_title": replica.get("selected_direction_title") or "",
        "decision_selections": replica.get("decision_selections") or {},
        "retained_functions": replica.get("retained_functions") or [],
        "dropped_functions": replica.get("dropped_functions") or [],
        "linkage_adjustments": replica.get("linkage_adjustments") or [],
        "overrides": replica.get("overrides") or {},
        "note": replica.get("note") or "",
        "linkage_check": replica.get("linkage_check") or {},
    }


def build_replica_author_prompt(
    project: dict[str, Any],
    platform: dict[str, Any],
    breakdown: dict[str, Any],
    replica: dict[str, Any],
    current_script: str = "",
) -> str:
    """Build a director-grade pure-text prompt with lossless V2.1 breakdown + structured adaptation config."""
    template = _read_guide(TEMPLATE_PATH)
    playbook = _read_guide(PLAYBOOK_PATH)
    bible = _read_guide(VISUAL_BIBLE_PATH)

    profile = replica.get("profile", "faithful")
    overrides = replica.get("overrides") or {}
    dialogue_rules = DIALOGUE_RULES[overrides.get("dialogue_policy", "keep")]
    payload = {
        "片名": project.get("title", ""),
        "目标平台": platform.get("name", project.get("platform", "")),
        "画幅": platform.get("aspect_ratio", ""),
        "创作路径": profile,
        "已确认结构化改编配置": _confirmed_adaptation_summary(replica),
        "原片V2.1完整拆解情报（纯文本，严禁引用原片帧）": _sanitize_breakdown_for_prompt(breakdown),
        "已有剧本草稿（如在精修）": current_script if current_script.strip() else "",
    }

    if profile == "reskin":
        return (
            "你是院线级情感短剧编剧策划。当前为【入口 A · 换设定与原创二创】路径，必须先交付 Step 2《结构化故事蓝图》供创作者审核确认，严禁直接跳过蓝图去写完整剧本。\n"
            "核心创作铁律：\n"
            "1. 严格遵守创作者已确认的结构化改编配置（整体方向、逐项选择、自定义替换、保留/放弃的叙事功能与联动调整），绝不擅自覆盖创作者选择，也绝不做机械换皮；\n"
            "2. 迁移原片可复用的情绪驱动力、信息差、冲突递进与情绪释放机制，重塑独立自洽的人物身份、关系、欲望动机、核心物证与结局因果；\n"
            "3. 人物收敛为 1–2 位主角 + 1 位功能对手，复杂复合空间拆为各自独立的单空间设定；\n"
            f"4. 对白策略：{dialogue_rules}\n"
            "5. 【锁本阶段硬边界】此时严禁设计新片逐镜分镜、新片镜号、景别、机位、运镜、镜组归并时长、正式视觉资产或任何生图/视频提示词；\n"
            "6. 【纯文本复刻护栏】绝不引用原片画面帧或画面水印/UI 元词；\n"
            "请按剧本工坊 Step 2 蓝图 JSON 结构输出，供 `studio.py save-outline` 落盘。\n\n"
            + playbook + "\n" + bible + "\n"
            + "输入资料：\n" + json.dumps(payload, ensure_ascii=False)
        )

    return (
        "你是院线级 AI 短片总编剧兼复刻导演。请真正吃透下面原片拆解情报，撰写一部有血有肉、电影感饱满的拍摄定稿剧本（`01_script_pack.md`）。\n"
        "【原味高保真复刻（faithful 快捷路径）】吃透原片的人物气质、核心关系、场景空间、光影质感、情绪递进与台词节奏，写出一部真正有血有���、可实拍的中文复刻剧本。\n"
        "核心写作铁律（严禁机械填表/生硬照抄碎切点）：\n"
        "1. **绝不机械照搬 30 个碎切流水账**：不要写「核心角色1」「起始物理状态」这类占位空话！依据原片细节把每个角色、独立单空间与道具 S0→S1 写活；\n"
        "2. **严守锁本阶段硬边界**：锁本只锁故事与定调，锁本前严禁设计新片逐镜镜号、景别、机位、运镜、具体拍摄镜组归并时长或生成生图/视频提示词（原片 1 秒碎切如何归并为 Seedance 精干镜组留到锁本后正式制片阶段处理）；\n"
        f"3. **台词与表演**：{dialogue_rules}\n"
        "4. **纯文本复刻护栏**：绝不依赖或提及引用原片画面/视频帧，不写原片水印、字幕区或 UI 元词；\n"
        "5. **严格遵循下方全 6 章拍摄剧本模板**：必须含确切的「全片固定风格句：」与「纯灰底资产风格句：」、人物 `ACT-` 表、空间 `SPC-` 拓扑、道具 `PRP-` 表、动作化分段拍摄剧本，以及第 4 章《参考视频改编对照与确认记录》（不重复抄录四张原片拆解表）；\n"
        "6. 只输出纯 Markdown 原文，不包裹代码围栏，不生成生图/视频提示词，不声明已锁本。\n\n"
        + template + "\n" + playbook + "\n" + bible + "\n"
        + "输入资料：\n" + json.dumps(payload, ensure_ascii=False)
    )


def build_agent_replica_handoff(slug: str, project_title: str, replica: dict[str, Any]) -> str:
    profile = replica.get("profile") or "faithful"
    overrides = replica.get("overrides") or {}
    note = (replica.get("note") or "").strip()
    selected_dir = replica.get("selected_direction_id") or ""
    selected_title = replica.get("selected_direction_title") or ""
    selections = replica.get("decision_selections") or {}
    active_choices = [
        f"{did}:{sel.get('action')}{'=' + (sel.get('option_label') or sel.get('option_id') or sel.get('custom_value') or '') if sel.get('action') in {'option', 'custom'} else ''}"
        for did, sel in selections.items()
        if isinstance(sel, dict) and sel.get("action") not in {"", "unconfirmed"}
    ]

    if profile == "reskin":
        lines = [
            f"请帮剧目《{project_title}》（{slug}）按【入口 A · 换设定与原创二创】流程，基于已确认的结构化改编配置起草 Step 2《故事蓝图》（绝不跳过蓝图直接写完整剧本）：",
            f"1. 请先后台运行 `python3 studio.py replica-status {slug}` 与 `python3 studio.py workshop-status {slug}` 读取原片 V2.1 四表拆解报告（`{replica.get('source_file', '')}`）及唯一权威改编���置（配置指纹 `{replica.get('config_version', '')}`）；",
            "2. 如尚未完成 9 项改编联动语义检查（人物身份关系、欲望动机、冲突起因、核心道具功能、信息揭示与反转、情绪连贯、结局因果、AI 制片成本、独立表达），请先对照原片与创作者配置输出检查结论，必要时写入联动冲突与最小修正建议（不得擅自覆盖创作者已确认选项）；",
            "3. 严格继承创作者确认的改编方向、逐项选配、自定义替换与保留/放弃的叙事功能，完成人物收敛（1–2 主角 + 1 对手）与独立单空间拆分；",
            "4. 【锁本阶段硬边界】此时仅写故事蓝图与定调，严禁设计新片镜号、景别、机位、运镜、镜组归并时长或生成提示词；严守纯文本复刻护栏，绝不把原片帧喂给生图/视频模型；",
        ]
        if selected_dir:
            lines.append(f"5. 已选整体方向：{selected_dir} {selected_title}".strip())
        if active_choices:
            lines.append("   已选逐项决策：" + "；".join(active_choices[:12]))
        if note:
            lines.append(f"   导演补充说明：{note}")
        lines.append("   对白策略：" + DIALOGUE_RULES.get(overrides.get("dialogue_policy"), DIALOGUE_RULES["rewrite_same_beat"]))
        lines.append(
            f"6. 完成后后台执行 `python3 studio.py save-outline {slug} --json-file <蓝图JSON>` 落盘至暗房 Step 2，等待创作者审阅并显式确认蓝图后，再进入 Step 3 完整剧本。"
        )
        return "\n".join(lines)

    lines = [
        f"请帮剧目《{project_title}》（{slug}）以【原味高保真复刻（faithful 快捷路径）】模式，吃透对标原片拆解后撰写一部有血有肉的复刻剧本（绝不机械拼模板或生硬照抄碎切点）：",
        f"1. 请先后台运行 `python3 studio.py replica-status {slug}` 读取复刻要求与原片拆解文件路径（`{replica.get('source_file', '')}`）；",
        "2. 完整阅读 `reference/breakdown/` 下的四表拉片报告与逐镜细节，写出真实饱满的人物（具��外貌衣着与声线锚）、独立单空间拓扑、道具 `S0/S1` 与充满潜台词的动作化分段剧本；",
        "3. 【锁本阶段硬边界】锁本前只写故事、动作、对白、人物与定调，严禁提前设计新片镜号、景别、运镜、具体镜组归并时长或生成生图/视频提示词（镜组归并留到锁本后正式制片阶段）；",
        "4. 严格遵守【纯文本复刻护栏】：绝不把原片真实帧喂给生图或视频模型，仅在暗房做并排视觉对照；",
    ]
    if note:
        lines.append(f"5. 创作者本轮复刻微调要求：{note}")
    ov_parts = [f"{k}={v}" for k, v in overrides.items() if v and k != "dialogue_policy"]
    if ov_parts:
        lines.append(f"   补充设定：{'；'.join(ov_parts)}")
    lines.append("   新剧本的对白要求：" + DIALOGUE_RULES.get(overrides.get("dialogue_policy"), DIALOGUE_RULES["keep"]))
    lines.append(
        "6. 按 `skills/visual-storyboard-director/references/script-pack-template.md` 全 6 章写完（第 4 章仅写映射与确认记录，不抄录四张原片表），后台执行 `python3 studio.py save-script-draft "
        f"{slug} --file <剧本MD>` 跑完体检并推送到暗房 Step 3 供我审阅锁本。"
    )
    return "\n".join(lines)


def get_replica(slug: str, projects_root: Path | None = None) -> dict[str, Any] | None:
    root = project_dir(slug, projects_root)
    path = sandbox_path(root, REPLICA_FILE)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    manifest = load_manifest(slug, projects_root)
    enriched = _enrich_replica_runtime(data, root)
    enriched["handoff_prompt"] = build_agent_replica_handoff(slug, manifest["project"].get("title", slug), enriched)
    return enriched


def replica_prompt_context(root: Path) -> dict[str, Any] | None:
    """Return a sanitized, pure-text-only authoritative adaptation config & reference shot index (ZERO image paths)."""
    path = sandbox_path(root, REPLICA_FILE)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("enabled"):
        return None
    enriched = _enrich_replica_runtime(data, root)
    clean_shots = [
        {k: v for k, v in item.items() if k != "frame_file"}
        for item in (enriched.get("shot_map") or [])
        if isinstance(item, dict)
    ]
    return {
        "enabled": True,
        "pure_text_only": True,
        "organic_grouping": True,
        "source_file": enriched.get("source_file", ""),
        "report_version": enriched.get("report_version", ""),
        "current_report_version": enriched.get("current_report_version", ""),
        "is_report_stale": enriched.get("is_report_stale", False),
        "config_version": enriched.get("config_version", ""),
        "creator_confirmed": bool(enriched.get("creator_confirmed")),
        "is_confirmed_current": bool(enriched.get("is_confirmed_current")),
        "profile": enriched.get("profile", "faithful"),
        "selected_direction_id": enriched.get("selected_direction_id", ""),
        "selected_direction_title": enriched.get("selected_direction_title", ""),
        "decision_selections": enriched.get("decision_selections") or {},
        "retained_functions": enriched.get("retained_functions") or [],
        "dropped_functions": enriched.get("dropped_functions") or [],
        "linkage_adjustments": enriched.get("linkage_adjustments") or [],
        "linkage_check": enriched.get("linkage_check") or {},
        "note": enriched.get("note", ""),
        "overrides": enriched.get("overrides") or {},
        "reference_shot_count": len(clean_shots),
        "reference_shots": clean_shots,
    }


def disable_replica(root: Path) -> None:
    """Called under MANIFEST_LOCK together with the workshop route change."""
    path = sandbox_path(root, REPLICA_FILE)
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("enabled"):
            data.update(enabled=False, updated_at=utcnow())
            atomic_write_json(path, data)


def cleanup_replica_for_source(root: Path, relative_video: str) -> None:
    path = sandbox_path(root, REPLICA_FILE)
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict) and data.get("source_file") == relative_video:
        path.unlink(missing_ok=True)


def _sync_workshop_brief_from_replica(
    state: dict[str, Any],
    breakdown: dict[str, Any],
    replica: dict[str, Any],
    *,
    target_step: int,
) -> None:
    """Project authoritative adaptation config into workshop brief fields without losing structured data."""
    profile = replica.get("profile", "faithful")
    brief = state["brief"]
    brief["reference_file"] = replica.get("source_file", "")
    brief["direction_id"] = replica.get("selected_direction_id", "")
    if profile == "reskin":
        brief["mode"] = "adaptation"
        blueprint = breakdown.get("adaptation_blueprint") or {}
        directions = blueprint.get("directions") or []
        chosen_dir = next((d for d in directions if isinstance(d, dict) and d.get("id") == brief["direction_id"]), None)
        if chosen_dir:
            brief["premise"] = _clean_text(chosen_dir.get("one_line_new_story") or chosen_dir.get("premise") or brief.get("premise"), 2000)
        elif replica.get("note") and not brief.get("premise"):
            brief["premise"] = _clean_text(replica.get("note"), 2000)
        brief["keep_items"] = list(
            replica.get("retained_functions")
            or (chosen_dir.get("inherited_mechanisms") if chosen_dir else [])
            or blueprint.get("keep_skeleton")
            or brief.get("keep_items")
            or []
        )[:12]
        ov = replica.get("overrides") or {}
        brief["swap_items"] = {
            "theme": _clean_text(ov.get("style_override") or brief.get("swap_items", {}).get("theme"), 400),
            "characters": _clean_text(ov.get("actor_swap") or (chosen_dir.get("core_characters_relations") if chosen_dir else ""), 400),
            "space": _clean_text(ov.get("space_swap") or (chosen_dir.get("target_space") if chosen_dir else ""), 400),
            "prop": _clean_text(ov.get("prop_swap") or (chosen_dir.get("core_prop") if chosen_dir else ""), 400),
            "hook_idea": _clean_text((chosen_dir.get("hook_idea") if chosen_dir else "") or brief.get("swap_items", {}).get("hook_idea"), 400),
        }
    else:
        brief["mode"] = "original"
    state["step"] = target_step


def _save_replica_config(
    slug: str,
    reference_file: str,
    *,
    profile: str = "faithful",
    note: str = "",
    overrides: dict[str, Any] | None = None,
    selected_direction_id: str = "",
    decision_selections: Any = None,
    retained_functions: list[str] | None = None,
    dropped_functions: list[str] | None = None,
    linkage_adjustments: list[str] | None = None,
    confirm: bool = False,
    projects_root: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    if profile not in PROFILES:
        raise ManifestError("复刻档位仅支持 faithful（原味高保真复刻）或 reskin（换设定与原创二创）。")
    root = project_dir(slug, projects_root)
    manifest = load_manifest(slug, projects_root)
    if manifest["project"].get("script_locked"):
        raise ManifestError("剧本已锁本；如需新建复刻或二创剧目请返回大厅新建，或先在锁本前切换模式。")
    breakdown, _ = load_breakdown(root, reference_file)
    if breakdown is None:
        raise ManifestError("请先完成这部原片的结构化拉片拆解，再配置改编或复刻。")
    shot_map = _build_reference_shots(breakdown)
    if not shot_map:
        raise ManifestError("当前拆解报告缺少逐镜拉片表（shots），请先补齐或重新拆解。")

    # Preserve prior semantic review & confirmation metadata if editing existing config for same source
    existing_path = sandbox_path(root, REPLICA_FILE)
    existing: dict[str, Any] = {}
    if existing_path.is_file():
        try:
            loaded_ex = json.loads(existing_path.read_text(encoding="utf-8"))
            if isinstance(loaded_ex, dict) and loaded_ex.get("source_file") == reference_file:
                existing = loaded_ex
        except (OSError, ValueError):
            existing = {}

    report_ver = breakdown.get("report_version") or breakdown_report_version(breakdown)
    blueprint = breakdown.get("adaptation_blueprint") or {}
    directions = blueprint.get("directions") or []
    sel_dir_id = _clean_text(selected_direction_id, 60)
    chosen_dir = next((d for d in directions if isinstance(d, dict) and str(d.get("id") or "") == sel_dir_id), None)
    sel_dir_title = _clean_text((chosen_dir or {}).get("title"), 200)

    normalized_selections = _normalize_decision_selections(
        decision_selections if decision_selections is not None else existing.get("decision_selections"),
        breakdown,
    )
    retained = _clean_str_list(retained_functions if retained_functions is not None else existing.get("retained_functions"))
    dropped = _clean_str_list(dropped_functions if dropped_functions is not None else existing.get("dropped_functions"))
    linkages = _clean_str_list(linkage_adjustments if linkage_adjustments is not None else existing.get("linkage_adjustments"))

    replica: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "enabled": True,
        "pure_text_only": True,
        "organic_grouping": True,
        "source_file": reference_file,
        "report_version": report_ver,
        "profile": profile,
        "selected_direction_id": sel_dir_id,
        "selected_direction_title": sel_dir_title,
        "decision_selections": normalized_selections,
        "retained_functions": retained,
        "dropped_functions": dropped,
        "linkage_adjustments": linkages,
        "note": _clean_text(note, 2000),
        "overrides": _normalize_overrides(overrides),
        "shot_map": shot_map,
        "creator_confirmed": False,
        "confirmed_at": "",
        "confirmed_config_version": "",
        "confirmed_report_version": "",
        "linkage_check": existing.get("linkage_check") if isinstance(existing.get("linkage_check"), dict) else {},
        "updated_at": utcnow(),
    }
    cfg_ver = compute_replica_config_version(replica)
    replica["config_version"] = cfg_ver

    mech = run_mechanical_linkage_check(replica, breakdown)
    if confirm:
        if not mech["ok"]:
            msgs = "；".join(c["message"] for c in mech["conflicts"])
            raise ManifestError(f"改编配置存在未解决的硬性冲突，无法确认：{msgs}")
        replica["creator_confirmed"] = True
        replica["confirmed_at"] = utcnow()
        replica["confirmed_config_version"] = cfg_ver
        replica["confirmed_report_version"] = report_ver
    elif existing.get("creator_confirmed") and existing.get("confirmed_config_version") == cfg_ver and existing.get("confirmed_report_version") == report_ver:
        # Non-substantive re-save preserves existing explicit confirmation
        replica["creator_confirmed"] = True
        replica["confirmed_at"] = _clean_text(existing.get("confirmed_at"), 60)
        replica["confirmed_config_version"] = cfg_ver
        replica["confirmed_report_version"] = report_ver

    enriched = _enrich_replica_runtime(replica, root)
    atomic_write_json(existing_path, enriched)
    enriched["handoff_prompt"] = build_agent_replica_handoff(slug, manifest["project"].get("title", slug), enriched)
    return manifest, breakdown, enriched


def create_replica(
    slug: str,
    reference_file: str,
    *,
    profile: str = "faithful",
    note: str = "",
    overrides: dict[str, Any] | None = None,
    selected_direction_id: str = "",
    decision_selections: Any = None,
    retained_functions: list[str] | None = None,
    dropped_functions: list[str] | None = None,
    linkage_adjustments: list[str] | None = None,
    confirm: bool = False,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Persist the director's structured adaptation/replica config without dumping robotic template text."""
    with MANIFEST_LOCK:
        _, breakdown, replica = _save_replica_config(
            slug,
            reference_file,
            profile=profile,
            note=note,
            overrides=overrides,
            selected_direction_id=selected_direction_id,
            decision_selections=decision_selections,
            retained_functions=retained_functions,
            dropped_functions=dropped_functions,
            linkage_adjustments=linkage_adjustments,
            confirm=confirm,
            projects_root=projects_root,
        )
    return {
        "status": "confirmed" if replica.get("creator_confirmed") else "configured",
        "replica": replica,
        "breakdown_summary": {
            "one_liner": (breakdown.get("core_diagnosis") or {}).get("one_liner", ""),
            "report_version": replica.get("report_version", ""),
            "beat_count": len(breakdown.get("beats") or []),
            "shot_count": len(replica["shot_map"]),
        },
        "handoff_prompt": replica["handoff_prompt"],
        "message": "改编配置已确认。" if replica.get("creator_confirmed") else "配置已保存（尚未显式确认），可继续微调或确认后推进。",
    }


def save_linkage_review(
    slug: str,
    review_data: dict[str, Any],
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Persist AI's 9-dimension semantic linkage review without overwriting creator's confirmed choices."""
    if not isinstance(review_data, dict):
        raise ManifestError("联动语义检查结果必须是结构化 JSON 对象。")
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        path = sandbox_path(root, REPLICA_FILE)
        if not path.is_file():
            raise ManifestError("当前剧目尚未保存改编配置，无法写入联动检查结果。")
        data = json.loads(path.read_text(encoding="utf-8"))
        cfg_ver = compute_replica_config_version(data)
        breakdown, _ = load_breakdown(root, str(data.get("source_file") or ""))
        rep_ver = (breakdown.get("report_version") or breakdown_report_version(breakdown)) if breakdown else str(data.get("report_version") or "")
        sem = _normalize_semantic_linkage_review(review_data, config_version=cfg_ver, report_version=rep_ver)
        lc = data.get("linkage_check") if isinstance(data.get("linkage_check"), dict) else {}
        lc["semantic_review"] = sem
        data["linkage_check"] = lc
        data["updated_at"] = utcnow()
        enriched = _enrich_replica_runtime(data, root)
        atomic_write_json(path, enriched)
        enriched["handoff_prompt"] = build_agent_replica_handoff(slug, manifest["project"].get("title", slug), enriched)
        return {
            "status": "reviewed",
            "replica": enriched,
            "semantic_review": enriched["linkage_check"]["semantic_review"],
            "message": "已保存 9 项改编联动语义检查记录（未修改创作者已选配置）。",
        }


def replica_action(payload: dict[str, Any], projects_root: Path | None = None, registry_root: Path | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ManifestError("原片复刻/改编请求无效。")
    slug = payload.get("project")
    action = payload.get("action")
    if not isinstance(slug, str) or not slug.strip():
        raise ManifestError("请选择剧目。")
    root = project_dir(slug, projects_root)

    if action == "disable":
        with MANIFEST_LOCK:
            manifest = load_manifest(slug, projects_root)
            disable_replica(root)
            state = _read_state(root, manifest, _read_script(root))
            if (state.get("active_job") or {}).get("source") == "replica":
                state["active_job"] = None
                _save_state(root, state)
        return {"status": "disabled", "replica": get_replica(slug, projects_root), "message": "已退出原片复刻/改编模式，恢复自由共创。"}

    if action == "save_linkage_review":
        review_payload = payload.get("review") if isinstance(payload.get("review"), dict) else payload
        return save_linkage_review(slug, review_payload, projects_root=projects_root)

    if action == "apply_direction":
        with MANIFEST_LOCK:
            existing = get_replica(slug, projects_root) or {}
            ref_file = str(payload.get("reference") or existing.get("source_file") or "").strip()
            direction_id = str(payload.get("direction_id") or "").strip()
            breakdown, _ = load_breakdown(root, ref_file)
            if breakdown is None:
                raise ManifestError("请先完成原片结构化拆解。")
            applied = apply_direction_to_selections(
                breakdown,
                direction_id,
                payload.get("decision_selections") if isinstance(payload.get("decision_selections"), dict) else existing.get("decision_selections"),
                overwrite_custom=bool(payload.get("overwrite_custom", False)),
            )
            return {
                "status": "applied",
                "direction": applied["direction"],
                "decision_selections": applied["decision_selections"],
                "preserved_custom_ids": applied["preserved_custom_ids"],
            }

    if action in {"save_config", "confirm"}:
        with MANIFEST_LOCK:
            existing = get_replica(slug, projects_root) or {}
            ref_file = str(payload.get("reference") or existing.get("source_file") or "").strip()
            profile = str(payload.get("profile") or existing.get("profile") or "faithful").strip()
            note = str(payload["note"]) if "note" in payload else str(existing.get("note") or "")
            overrides = payload.get("overrides") if isinstance(payload.get("overrides"), dict) else existing.get("overrides")
            sel_dir = str(payload["selected_direction_id"]) if "selected_direction_id" in payload else str(existing.get("selected_direction_id") or "")
            selections = payload["decision_selections"] if "decision_selections" in payload else existing.get("decision_selections")
            retained = payload["retained_functions"] if "retained_functions" in payload else existing.get("retained_functions")
            dropped = payload["dropped_functions"] if "dropped_functions" in payload else existing.get("dropped_functions")
            linkages = payload["linkage_adjustments"] if "linkage_adjustments" in payload else existing.get("linkage_adjustments")
            want_confirm = True if action == "confirm" else bool(payload.get("confirm", False))
            manifest, breakdown, replica = _save_replica_config(
                slug,
                ref_file,
                profile=profile,
                note=note,
                overrides=overrides,
                selected_direction_id=sel_dir,
                decision_selections=selections,
                retained_functions=retained,
                dropped_functions=dropped,
                linkage_adjustments=linkages,
                confirm=want_confirm,
                projects_root=projects_root,
            )
            if want_confirm and profile == "reskin":
                current = _read_script(root)
                state = _read_state(root, manifest, current)
                _sync_workshop_brief_from_replica(state, breakdown, replica, target_step=2)
                _save_state(root, state)
            return {
                "status": "confirmed" if replica.get("creator_confirmed") else "configured",
                "replica": replica,
                "next_step": 2 if (want_confirm and profile == "reskin") else None,
                "handoff_prompt": replica["handoff_prompt"],
                "message": (
                    "改编配置已确认并进入 Step 2 故事蓝图，请先审核蓝图再生成剧本。"
                    if (want_confirm and profile == "reskin")
                    else ("复刻配置已确认。" if replica.get("creator_confirmed") else "配置已保存（待确认）。")
                ),
            }

    if action in {"generate", "create", "polish"}:
        with MANIFEST_LOCK:
            existing = get_replica(slug, projects_root) or {}
            ref_file = str(payload.get("reference") or existing.get("source_file") or "").strip()
            profile = str(payload.get("profile") or existing.get("profile") or "faithful").strip()
            note = str(payload["note"]) if "note" in payload else str(payload.get("feedback") or existing.get("note") or "")
            overrides = payload.get("overrides") if isinstance(payload.get("overrides"), dict) else existing.get("overrides")
            sel_dir = str(payload["selected_direction_id"]) if "selected_direction_id" in payload else str(existing.get("selected_direction_id") or "")
            selections = payload["decision_selections"] if "decision_selections" in payload else existing.get("decision_selections")
            retained = payload["retained_functions"] if "retained_functions" in payload else existing.get("retained_functions")
            dropped = payload["dropped_functions"] if "dropped_functions" in payload else existing.get("dropped_functions")
            linkages = payload["linkage_adjustments"] if "linkage_adjustments" in payload else existing.get("linkage_adjustments")

            # For reskin/adaptation, require explicit confirmation (either passed now via confirm=True or already confirmed on current config).
            explicit_confirm = bool(payload.get("confirm", False))
            if profile == "reskin" and not explicit_confirm and not existing.get("is_confirmed_current"):
                raise ManifestError("换设定与原创二创必须先由创作者显式确认改编配置，再进入 Step 2 故事蓝图。")

            manifest, breakdown, replica = _save_replica_config(
                slug,
                ref_file,
                profile=profile,
                note=note,
                overrides=overrides,
                selected_direction_id=sel_dir,
                decision_selections=selections,
                retained_functions=retained,
                dropped_functions=dropped,
                linkage_adjustments=linkages,
                confirm=explicit_confirm or bool(existing.get("is_confirmed_current")) or (profile == "faithful"),
                projects_root=projects_root,
            )
            current = _read_script(root)
            state = _read_state(root, manifest, current)
            # CRITICAL ROUTE SPLIT:
            # - faithful: fast-track directly to Step 3 screenplay
            # - reskin / adaptation: MUST route to Step 2 story blueprint (never bypass to Step 3!)
            target_step = 3 if profile == "faithful" else 2
            _sync_workshop_brief_from_replica(state, breakdown, replica, target_step=target_step)
            _save_state(root, state)
            return {
                "status": "handoff",
                "needs_agent_handoff": True,
                "next_step": target_step,
                "replica": replica,
                "handoff_prompt": replica["handoff_prompt"],
                "message": (
                    "改编配置已确认并切入 Step 2 故事蓝图。请先由 AI 助手起草并经你确认故事蓝图后，再生成完整剧本。"
                    if profile == "reskin"
                    else "原味复刻要求已保存。复制指令贴给当前对话里的 AI 助手，剧本写好后会自动同步。"
                ),
            }

    raise ManifestError("不支持的原片复刻/改编操作。")
