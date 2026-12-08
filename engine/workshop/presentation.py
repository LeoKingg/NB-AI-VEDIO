from __future__ import annotations

from pathlib import Path
from typing import Any
from ..storage import MANIFEST_LOCK, project_dir
from ..project_state import load_manifest
from ..reference_breakdown import list_reference_breakdowns
from .constants import ENTRY_A_SEMANTIC_DIMENSIONS, MECHANICAL_CHECK_DISCLAIMER
from .records import (
    read_workshop_script,
    read_workshop_state,
    reader_snapshot,
    reader_sources,
)
from .staleness import (
    active_replica_context,
    build_entry_a_context,
    compute_staleness,
    diff_texts,
    text_digest,
    has_meaningful_body,
    is_outline_confirmed_current,
    next_act_id,
    parse_act_numbers,
    requires_blueprint_gate,
)
from .validation import present_semantic_review, validate_script_pack


def _build_handoff(
    root: Path,
    slug: str,
    project: dict[str, Any],
    state: dict[str, Any],
    stage: str,
) -> str:
    brief = state.get("brief") or {}
    rep = active_replica_context(root)
    mode_label = {"original": "原创", "adaptation": "入口 A 原创二创", "append_act": f"追加第 {brief.get('target_act', '02')} 幕"}.get(
        brief.get("mode", "original"), "原创"
    )
    adapt_lines: list[str] = []
    if rep and rep.get("enabled") and rep.get("profile") == "reskin":
        choices = [
            f"{did}:{sel.get('action')}{'=' + (sel.get('option_label') or sel.get('option_id') or sel.get('custom_value') or '') if sel.get('action') in {'option', 'custom'} else ''}"
            for did, sel in (rep.get("decision_selections") or {}).items()
            if isinstance(sel, dict) and sel.get("action") not in {"", "unconfirmed"}
        ]
        adapt_lines.append(
            f"   - 权威改编配置（`reference_replica.json` · 报告版 `{rep.get('report_version', '')}` · 配置版 `{rep.get('config_version', '')}` · "
            f"确认状态：{'创作者已确认' if rep.get('is_confirmed_current') else '待确认'}）"
        )
        if rep.get("selected_direction_id"):
            adapt_lines.append(f"   - 已选整体方案：{rep.get('selected_direction_id')} {rep.get('selected_direction_title', '')}".strip())
        if choices:
            adapt_lines.append("   - 逐项改编决策：" + "；".join(choices[:15]))
        if rep.get("retained_functions"):
            adapt_lines.append("   - 明确保留的叙事功能：" + "；".join(rep["retained_functions"]))
        if rep.get("dropped_functions"):
            adapt_lines.append("   - 明确放弃的叙事功能：" + "；".join(rep["dropped_functions"]))
        if rep.get("linkage_adjustments"):
            adapt_lines.append("   - 联动调整事项：" + "；".join(rep["linkage_adjustments"]))
        if rep.get("note"):
            adapt_lines.append(f"   - 导演补充说明：{rep['note']}")

    if stage == "outline":
        lines = [
            f"请帮剧目《{project.get('title', slug)}》（{slug}）完成剧本工坊 Step 2【结构化故事蓝图与节拍大纲】（模式：{mode_label}）：",
            f"1. 请先运行 `python3 studio.py workshop-status {slug}` 与 `python3 studio.py replica-status {slug}` 读取完整创作简报、原片 V2.1 四表拆解与已确认的结构化改编配置；",
            *adapt_lines,
            "2. 严格按 `story-craft-playbook.md`（人物/独立单空间减法、黄金 3 秒钩子、信息差与情绪递进、≥30% 视觉潜台词）产出蓝图 JSON（logline / fixed_style_sentence / asset_style_sentence / actors / spaces / props / acts / adaptation_table）；",
            "3. 【锁本阶段硬边界】蓝图仅定故事、人物动机、剧情节拍与视觉定调，严禁编写新片镜号、景别、运镜、镜组时长或生图/视频提示词；严守纯文本复刻护栏，绝不引用原片画面帧；",
            f"4. 后台执行 `python3 studio.py save-outline {slug} --json-file <蓝图JSON>` 落盘，等待创作者在暗房 Step 2 显式确认故事蓝图后再进入 Step 3。",
        ]
        return "\n".join(lines)

    lines = [
        f"请帮剧目《{project.get('title', slug)}》（{slug}）完成剧本工坊 Step 3【拍摄定稿剧本】（模式：{mode_label}）：",
        f"1. 请先运行 `python3 studio.py workshop-status {slug}` 读取已由创作者确认的 Step 2 故事蓝图、结构化改编配置与当前剧本；",
        *adapt_lines,
        "2. 严格按 `skills/visual-storyboard-director/references/script-pack-template.md` 全 6 章规格撰写（含确切「全片固定风格句：」与「纯灰底资产风格句：」；第 4 章仅写改编映射与确认记录，不抄录四张原片分析表）；",
        "3. 【锁本阶段硬边界】锁本前严禁设计新片镜号、景别、机位、运镜、镜组归并时长或生成生图/视频提示词；",
        f"4. 后台执行 `python3 studio.py save-script-draft {slug} --file <剧本MD>` 跑完确定性 P0/P1 体检并推送候选稿；",
        f"5. 入口 A 改编剧本须按 9 维语义质量验收清单（引用具体节拍、事件与决策编号及最小修正建议）执行独立只读审查，并后台运行 `python3 studio.py save-script-review {slug} --json-file <验收JSON>` 落盘供创作者最终确认锁本。",
    ]
    return "\n".join(lines)


