from __future__ import annotations

from typing import Any
from .fields import (
    MECHANICAL_CHECK_DISCLAIMER,
    REVIEW_STATUS_LABELS,
    is_legacy_breakdown,
    normalize_review_status,
    parse_time_range,
    text_value,
)


def audit_breakdown(
    data: dict[str, Any],
    *,
    evidence: dict[str, Any] | None = None,
    raw_shot_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Run deterministic structural and evidence integrity checks (never replaces real video comprehension)."""
    structural_issues: list[dict[str, Any]] = []
    evidence_issues: list[dict[str, Any]] = []

    def add_struct(code: str, target: str, message: str, severity: str = "error") -> None:
        structural_issues.append({"code": code, "severity": severity, "target": target, "message": message})

    def add_ev(code: str, target: str, message: str, severity: str = "warning") -> None:
        evidence_issues.append({"code": code, "severity": severity, "target": target, "message": message})

    core = data.get("core_diagnosis") if isinstance(data.get("core_diagnosis"), dict) else {}
    beats = data.get("beats") if isinstance(data.get("beats"), list) else []
    shots = data.get("shots") if isinstance(data.get("shots"), list) else []
    dna = data.get("visual_dna_and_subtraction") if isinstance(data.get("visual_dna_and_subtraction"), dict) else {}
    elements = dna.get("story_elements") if isinstance(dna.get("story_elements"), list) else []
    adapt = data.get("adaptation_blueprint") if isinstance(data.get("adaptation_blueprint"), dict) else {}
    directions = adapt.get("directions") if isinstance(adapt.get("directions"), list) else []
    menu = adapt.get("decision_menu") if isinstance(adapt.get("decision_menu"), list) else []

    if not text_value(core.get("one_liner")):
        add_struct("MISSING_ONE_LINER", "core_diagnosis", "缺少必填字段「一句话故事核（one_liner）」。")

    # 1. Duplicate ID checks
    def check_duplicates(ids: list[str], code: str, label: str) -> set[str]:
        seen: set[str] = set()
        dups: list[str] = []
        for item_id in ids:
            if not item_id:
                continue
            if item_id in seen and item_id not in dups:
                dups.append(item_id)
            seen.add(item_id)
        for dup in dups:
            add_struct(code, dup, f"存在重复的{label}编号：{dup}。")
        return seen

    incoming_shot_ids = raw_shot_ids if raw_shot_ids is not None else [text_value(s.get("shot_id")) for s in shots if isinstance(s, dict)]
    check_duplicates(incoming_shot_ids, "DUPLICATE_SHOT_ID", "镜头")
    valid_shot_ids = {text_value(s.get("shot_id")) for s in shots if isinstance(s, dict) and text_value(s.get("shot_id"))}
    valid_beat_ids = check_duplicates([text_value(b.get("beat_id")) for b in beats if isinstance(b, dict)], "DUPLICATE_BEAT_ID", "节拍")
    valid_element_ids = check_duplicates([text_value(e.get("element_id")) for e in elements if isinstance(e, dict)], "DUPLICATE_ELEMENT_ID", "故事要素")
    check_duplicates([text_value(d.get("id")) for d in directions if isinstance(d, dict)], "DUPLICATE_DIRECTION_ID", "改编方向")
    valid_decision_ids = check_duplicates([text_value(m.get("decision_id")) for m in menu if isinstance(m, dict)], "DUPLICATE_DECISION_ID", "改编决策")

    # 2. Time interval checks (shots & beats)
    for shot in shots:
        if not isinstance(shot, dict):
            continue
        sid = text_value(shot.get("shot_id")) or "unknown"
        start = shot.get("start_sec")
        end = shot.get("end_sec")
        dur = shot.get("duration_sec")
        try:
            start_f = float(start)
            end_f = float(end)
            dur_f = float(dur)
            if start_f < 0 or end_f < start_f or dur_f < 0:
                add_struct("INVALID_SHOT_TIME", sid, f"镜头 {sid} 的时间区间或时长不合法（{start_f}s–{end_f}s，时长 {dur_f}s）。")
        except (TypeError, ValueError):
            add_struct("INVALID_SHOT_TIME", sid, f"镜头 {sid} 的时间码格式无效。")

    for beat in beats:
        if not isinstance(beat, dict):
            continue
        bid = text_value(beat.get("beat_id")) or "unknown"
        tr = text_value(beat.get("time_range"))
        _, _, ok_tr = parse_time_range(tr)
        if not ok_tr:
            add_struct("INVALID_TIME_RANGE", bid, f"节拍 {bid} 的时间区间不合法：「{tr}」。")
        for ref_sid in beat.get("shot_ids") or []:
            if valid_shot_ids and ref_sid not in valid_shot_ids:
                add_struct("INVALID_SHOT_REF", bid, f"节拍 {bid} 引用了不存在的原片镜号：{ref_sid}。")

    # 3. Story element reference checks
    for elem in elements:
        if not isinstance(elem, dict):
            continue
        eid = text_value(elem.get("element_id")) or "unknown"
        if not text_value(elem.get("name")):
            add_struct("MISSING_ELEMENT_NAME", eid, f"故事要素 {eid} 缺少名称。")
        for ref_sid in elem.get("evidence_shots") or []:
            if valid_shot_ids and ref_sid not in valid_shot_ids:
                add_struct("INVALID_SHOT_REF", eid, f"故事要素 {eid} 引用了不存在的证据镜号：{ref_sid}。")

    # 4. Adaptation decision menu reference checks
    for item in menu:
        if not isinstance(item, dict):
            continue
        did = text_value(item.get("decision_id")) or "unknown"
        for ref_eid in item.get("linked_elements") or []:
            if valid_element_ids and ref_eid not in valid_element_ids:
                add_struct("INVALID_ELEMENT_REF", did, f"改编决策 {did} 引用了不存在的故事要素：{ref_eid}。")
        for ref_bid in item.get("linked_beats") or []:
            if valid_beat_ids and ref_bid not in valid_beat_ids:
                add_struct("INVALID_BEAT_REF", did, f"改编决策 {did} 引用了不存在的节拍编号：{ref_bid}。")
        for dep_id in item.get("depends_on") or []:
            if dep_id == did or (valid_decision_ids and dep_id not in valid_decision_ids):
                add_struct("INVALID_DECISION_DEP", did, f"改编决策 {did} 的联动依赖编号无效：{dep_id}。")
        opts = item.get("options") if isinstance(item.get("options"), list) else []
        rec = text_value(item.get("ai_recommended_option"))
        if rec and opts:
            valid_opt_tokens = {
                tok
                for opt in opts
                if isinstance(opt, dict)
                for tok in (text_value(opt.get("option_id")), text_value(opt.get("label")))
                if tok
            }
            if rec not in valid_opt_tokens:
                add_struct("INVALID_OPTION_REF", did, f"改编决策 {did} 的 AI 推荐项「{rec}」不在候选选项列表中。")

    # 5. Trusted shot evidence package coverage check
    ev = evidence or {}
    ev_shots = [s for s in (ev.get("shots") or []) if isinstance(s, dict) and text_value(s.get("shot_id"))]
    evidence_coverage_stats: dict[str, Any] | None = None
    if ev_shots:
        ev_ids = [text_value(s.get("shot_id")) for s in ev_shots]
        ev_set = set(ev_ids)
        raw_set = set(incoming_shot_ids)
        missing = [sid for sid in ev_ids if sid not in raw_set]
        extra = [sid for sid in incoming_shot_ids if sid and sid not in ev_set]
        evidence_coverage_stats = {
            "trusted_shot_count": len(ev_ids),
            "matched_shot_count": len(ev_ids) - len(missing),
            "missing_shot_ids": missing,
            "extra_shot_ids": extra,
        }
        if missing:
            add_ev(
                "EVIDENCE_SHOT_MISSING",
                "shots",
                f"相对可信镜头证据包缺少 {len(missing)} 个镜头的分析记录：{'、'.join(missing[:10])}。",
                severity="warning",
            )
        if extra:
            add_struct(
                "EVIDENCE_SHOT_EXTRA",
                "shots",
                f"拆解中出现了可信镜头证据包中不存在的镜号：{'、'.join(extra[:10])}。",
                severity="warning",
            )

    # 6. Evidence coverage & honest degradation checks
    cov = core.get("evidence_coverage") if isinstance(core.get("evidence_coverage"), dict) else {}
    legacy = is_legacy_breakdown(data)
    if legacy:
        add_ev("LEGACY_V20_FIELDS_MISSING", "schema", "当前为 V2.0 历史拆解报告，V2.1 新增字段已标记为「旧版报告未拆解」。", severity="info")
    if cov.get("missing_affects_core_plot"):
        sup_note = text_value(cov.get("creator_supplement_note"))
        if cov.get("creator_fact_confirmed") and sup_note:
            add_ev(
                "CORE_EVIDENCE_CONFIRMED_BY_CREATOR",
                "core_diagnosis",
                f"原片原始证据存在核心缺失，已由创作者人工补充并确认核心事实，可在明确限制下继续创作。（补充说明：{sup_note}）",
                severity="info",
            )
        else:
            if cov.get("creator_fact_confirmation_invalidated"):
                add_ev(
                    "CORE_EVIDENCE_CONFIRMATION_STALE",
                    "core_diagnosis",
                    "核心剧情或证据事实已发生实质变更，先前的人工事实确认已失效，请创作者重新核对确认。",
                    severity="error",
                )
            add_ev("CORE_EVIDENCE_MISSING", "core_diagnosis", "缺失的证据影响核心剧情、人物动机或反转理解，请补充素材或由创作者人工补充并显式确认事实。", severity="error")
    if cov.get("has_unresolved_plot_conflict"):
        note = text_value(cov.get("unresolved_conflict_note"))
        add_ev(
            "UNRESOLVED_PLOT_CONFLICT",
            "core_diagnosis",
            "存在重大未解决剧情冲突，当前拆解不得标记为完整可靠。" + (f"（{note}）" if note else ""),
            severity="error",
        )
    if cov.get("audio_listened") == "no" and text_value(data.get("transcript_source") or "none") == "none":
        for shot in shots:
            if isinstance(shot, dict) and text_value(shot.get("sound_evidence_source")) == "实际听辨":
                add_ev(
                    "SOUND_EVIDENCE_CONTRADICTION",
                    text_value(shot.get("shot_id")) or "shots",
                    f"全片声明未听辨声音，但镜头 {shot.get('shot_id')} 的声音来源标为「实际听辨」，请核对。",
                    severity="error",
                )
        add_ev(
            "NON_CORE_AUDIO_UNCONFIRMED",
            "evidence_coverage",
            "未实际听辨原片声音且无字幕/逐字稿，声音相关字段保持「未确认」诚实降级。",
            severity="info",
        )
    elif cov.get("unconfirmed_items"):
        add_ev(
            "NON_CORE_EVIDENCE_UNCONFIRMED",
            "evidence_coverage",
            "以下非核心项尚未确认：" + "；".join(cov["unconfirmed_items"][:6]),
            severity="info",
        )

    has_blocking_evidence = any(i["severity"] == "error" for i in evidence_issues)
    requested_status = normalize_review_status(data.get("review_status"), "ready_for_review")
    if has_blocking_evidence:
        completeness_level = "needs_evidence"
    elif requested_status == "confirmed":
        completeness_level = "confirmed"
    elif requested_status == "pending":
        completeness_level = "pending"
    elif requested_status == "needs_evidence":
        completeness_level = "needs_evidence"
    else:
        completeness_level = "ready_for_review"

    structural_errors = [i for i in structural_issues if i["severity"] == "error"]
    evidence_errors = [i for i in evidence_issues if i["severity"] == "error"]
    structural_valid = len(structural_errors) == 0
    evidence_complete = len(evidence_errors) == 0 and not any(i["code"] == "EVIDENCE_SHOT_MISSING" for i in evidence_issues)

    summary_parts = [
        f"状态：{REVIEW_STATUS_LABELS[completeness_level]}",
        f"结构校验：{'通过' if structural_valid else f'{len(structural_errors)} 项异常'}",
        f"证据校验：{'核心完整' if not evidence_errors else f'{len(evidence_errors)} 项关键缺失/冲突'}",
    ]
    return {
        "structural_valid": structural_valid,
        "evidence_complete": evidence_complete,
        "completeness_level": completeness_level,
        "completeness_label": REVIEW_STATUS_LABELS[completeness_level],
        "structural_issues": structural_issues,
        "evidence_issues": evidence_issues,
        "evidence_coverage_stats": evidence_coverage_stats,
        "summary": " · ".join(summary_parts),
        "mechanical_check_disclaimer": MECHANICAL_CHECK_DISCLAIMER,
    }
