from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any
from ..storage import (
    ManifestError,
    atomic_write_json,
    atomic_write_text,
    project_dir,
    sandbox_path,
)
from ..project_state import load_manifest
from ..media import VIDEO_EXTS, valid_component
from .audit import audit_breakdown
from .fields import (
    BREAKDOWN_DIR,
    MARKDOWN_EDIT_WARNING,
    REVIEW_STATUS_LABELS,
    breakdown_report_version,
    is_legacy_breakdown,
    text_value,
)
from .render_md import is_markdown_diverged, render_breakdown_markdown
from .schema import validate_and_normalize_breakdown


def breakdown_key(relative_video: str) -> str:
    """Derive a collision-free, filesystem-safe directory/file key for a reference video."""
    parts = relative_video.split("/") if isinstance(relative_video, str) else []
    if (
        len(parts) != 2
        or parts[0] != "reference"
        or not valid_component(parts[1])
        or Path(parts[1]).suffix.lower() not in VIDEO_EXTS
    ):
        raise ManifestError("请选择本剧目已上传的对标原片。")
    stem = Path(parts[1]).stem
    safe = re.sub(r"[^0-9A-Za-z\u3400-\u9fff_-]+", "_", stem).strip("_") or "ref"
    digest = hashlib.sha1(parts[1].encode("utf-8")).hexdigest()[:8]
    return f"{safe[:40]}_{digest}"


def breakdown_paths(root: Path, relative_video: str) -> dict[str, Any]:
    key = breakdown_key(relative_video)
    rel_dir = f"{BREAKDOWN_DIR}/{key}"
    rel_json = f"{BREAKDOWN_DIR}/{key}.json"
    rel_md = f"{BREAKDOWN_DIR}/{key}.md"
    rel_evidence = f"{rel_dir}/evidence.json"
    return {
        "key": key,
        "rel_dir": rel_dir,
        "rel_json": rel_json,
        "rel_md": rel_md,
        "rel_evidence": rel_evidence,
        "dir": sandbox_path(root, rel_dir),
        "json": sandbox_path(root, rel_json),
        "md": sandbox_path(root, rel_md),
        "evidence": sandbox_path(root, rel_evidence),
    }