def present_workshop(root: Path, slug: str, manifest: dict[str, Any], state: dict[str, Any], script_text: str) -> dict[str, Any]:
    draft = dict(state.get("pending_draft") or {})

    locked = bool(manifest["project"].get("script_locked"))
    proj_cfg = manifest.get("project") or {}
    genre_track = str(proj_cfg.get("genre_track") or "boutique_short")
    video_model = str(proj_cfg.get("default_video_model") or "seedance-2.5")
    brief = state["brief"]
    staleness = compute_staleness(root, state, script_text, locked)
    requires_bp = requires_blueprint_gate(root, state, locked, manifest=manifest)
    bp_confirmed = is_outline_confirmed_current(state, staleness)
    entry_a_ctx = build_entry_a_context(root, state, script_text, locked, manifest=manifest)
    rep_ctx = active_replica_context(root)

    validation = validate_script_pack(
        script_text,
        mode="adaptation" if (requires_bp or (brief.get("reference_file") and not locked and brief.get("mode") == "adaptation")) else "original",
        target_act=brief.get("target_act", "01"),
        entry_a_context=entry_a_ctx,
        genre_track=genre_track,
        video_model=video_model,
    ) if has_meaningful_body(script_text) else {
        "ok": False,
        "p0": [],
        "p1": [],
        "stats": {"actors": 0, "spaces": 0, "props": 0},
        "mechanical_disclaimer": MECHANICAL_CHECK_DISCLAIMER,
    }

    candidate_content = draft.get("content")
    candidate_validation = None
    candidate_diff = None
    outdated = False
    if candidate_content:
        outdated = bool(draft.get("base_digest")) and text_digest(script_text) != draft.get("base_digest")
        candidate_validation = validate_script_pack(
            candidate_content,
            mode=brief.get("mode", "original"),
            target_act=brief.get("target_act", "01"),
            locked_prefix=script_text if locked and brief.get("mode") == "append_act" else "",
            entry_a_context=entry_a_ctx,
            genre_track=genre_track,
            video_model=video_model,
        )
        candidate_diff = diff_texts(script_text, candidate_content, "当前剧本", "新候选稿")

    reader_candidate, saved = reader_sources(root, state, script_text)
    ref_dir = root / "reference"
    ref_videos = [
        {"name": p.name, "file": f"reference/{p.name}"}
        for p in sorted(ref_dir.iterdir())
        if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}
    ] if ref_dir.is_dir() else []

    active_digest = text_digest(candidate_content or script_text) if (candidate_content or has_meaningful_body(script_text)) else ""
    sem_review = present_semantic_review(
        state.get("semantic_review"),
        current_script_digest=active_digest,
        current_config_version=staleness["current_config_version"],
        current_report_version=staleness["current_report_version"],
    )

    return {
        "schema_version": "2.1",
        "step": state["step"],
        "free_reference": state.get("free_reference", ""),
        "script_locked": locked,
        "next_act_id": next_act_id(script_text, manifest),
        "existing_acts": [f"{n:02d}" for n in parse_act_numbers(script_text, manifest)],
        "execution_mode": "agent_handoff",
        "brief": brief,
        "outline": state.get("outline"),
        "outline_confirmation": {
            **(state.get("outline_confirmation") or {}),
            "is_current": bp_confirmed,
        },
        "requires_blueprint_gate": requires_bp,
        "adaptation_config": rep_ctx if (rep_ctx and rep_ctx.get("enabled")) else None,
        "staleness": staleness,
        "script_lineage": state.get("script_lineage") or {},
        "last_restored_qa": state.get("last_restored_qa"),
        "semantic_review": sem_review,
        "semantic_dimensions": ENTRY_A_SEMANTIC_DIMENSIONS,
        "versions": state.get("versions") or [],
        "pending_draft": {
            **draft,
            "outdated": outdated,
        } if draft else None,
        "validation": validation,
        "candidate_validation": candidate_validation,
        "reader": reader_snapshot(state, script_text, locked, reader_candidate),
        "saved_draft": saved,
        "candidate_diff": candidate_diff,
        "reference_breakdowns": list_reference_breakdowns(root, ref_videos),
        "handoff_prompts": {
            "outline": _build_handoff(root, slug, manifest["project"], state, "outline"),
            "script": _build_handoff(root, slug, manifest["project"], state, "script"),
        },
    }


def get_workshop(slug: str, projects_root: Path | None = None) -> dict[str, Any]:
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        script_text = read_workshop_script(root)
        state = read_workshop_state(root, manifest, script_text)
        return present_workshop(root, slug, manifest, state, script_text)
