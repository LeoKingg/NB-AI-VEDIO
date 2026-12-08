from __future__ import annotations

from typing import Any
from .storage import utcnow
from .reference_breakdown import breakdown_report_version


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


def clean_adaptation_text(value: Any, limit: int = 2000) -> str:
    return str(value or "").strip()[:limit]


def clean_str_list(value: Any, limit: int = 40) -> list[str]:
    if isinstance(value, list):
        out = [str(v).strip() for v in value if str(v or "").strip()]
        return out[:limit]
    if isinstance(value, str) and value.strip():
        return [part.strip(" -•\t") for part in value.splitlines() if part.strip(" -•\t")][:limit]
    return []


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

    core_diag = breakdown.get("core_diagnosis") if isinstance(breakdown.get("core_diagnosis"), dict) else {}
    ev_cov = core_diag.get("evidence_coverage") if isinstance(core_diag.get("evidence_coverage"), dict) else {}
    if ev_cov.get("missing_affects_core_plot"):
        if not (ev_cov.get("creator_fact_confirmed") and str(ev_cov.get("creator_supplement_note") or "").strip()):
            add_conflict(
                "CORE_EVIDENCE_MISSING",
                "原片存在影响核心剧情、动机或反转的证据缺失，须先补齐素材或由创作者人工补充并确认核心事实后再确认改编配置。",
                minimal_fix="补充原片音画素材，或在拆解工作台填写补充事实说明并显式确认核心事实。",
                blocking=True,
            )
    if ev_cov.get("has_unresolved_plot_conflict"):
        note_text = str(ev_cov.get("unresolved_conflict_note") or "").strip()
        add_conflict(
            "UNRESOLVED_PLOT_CONFLICT",
            "原片拆解存在未解决的核心剧情冲突，无法确认改编配置。" + (f"（{note_text}）" if note_text else ""),
            minimal_fix="核对原片关键镜头并解决拆解中的剧情矛盾冲突后再确认。",
            blocking=True,
        )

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


def normalize_semantic_linkage_review(raw: Any, *, config_version: str, report_version: str) -> dict[str, Any]:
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
        did = clean_adaptation_text(item.get("id") or item.get("dimension"), 80)
        verdict = clean_adaptation_text(item.get("verdict") or "warn", 20).lower()
        if verdict not in {"pass", "warn", "fail"}:
            verdict = "warn"
        dims.append({
            "id": did,
            "label": clean_adaptation_text(item.get("label") or dim_map.get(did) or did, 120),
            "verdict": verdict,
            "analysis": clean_adaptation_text(item.get("analysis"), 800),
            "refs": clean_str_list(item.get("refs")),
            "minimal_fix": clean_adaptation_text(item.get("minimal_fix"), 500),
        })

    conflicts: list[dict[str, Any]] = []
    for item in (raw.get("conflicts") or []):
        if not isinstance(item, dict):
            continue
        conflicts.append({
            "decision_id": clean_adaptation_text(item.get("decision_id"), 40),
            "linked_elements": clean_str_list(item.get("linked_elements")),
            "affected_beats": clean_str_list(item.get("affected_beats")),
            "dimension": clean_adaptation_text(item.get("dimension"), 80),
            "issue": clean_adaptation_text(item.get("issue") or item.get("message"), 600),
            "minimal_fix": clean_adaptation_text(item.get("minimal_fix"), 600),
            "creator_acknowledged": bool(item.get("creator_acknowledged", False)),
        })

    status = clean_adaptation_text(raw.get("status"), 30).lower()
    if status not in {"pending", "reviewed", "conflicts_found", "passed"}:
        status = "conflicts_found" if conflicts else ("passed" if dims else "pending")

    checked_cfg = clean_adaptation_text(raw.get("checked_config_version") or config_version, 40)
    checked_rep = clean_adaptation_text(raw.get("checked_report_version") or report_version, 40)
    independent = bool(raw.get("independent_context", False))
    disclosure = clean_adaptation_text(raw.get("context_disclosure"), 400) or (
        "独立只读审查上下文完成。" if independent else "当前宿主未提供独立只读上下文，本次语义联动检查在同上下文中完成，请创作者重点复核。"
    )
    return {
        "status": status,
        "checked_config_version": checked_cfg,
        "checked_report_version": checked_rep,
        "stale": bool(checked_cfg and config_version and checked_cfg != config_version)
        or bool(checked_rep and report_version and checked_rep != report_version),
        "reviewed_by": clean_adaptation_text(raw.get("reviewed_by") or "dialog-agent", 80),
        "independent_context": independent,
        "context_disclosure": disclosure,
        "summary": clean_adaptation_text(raw.get("summary"), 1000),
        "dimensions": dims,
        "conflicts": conflicts,
        "reviewed_at": clean_adaptation_text(raw.get("reviewed_at")) or utcnow(),
    }