def load_evidence(root: Path, relative_video: str) -> dict[str, Any] | None:
    paths = breakdown_paths(root, relative_video)
    if not paths["evidence"].is_file():
        return None
    try:
        data = json.loads(paths["evidence"].read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def load_breakdown(root: Path, relative_video: str) -> tuple[dict[str, Any] | None, str]:
    paths = breakdown_paths(root, relative_video)
    data = None
    if paths["json"].is_file():
        try:
            loaded = json.loads(paths["json"].read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
                if "report_version" not in data:
                    data["report_version"] = breakdown_report_version(data)
                if "validation" not in data:
                    data["validation"] = audit_breakdown(data, evidence=load_evidence(root, relative_video))
                if "review_status" not in data:
                    data["review_status"] = data["validation"]["completeness_level"]
                    data["review_status_label"] = data["validation"]["completeness_label"]
        except (OSError, ValueError):
            data = None
    md = ""
    if paths["md"].is_file():
        try:
            md = paths["md"].read_text(encoding="utf-8")
        except OSError:
            md = ""
    elif data is not None:
        md = render_breakdown_markdown(data)
    return data, md


def save_breakdown(
    slug: str,
    relative_video: str,
    raw_data: dict[str, Any],
    *,
    projects_root: Path | None = None,
    source_identity: str = "",
    model: str = "",
    focus_note: str = "",
    review_status: str | None = None,
    creator_confirmed_facts: bool = False,
    creator_supplement_note: str | None = None,
) -> dict[str, Any]:
    root = project_dir(slug, projects_root)
    load_manifest(slug, projects_root)
    paths = breakdown_paths(root, relative_video)
    evidence = load_evidence(root, relative_video)
    existing_bd, _ = load_breakdown(root, relative_video)
    normalized = validate_and_normalize_breakdown(
        raw_data,
        source_file=relative_video,
        evidence=evidence,
        source_identity=source_identity,
        model=model,
        focus_note=focus_note,
        review_status=review_status,
        existing_breakdown=existing_bd,
        creator_confirmed_facts=creator_confirmed_facts,
        creator_supplement_note=creator_supplement_note,
    )
    markdown = render_breakdown_markdown(normalized)
    paths["json"].parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(paths["json"], normalized)
    atomic_write_text(paths["md"], markdown)
    return {
        "breakdown": normalized,
        "markdown": markdown,
        "validation": normalized["validation"],
        "report_version": normalized["report_version"],
        "markdown_diverged": False,
        "files": {
            "json": paths["rel_json"],
            "md": paths["rel_md"],
            "evidence": paths["rel_evidence"] if paths["evidence"].is_file() else None,
        },
    }


def confirm_breakdown_facts(
    slug: str,
    relative_video: str,
    supplement_note: str,
    *,
    projects_root: Path | None = None,
    resolve_plot_conflict: bool = False,
    mark_confirmed: bool = True,
) -> dict[str, Any]:
    """Explicit creator action to record supplemented facts and re-audit breakdown completeness."""
    note = text_value(supplement_note)
    if not note:
        raise ManifestError("人工确认原片事实时必须填写具体补充事实说明。")
    root = project_dir(slug, projects_root)
    load_manifest(slug, projects_root)
    existing, _ = load_breakdown(root, relative_video)
    if existing is None:
        raise ManifestError("尚未找到该原片的结构化拆解报告，无法执行人工事实确认。")
    updated = json.loads(json.dumps(existing, ensure_ascii=False))
    cov = updated.setdefault("core_diagnosis", {}).setdefault("evidence_coverage", {})
    if resolve_plot_conflict:
        cov["has_unresolved_plot_conflict"] = False
        cov["unresolved_conflict_note"] = ""
    return save_breakdown(
        slug,
        relative_video,
        updated,
        projects_root=projects_root,
        model=str(updated.get("model") or ""),
        focus_note=str(updated.get("focus_note") or ""),
        review_status="confirmed" if mark_confirmed else "ready_for_review",
        creator_confirmed_facts=True,
        creator_supplement_note=note,
    )


def save_breakdown_markdown(
    slug: str,
    relative_video: str,
    markdown: str,
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    if not isinstance(markdown, str) or not markdown.strip():
        raise ManifestError("拉片报告正文不能为空。")
    root = project_dir(slug, projects_root)
    load_manifest(slug, projects_root)
    paths = breakdown_paths(root, relative_video)
    cleaned = markdown.strip() + "\n"
    atomic_write_text(paths["md"], cleaned)
    data, _ = load_breakdown(root, relative_video)
    diverged = is_markdown_diverged(data, cleaned)
    return {
        "breakdown": data,
        "markdown": cleaned,
        "markdown_diverged": diverged,
        "warning": MARKDOWN_EDIT_WARNING if diverged else "",
        "files": {
            "json": paths["rel_json"] if paths["json"].is_file() else None,
            "md": paths["rel_md"],
            "evidence": paths["rel_evidence"] if paths["evidence"].is_file() else None,
        },
    }


def cleanup_breakdown(root: Path, relative_video: str) -> None:
    try:
        paths = breakdown_paths(root, relative_video)
    except ManifestError:
        return
    for key in ("json", "md"):
        if paths[key].is_file():
            paths[key].unlink(missing_ok=True)
    if paths["dir"].is_dir():
        shutil.rmtree(paths["dir"], ignore_errors=True)


def list_reference_breakdowns(root: Path, reference_videos: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    summary: dict[str, dict[str, Any]] = {}
    for item in reference_videos:
        rel = item.get("file")
        if not isinstance(rel, str):
            continue
        try:
            paths = breakdown_paths(root, rel)
        except ManifestError:
            continue
        evidence = load_evidence(root, rel)
        data, md = load_breakdown(root, rel)
        validation = (data or {}).get("validation") if isinstance((data or {}).get("validation"), dict) else None
        dna = (data or {}).get("visual_dna_and_subtraction") or {}
        adapt = (data or {}).get("adaptation_blueprint") or {}
        summary[rel] = {
            "has_evidence": evidence is not None,
            "has_breakdown": data is not None,
            "schema_version": (data or {}).get("schema_version") or None,
            "is_legacy_v20": is_legacy_breakdown(data),
            "report_version": (data or {}).get("report_version") or (breakdown_report_version(data) if data else ""),
            "review_status": (data or {}).get("review_status") or ("pending" if data is None else "ready_for_review"),
            "review_status_label": (data or {}).get("review_status_label") or REVIEW_STATUS_LABELS["pending"],
            "structural_valid": validation.get("structural_valid") if validation else None,
            "evidence_complete": validation.get("evidence_complete") if validation else None,
            "shot_count": len((data or evidence or {}).get("shots") or []),
            "element_count": len(dna.get("story_elements") or []),
            "decision_count": len(adapt.get("decision_menu") or []),
            "transcript_source": (data or evidence or {}).get("transcript_source") or "none",
            "one_liner": ((data or {}).get("core_diagnosis") or {}).get("one_liner", ""),
            "direction_count": len(adapt.get("directions") or []),
            "updated_at": (data or {}).get("updated_at"),
            "markdown_diverged": is_markdown_diverged(data, md),
            "files": {
                "json": paths["rel_json"] if paths["json"].is_file() else None,
                "md": paths["rel_md"] if paths["md"].is_file() else None,
                "evidence": paths["rel_evidence"] if paths["evidence"].is_file() else None,
            },
            "has_markdown": bool(md.strip()),
        }
    return summary


def build_agent_breakdown_handoff(
    slug: str,
    project_title: str,
    relative_video: str,
    evidence: dict[str, Any] | None,
    *,
    focus_note: str = "",
) -> str:
    lines = [
        f"请帮我为剧目《{project_title}》（{slug}）按入口 A V2.1 规范拆解对标原片 `{relative_video}`，并落盘到暗房：",
    ]
    if evidence:
        sheets = evidence.get("contact_sheets") or []
        lines.append(
            f"1. 镜头证据包已就绪：`{breakdown_key(relative_video)}`（共 {len(evidence.get('shots') or [])} 个切镜，"
            f"语音/字幕来源：{evidence.get('transcript_source', 'none')}）。"
        )
        if sheets:
            lines.append("   请先查看接触表与关键帧：" + "、".join(f"`{s}`" for s in sheets[:6]))
    else:
        lines.append(
            f"1. 请先核验当前对原片 `{relative_video}` 的实际观察/听审与字幕证据覆盖情况（看不清或听不到须如实标「未确认」，绝不编造）。"
        )
    if focus_note.strip():
        lines.append(f"2. 本次拆解侧重点：{focus_note.strip()}")
    lines.extend([
        "3. 按 `skills/visual-storyboard-director/references/story-craft-playbook.md` 入口 A V2.1 规范，撰写 5 大后台模块 JSON（自动渲染为四张固定核心表）：",
        "   - 表 1（`core_diagnosis` + `beats`）：全片诊断卡、证据覆盖与拆解完整性、深层爆款机制/信息增量/信息差/情绪驱动与留存节拍；",
        "   - 表 2（`shots`）：逐镜五列组（时间/摄影/画面表演/对白声音与证据来源/剪辑叙事），不提前删减合并原片镜头；",
        "   - 表 3（`visual_dna_and_subtraction.story_elements`）：人物/关系/服化/场景/道具清单及证据镜号（仅分析原片，不建新片资产）；",
        "   - 表 4（`adaptation_blueprint`）：2–3 套差异化整体改编方向（含 6 维定性比较）与逐项改编菜单（`decision_menu`，标明核心功能/联动项/自由项及联动提示）。",
        f"4. 后台执行 `python3 studio.py save-breakdown {slug} {relative_video} --json-file <拆解JSON>` 原子落盘（本次仅拆解与给改编菜单，不生成新片分镜、提示词或锁本），暗房将自动刷新展示四张表。",
    ])
    return "\n".join(lines)
