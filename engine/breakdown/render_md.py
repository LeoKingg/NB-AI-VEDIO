from __future__ import annotations

from pathlib import Path
from typing import Any
from .audit import audit_breakdown
from .fields import (
    ADAPTATION_ATTRIBUTE_TYPES,
    COVERAGE_STATE_LABELS,
    DEFAULT_INFERENCE_DISCLAIMER,
    LEGACY_UNANALYZED_MARK,
    REVIEW_STATUS_LABELS,
    UNCONFIRMED_MARK,
    breakdown_report_version,
    is_legacy_breakdown,
    number_value,
    text_value,
)


def _esc_cell(text: Any) -> str:
    return text_value(text).replace("|", "\\|").replace("\n", "<br>")


def _val_or_fallback(value: Any, legacy: bool, default: str = UNCONFIRMED_MARK) -> str:
    text = text_value(value)
    if text:
        return text
    return LEGACY_UNANALYZED_MARK if legacy else default


def _format_kv(items: list[tuple[str, str]]) -> str:
    return "；".join(f"{k}：{v}" for k, v in items if v)


def render_breakdown_markdown(data: dict[str, Any]) -> str:
    """Render the 5-module breakdown JSON into the 4 fixed creator-readable core tables."""
    legacy = is_legacy_breakdown(data)
    core = data.get("core_diagnosis") or {}
    cov = core.get("evidence_coverage") if isinstance(core.get("evidence_coverage"), dict) else {}
    beats = data.get("beats") or []
    shots = data.get("shots") or []
    dna = data.get("visual_dna_and_subtraction") or {}
    stats = dna.get("editing_stats") or {}
    elements = dna.get("story_elements") or []
    adapt = data.get("adaptation_blueprint") or {}
    directions = adapt.get("directions") or []
    menu = adapt.get("decision_menu") or []
    validation = data.get("validation") if isinstance(data.get("validation"), dict) else audit_breakdown(data)
    status_label = data.get("review_status_label") or validation.get("completeness_label") or REVIEW_STATUS_LABELS["ready_for_review"]
    report_ver = data.get("report_version") or breakdown_report_version(data)

    lines = [
        f"# 原片深度拆解与改编决策报告 · {Path(str(data.get('source_file') or 'reference')).name}",
        "",
        f"> 协议版本：`V{data.get('schema_version') or '2.0'}` · 报告版本：`{report_ver}` · 拆解状态：`{status_label}` · "
        f"生成模型：`{data.get('model') or '手动/对话Agent'}` · 语音/字幕来源：`{data.get('transcript_source') or 'none'}` · "
        f"更新时间：`{str(data.get('updated_at') or '')[:19]}`",
    ]
    if legacy:
        lines.append("> 兼容提示：当前报告由 V2.0 旧版生成，V2.1 新增字段标记为「旧版报告未拆解」，未自动编造任何内容。")

    # ==================== 表1｜爆款机制与剧情节拍表 ====================
    lines.extend([
        "",
        "## 表1｜爆款机制与剧情节拍表",
        "",
        "### A. 全片诊断卡",
        f"- **一句话故事核**：{_val_or_fallback(core.get('one_liner'), legacy)}",
        f"- **主角核心欲望及阻碍**：{_val_or_fallback(core.get('protagonist_desire_obstacle'), legacy)}",
        f"- **目标受众推测及判断依据（分析推断）**：{_val_or_fallback(core.get('target_audience_inference'), legacy)}",
        f"- **核心情感痛点**：{_val_or_fallback(core.get('core_pain_point'), legacy)}",
        f"- **全片情绪主线**：{_val_or_fallback(core.get('emotion_arc'), legacy)}",
        f"- **核心冲突及叙事机制**：{_val_or_fallback(core.get('core_conflict_mechanism'), legacy)}",
        f"- **黄金 3 秒钩子**：{_val_or_fallback(core.get('hook_3s'), legacy)}",
        f"- **高潮与情绪释放机制**：{_val_or_fallback(core.get('climax_release_mechanism'), legacy)}",
        f"- **结尾收束或悬念机制**：{_val_or_fallback(core.get('ending_hook'), legacy)}",
        f"- **整体视听风格**：{_val_or_fallback(core.get('overall_av_style') or dna.get('lighting_and_color'), legacy)}",
    ])
    twists = core.get("twist_points") or []
    if twists:
        lines.append("- **关键反转及信息增量**：" + "；".join(twists))
    else:
        lines.append(f"- **关键反转及信息增量**：{LEGACY_UNANALYZED_MARK if legacy else UNCONFIRMED_MARK}")

    if cov:
        unconfirmed_text = "、".join(cov.get("unconfirmed_items") or []) or "无"
        if cov.get("missing_affects_core_plot") and cov.get("creator_fact_confirmed"):
            core_impact = "是（已由创作者人工补充并确认核心事实）"
        elif cov.get("missing_affects_core_plot"):
            core_impact = "是（须补充证据或人工确认）"
        else:
            core_impact = "否"
        conflict_text = "是（存在未解决剧情冲突）" if cov.get("has_unresolved_plot_conflict") else "否"
        lines.extend([
            f"- **原片证据覆盖与拆解完整性（{status_label}）**："
            f"完整画面={COVERAGE_STATE_LABELS.get(cov.get('full_video_read', 'unconfirmed'), UNCONFIRMED_MARK)}；"
            f"完整时间轴={COVERAGE_STATE_LABELS.get(cov.get('full_timeline_confirmed', 'unconfirmed'), UNCONFIRMED_MARK)}；"
            f"完整切点={COVERAGE_STATE_LABELS.get(cov.get('full_shot_cuts_confirmed', 'unconfirmed'), UNCONFIRMED_MARK)}；"
            f"实际听辨声音={COVERAGE_STATE_LABELS.get(cov.get('audio_listened', 'unconfirmed'), UNCONFIRMED_MARK)}；"
            f"字幕/逐字稿={COVERAGE_STATE_LABELS.get(cov.get('subtitle_or_transcript_available', 'unconfirmed'), UNCONFIRMED_MARK)}；"
            f"尚未确认项={unconfirmed_text}；"
            f"缺失影响核心剧情={core_impact}；"
            f"重大未解决冲突={conflict_text}",
            f"- **证据边界说明**：{_val_or_fallback(core.get('evidence_boundary'), legacy)}",
            f"- **分析推断边界声明**：{cov.get('inference_disclaimer') or DEFAULT_INFERENCE_DISCLAIMER}",
        ])
        if cov.get("creator_supplement_note"):
            lines.append(f"- **创作者人工补充事实**：{cov.get('creator_supplement_note')}")
    else:
        lines.append(f"- **原���证据覆盖与拆解完整性**：{LEGACY_UNANALYZED_MARK if legacy else UNCONFIRMED_MARK}（{_val_or_fallback(core.get('evidence_boundary'), legacy)}）")

    lines.extend(["", "### B. 剧情节拍表"])
    if beats:
        lines.extend([
            "| 节拍编号 / 时间区间 / 关联原片镜号 | 剧情事件与信息增量 | 人物情绪 / 观众认知与情绪 | 留存机制与节奏 | 应继承的叙事功能 |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ])
        for beat in beats:
            shot_ref = "、".join(beat.get("shot_ids") or []) or UNCONFIRMED_MARK
            col1 = f"{text_value(beat.get('beat_id'))}（{text_value(beat.get('phase'), '推进')}） / {_val_or_fallback(beat.get('time_range'), legacy)} / {shot_ref}"
            col2 = _format_kv([
                ("剧情事件", _val_or_fallback(beat.get("plot_event") or beat.get("function"), legacy)),
                ("信息增量", _val_or_fallback(beat.get("info_delta"), legacy)),
                ("信息差", _val_or_fallback(beat.get("knowledge_gap"), legacy)),
            ])
            col3 = _format_kv([
                ("人物情绪", _val_or_fallback(beat.get("character_emotion"), legacy)),
                ("观众认知与情绪", _val_or_fallback(beat.get("audience_cognition_emotion"), legacy)),
                ("情绪驱动", _val_or_fallback(beat.get("emotion_driver"), legacy)),
            ])
            mechs = "、".join(beat.get("retention_mechanisms") or []) or (LEGACY_UNANALYZED_MARK if legacy else UNCONFIRMED_MARK)
            col4 = _format_kv([
                ("留存机制", mechs),
                ("节奏", _val_or_fallback(beat.get("pacing_note"), legacy)),
            ])
            col5 = _format_kv([
                ("叙事功能", _val_or_fallback(beat.get("function"), legacy)),
                ("删除损失", _val_or_fallback(beat.get("if_removed_loss"), legacy)),
                ("二创继承建议", _val_or_fallback(beat.get("inherit_guidance") or beat.get("adaptable_slot"), legacy)),
            ])
            lines.append(
                f"| {_esc_cell(col1)} | {_esc_cell(col2)} | {_esc_cell(col3)} | {_esc_cell(col4)} | {_esc_cell(col5)} |"
            )
    else:
        lines.append("- 暂无结构化节拍记录。")

    # ==================== 表2｜逐镜视听拉片表 ====================
    lines.extend(["", "## 表2｜逐镜视听拉片表"])
    if shots:
        lines.extend([
            "| 镜号 / 起止时间码 / 时长 | 景别 / 机位 / 构图 / 运镜 | 画面与表演 | 对白与声音 | 剪辑与叙事作用 |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ])
        for shot in shots:
            tc_tag = "（待复核）" if shot.get("timecode_status") == "pending_review" else ""
            col1 = (
                f"{text_value(shot.get('shot_id'))} / "
                f"{number_value(shot.get('start_sec')):.2f}s–{number_value(shot.get('end_sec')):.2f}s{tc_tag} / "
                f"{number_value(shot.get('duration_sec')):.2f}s"
            )
            col2 = _format_kv([
                ("景别", _val_or_fallback(shot.get("shot_size"), legacy)),
                ("机位", _val_or_fallback(shot.get("camera_angle") or shot.get("camera_angle_move"), legacy)),
                ("构图", _val_or_fallback(shot.get("composition"), legacy)),
                ("运镜", _val_or_fallback(shot.get("camera_movement") or shot.get("camera_angle_move"), legacy)),
            ])
            col3 = _format_kv([
                ("人物", _val_or_fallback(shot.get("characters_in_frame"), legacy)),
                ("场景", _val_or_fallback(shot.get("scene"), legacy)),
                ("服化", _val_or_fallback(shot.get("costume_makeup"), legacy)),
                ("道具状态", _val_or_fallback(shot.get("props_state"), legacy)),
                ("动作", _val_or_fallback(shot.get("visual_action"), legacy)),
                ("表情微表演", _val_or_fallback(shot.get("expression_micro_acting"), legacy, default="")),
                ("视线互动", _val_or_fallback(shot.get("eyeline_interaction"), legacy, default="")),
            ])
            col4 = _format_kv([
                ("说话人", _val_or_fallback(shot.get("speaker"), legacy)),
                ("对白", _val_or_fallback(shot.get("dialogue") or shot.get("dialogue_or_caption"), legacy)),
                ("旁白", _val_or_fallback(shot.get("narration"), legacy, default="")),
                ("画外音", _val_or_fallback(shot.get("voiceover_offscreen"), legacy, default="")),
                ("环境音", _val_or_fallback(shot.get("ambient_sound"), legacy, default="")),
                ("音效", _val_or_fallback(shot.get("sfx"), legacy, default="")),
                ("配乐", _val_or_fallback(shot.get("music"), legacy, default="")),
                ("静默停顿", _val_or_fallback(shot.get("silence_pause"), legacy, default="")),
                ("声音证据来源", _val_or_fallback(shot.get("sound_evidence_source"), legacy)),
            ])
            col5 = _format_kv([
                ("转场", _val_or_fallback(shot.get("transition"), legacy)),
                ("声音衔接", _val_or_fallback(shot.get("sound_bridge"), legacy, default="")),
                ("情绪作用", _val_or_fallback(shot.get("emotional_effect"), legacy)),
                ("叙事功能", _val_or_fallback(shot.get("narrative_role"), legacy)),
            ])
            lines.append(
                f"| {_esc_cell(col1)} | {_esc_cell(col2)} | {_esc_cell(col3)} | {_esc_cell(col4)} | {_esc_cell(col5)} |"
            )
    else:
        lines.append("- 暂无逐镜数据。")

    lines.extend([
        "",
        f"- **附注·剪辑统计与整体视听**：共 {stats.get('shot_count', len(shots))} 镜 · 总长 {stats.get('duration_sec', 0)}s · "
        f"平均镜长 {stats.get('avg_shot_sec', 0)}s · 最快切点 {stats.get('fastest_shot_sec', 0)}s · "
        f"前 10 秒 {stats.get('first_10s_shot_count', 0)} 镜；"
        f"光影色彩：{_val_or_fallback(dna.get('lighting_and_color'), legacy)}；"
        f"构图质感：{_val_or_fallback(dna.get('composition_and_texture'), legacy)}",
    ])

    # ==================== 表3｜原片故事要素清单 ====================
    lines.extend(["", "## 表3｜原片故事要素清单"])
    if elements:
        lines.extend([
            "| 要素编号 | 类别 | 原片要素 | 关键特征 | 剧情功能 | 证据镜号 / 时间码 |",
            "| :--- | :--- | :--- | :--- | :--- | :--- |",
        ])
        for elem in elements:
            traits = _val_or_fallback(elem.get("key_traits"), legacy)
            if elem.get("is_inferred"):
                note = text_value(elem.get("inference_note"))
                traits += f" [推测{('：' + note) if note else ''}]"
            ev_shots_str = "、".join(elem.get("evidence_shots") or []) or UNCONFIRMED_MARK
            tc_str = "、".join(elem.get("timecodes") or [])
            ev_cell = f"{ev_shots_str} / {tc_str}" if tc_str else ev_shots_str
            lines.append(
                f"| {_esc_cell(elem.get('element_id'))} | {_esc_cell(elem.get('category'))} | "
                f"{_esc_cell(elem.get('name'))} | {_esc_cell(traits)} | "
                f"{_esc_cell(_val_or_fallback(elem.get('story_function'), legacy))} | {_esc_cell(ev_cell)} |"
            )
    else:
        lines.append(f"- {LEGACY_UNANALYZED_MARK if legacy else '暂无结构化原片故事要素记录。'}")

    lines.append(
        f"- **附注·原片资产复杂度与 AI 制片减法建议**：人物约 {dna.get('original_actor_count') if dna.get('original_actor_count') is not None else '—'} 位 · "
        f"场景约 {dna.get('original_space_count') if dna.get('original_space_count') is not None else '—'} 处；"
        + ("；".join(dna.get("ai_subtraction_advice") or []) or "暂无减法建议")
    )

    # ==================== 表4｜二创改编决策表 ====================
    lines.extend(["", "## 表4｜二创改编决策表", "", "### A. 整体改编方向与轻量定性比较"])
    keeps = adapt.get("keep_skeleton") or []
    swaps = adapt.get("swap_dimensions") or []
    if keeps or swaps:
        lines.append("- **建议保留的叙事机制与节奏骨架**：" + ("；".join(keeps) if keeps else "—"))
        lines.append("- **建议替换的血肉维度**：" + ("；".join(swaps) if swaps else "—"))
    if directions:
        for idx, direction in enumerate(directions, start=1):
            comp = direction.get("comparison") if isinstance(direction.get("comparison"), dict) else {}
            lines.extend([
                "",
                f"#### 方案 {idx}（{direction.get('id') or f'DIR-{idx:02d}'}）：{direction.get('title') or direction.get('id')}",
                f"- **一句话新故事**：{_val_or_fallback(direction.get('one_line_new_story') or direction.get('premise'), legacy)}",
                f"- **核心人物与人物关系**：{_val_or_fallback(direction.get('core_characters_relations'), legacy)}",
                f"- **核心矛盾及人物动机**：{_val_or_fallback(direction.get('core_conflict_motivation'), legacy)}",
                f"- **继承的原片叙事机制**：{'；'.join(direction.get('inherited_mechanisms') or direction.get('keep') or []) or (LEGACY_UNANALYZED_MARK if legacy else UNCONFIRMED_MARK)}",
                f"- **主要原创变化**：{'；'.join(direction.get('major_original_changes') or direction.get('swap') or []) or (LEGACY_UNANALYZED_MARK if legacy else UNCONFIRMED_MARK)}",
                f"- **新故事的情绪出口**：{_val_or_fallback(direction.get('emotional_outlet'), legacy)}",
                f"- **必要联动调整**：{'；'.join(direction.get('required_linkages') or []) or (LEGACY_UNANALYZED_MARK if legacy else '无')}",
                f"- **潜在风险**：{'；'.join(direction.get('potential_risks') or []) or (LEGACY_UNANALYZED_MARK if legacy else '无')}",
                f"- **定性比较**：情感共鸣潜力={_val_or_fallback(comp.get('emotional_resonance'), legacy)}；"
                f"机制继承程度={_val_or_fallback(comp.get('mechanism_inheritance'), legacy)}；"
                f"原创表达空间={_val_or_fallback(comp.get('originality_space'), legacy)}；"
                f"剧情自洽性={_val_or_fallback(comp.get('plot_coherence'), legacy)}；"
                f"AI 制作难度={_val_or_fallback(comp.get('ai_production_difficulty'), legacy)}；"
                f"综合推荐与理由={_val_or_fallback(comp.get('recommendation_summary'), legacy)}",
            ])
            if direction.get("target_space"):
                lines.append(f"- **建议收敛单空间**：{direction['target_space']}")
            if direction.get("core_prop"):
                lines.append(f"- **建议核心道具**：{direction['core_prop']}")
            if direction.get("hook_idea"):
                lines.append(f"- **黄金 3 秒钩子构想**：{direction['hook_idea']}")
    else:
        lines.append("- 暂无整体改编方向。")

    lines.extend(["", "### B. 逐项改编菜单"])
    if menu:
        lines.extend([
            "| 决策编号 / 改编维度 | 原片设定及关联要素 | 具体改编选项 | AI 推荐及理由 | 创作者选择 | 联动调整 |",
            "| :--- | :--- | :--- | :--- | :--- | :--- |",
        ])
        for item in menu:
            dim = text_value(item.get("dimension"))
            sub = text_value(item.get("sub_dimension"))
            col1 = f"{text_value(item.get('decision_id'))} / {dim}{('·' + sub) if sub else ''}"
            linked_e = "、".join(item.get("linked_elements") or [])
            linked_b = "、".join(item.get("linked_beats") or [])
            refs = " / ".join([x for x in (linked_e, linked_b) if x])
            col2 = text_value(item.get("original_setting")) + (f"（关联：{refs}）" if refs else "")
            opts_text = "；".join(
                f"{o.get('option_id')}:{o.get('label')}{(' - ' + o.get('detail')) if o.get('detail') else ''}"
                for o in (item.get("options") or [])
            ) or UNCONFIRMED_MARK
            rec_text = _format_kv([
                ("推荐", text_value(item.get("ai_recommended_option"), "无")),
                ("理由", text_value(item.get("ai_recommendation_reason"), "—")),
            ])
            attr_label = item.get("attribute_label") or ADAPTATION_ATTRIBUTE_TYPES.get(item.get("attribute_type", ""), "联动改编项")
            deps = "、".join(item.get("depends_on") or [])
            rules = "；".join(item.get("linkage_rules") or [])
            col6 = _format_kv([
                ("属性", attr_label),
                ("依赖", deps or "无"),
                ("联动提示", rules or "无"),
            ])
            lines.append(
                f"| {_esc_cell(col1)} | {_esc_cell(col2)} | {_esc_cell(opts_text)} | "
                f"{_esc_cell(rec_text)} | 待确认 | {_esc_cell(col6)} |"
            )
    else:
        lines.append(f"- {LEGACY_UNANALYZED_MARK if legacy else '暂无逐项改编菜单。'}")

    return "\n".join(lines).rstrip() + "\n"


def is_markdown_diverged(data: dict[str, Any] | None, markdown: str) -> bool:
    """Return True when the saved Markdown differs from the canonical rendering of the JSON breakdown."""
    if data is None or not (markdown or "").strip():
        return False
    canonical = render_breakdown_markdown(data).strip()
    return markdown.strip() != canonical
