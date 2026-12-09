from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from ..storage import MANIFEST_LOCK, ManifestError, project_dir, sandbox_path, utcnow
from ..project_state import (
    extract_fixed_style_sentence,
    has_script_body,
    load_manifest,
    normalize_act_id,
    save_manifest,
)
from .constants import (
    CHINESE_NUMS,
    ENTRY_A_SEMANTIC_DIMENSIONS,
    MECHANICAL_CHECK_DISCLAIMER,
    SEMANTIC_REVIEW_DISCLAIMER,
    STATE_REL,
)
from .records import read_workshop_state
from .staleness import build_entry_a_context, has_meaningful_body, requires_blueprint_gate


def extract_asset_style_sentence(script_text: str) -> str:
    """Extract the neutral grey-background asset style sentence from 01_script_pack.md."""
    for raw in (script_text or "").splitlines():
        line = raw.strip()
        if "纯灰底资产风格句" not in line:
            continue
        match = re.search(r"纯灰底资产风格句[^：:]*[：:]\s*(.+)$", line)
        if not match:
            continue
        candidate = match.group(1).strip().strip("`").strip()
        if not candidate or candidate.startswith(("（例如", "(例如", "例如")):
            continue
        return candidate.strip("\"'“”` ")
    return ""


def _act_heading_matches(line: str, act_id: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("###"):
        return False
    target = int(normalize_act_id(act_id) or "1")
    m_num = re.search(r"第\s*0*(\d+)\s*[集幕]", stripped)
    if m_num and int(m_num.group(1)) == target:
        return True
    m_cn = re.search(r"第([一二三四五六七八九十])[集幕]", stripped)
    if m_cn and CHINESE_NUMS.get(m_cn.group(1)) == target:
        return True
    if re.search(rf"\b(?:act|ep|e)0*{target}\b", stripped, re.I):
        return True
    return False


def _find_duplicate_entity_definitions(text: str) -> list[str]:
    """Detect duplicate ACT-/SPC-/PRP- definitions inside Chapter 2 Markdown tables."""
    seen: set[str] = set()
    dups: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("`") for c in line.strip("|").split("|")]
        if not cells:
            continue
        first = cells[0]
        if re.fullmatch(r"(?:ACT|SPC|PRP)-[A-Za-z0-9_-]+", first):
            if first in seen and first not in dups:
                dups.append(first)
            seen.add(first)
    return dups


SPOKEN_QUOTE_RE = re.compile(r"(?:「([^」\n]+)」|“([^”\n]+)”|\"([^\"\n]+)\")")
HIGH_RISK_ACTION_RE = re.compile(
    r"(高速冲镜|急速穿障|飞车翻滚|贴地极速穿梭|激烈扭打|多人混战|缠斗翻滚|贴身搏斗|肢体纠缠|"
    r"穿针引线|精细缝合|复杂手语|十指连弹|高速切丝|密排小字|满屏文字|长段聊天记录特写|密密麻麻的字|条款细则特写)"
)
FAST_CUT_PACING_RE = re.compile(
    r"(?:0\.5|1(?:\.0)?|1\.5)\s*[秒s]\s*(?:一切|一镜|快切|碎切|闪切)|每秒一切|一秒一镜|一秒碎切|高频碎切|极速碎切"
)
DIALOGUE_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def validate_script_pack(
    content: str,
    *,
    mode: str = "original",
    target_act: str = "01",
    locked_prefix: str = "",
    entry_a_context: dict[str, Any] | None = None,
    genre_track: str = "boutique_short",
    video_model: str = "seedance-2.5",
) -> dict[str, Any]:
    """Run hard P0 checks (including pre-lock boundary & Entry A deterministic gates) and soft P1 advisories."""
    text = (content or "").strip()
    p0: list[dict[str, str]] = []
    p1: list[dict[str, str]] = []

    if not has_meaningful_body(text):
        p0.append({"code": "EMPTY_BODY", "message": "缺少可读的剧本正文内容。"})
        return {
            "ok": False,
            "p0": p0,
            "p1": p1,
            "stats": {"actors": 0, "spaces": 0, "props": 0},
            "mechanical_disclaimer": MECHANICAL_CHECK_DISCLAIMER,
        }

    # G1-01: Formal two-layer style locks are settled in Gate 2 blind treatment selection;
    # pre-lock script checks no longer hard-block on fixed_style_sentence / asset_style_sentence.
    fixed_style = extract_fixed_style_sentence(text)
    asset_style = extract_asset_style_sentence(text)
    has_mood_intent = bool(fixed_style) or bool(
        re.search(r"(?:气质|氛围意向|情绪基调|画风阵营|视觉基调|视觉画风)", text)
    )
    if not has_mood_intent:
        p1.append({
            "code": "MISSING_MOOD_INTENT",
            "message": "建议在定调卡补充大白话「气质/氛围意向」（正式中英双语底层成像锁留到闸 2 盲选样片后统一落盘）。",
        })

    actor_ids = sorted(set(re.findall(r"\bACT-[A-Za-z0-9_-]+\b", text)))
    space_ids = sorted(set(re.findall(r"\bSPC-[A-Za-z0-9_-]+\b", text)))
    prop_ids = sorted(set(re.findall(r"\bPRP-[A-Za-z0-9_-]+\b", text)))

    has_cast = bool(actor_ids) or bool(re.search(r"(?:人物|角色|声线)", text))
    has_space = bool(space_ids) or bool(re.search(r"(?:独立单空间|空间拓扑|主场景|场景设定)", text))
    has_beats = bool(re.search(r"(?:##\s*3\.|分段拍摄剧本|节拍\s*1|###\s*第)", text))
    if not has_cast:
        p0.append({"code": "MISSING_CAST", "message": "缺少人物与声线设定（建议含 `ACT-XXX` 编码表）。"})
    if not has_space:
        p0.append({"code": "MISSING_SPACE", "message": "缺少独立单空间拓扑或核心场景设定（建议含 `SPC-XXX`）。"})
    if not has_beats:
        p0.append({"code": "MISSING_SCRIPT_BEATS", "message": "缺少第 3 章「分段拍摄剧本」与具体节拍正文。"})

    dup_entities = _find_duplicate_entity_definitions(text)
    if dup_entities:
        p0.append({"code": "DUPLICATE_ENTITY_ID", "message": f"第 2 章存在重复定义的人物/空间/道具编号：{'、'.join(dup_entities)}。"})

    # Pre-lock hard boundary checks (Section 9: forbid new-film shot/storyboard/prompt generation inside 01_script_pack.md)
    storyboard_leak = (
        re.search(r"\bACT\d{2}-S\d{2}(?:-(?:START|END|MID))?\b", text)
        or re.search(r"(?m)^\s*(?:unit_id|keyframe_slot|camera_move|est_duration_sec)\s*:", text)
        or re.search(r"<!--\s*生成参考", text)
        or re.search(r"\|\s*(?:新片镜号|拍摄镜组|镜组时长)\s*\|", text)
    )
    if storyboard_leak:
        p0.append({
            "code": "PRELOCK_STORYBOARD_LEAK",
            "message": "锁本前严禁在剧本包中提前编写新片逐镜分镜编号（如 ACT01-S01-START）、景别运镜标记或拍摄镜组时长，请留到锁本后正式制片阶段。",
        })

    prompt_leak = (
        re.search(r"(?:生图提示词|出图提示词|视频提示词|视频生成提示词|Seedance\s*提示词|Seedream\s*提示词)\s*[：:]", text, re.I)
        or re.search(r"--ref\s+\S+=unit:|first-frame\s*=\s*unit:|last-frame\s*=\s*unit:", text)
    )
    if prompt_leak:
        p0.append({
            "code": "PRELOCK_PROMPT_LEAK",
            "message": "锁本前严禁在剧本包中生成生图提示词、视频生成提示词或模型参考绑定指令，锁本只锁故事与定调。",
        })

    if mode == "append_act":
        if locked_prefix.strip() and not text.startswith(locked_prefix.rstrip()):
            p0.append({"code": "LOCKED_PREFIX_MODIFIED", "message": "追��新幕时不可修改已锁定的前幕内容。"})
        added_tail = text[len(locked_prefix.rstrip()):] if locked_prefix.strip() and text.startswith(locked_prefix.rstrip()) else text
        act_norm = normalize_act_id(target_act) or "02"
        if not any(_act_heading_matches(line, act_norm) for line in added_tail.splitlines()):
            p0.append({"code": "MISSING_NEW_ACT", "message": f"追加内容缺少第 {act_norm} 幕标题（如 `### 第 {act_norm} 幕：...`）。"})
        has_story_ledger = bool(
            re.search(r"(?:剧情层连戏账本|连戏账本|人物长期状态|已揭秘密|道具当前态|服装版本)", added_tail)
        )
        has_legacy_4d = bool(re.search(r"(?:跨幕\s*4\s*维交接|交接维度|上一(?:集|幕)末镜)", added_tail))
        if not has_story_ledger and not has_legacy_4d:
            p0.append({
                "code": "MISSING_HANDOFF_4D",
                "message": "追加第 N≥2 幕必须包含「剧情层连戏账本」（或旧版「跨幕 4 维交接卡」），记录人物长期状态、已揭秘密、道具当前态与服装版本。",
            })

    # Entry A deterministic mechanical checks (Section 8A)
    if isinstance(entry_a_context, dict) and entry_a_context.get("active"):
        if entry_a_context.get("requires_blueprint_gate"):
            if entry_a_context.get("has_replica_config") and not entry_a_context.get("config_confirmed"):
                p0.append({"code": "ADAPTATION_CONFIG_UNCONFIRMED", "message": "入口 A 原创二创的改编配置尚未经创作者显式确认。"})
            if entry_a_context.get("config_stale"):
                p0.append({"code": "REPORT_VERSION_MISMATCH", "message": "原片拆解报告已更新，改编配置与最新报告版本不一致，请先重新确认配置。"})
            if entry_a_context.get("blocking_linkage_conflicts"):
                p0.append({"code": "LINKAGE_CONFLICT_UNRESOLVED", "message": "改编配置存在未解决的硬性联动冲突，请先修正后再生成/锁本。"})
            if not entry_a_context.get("blueprint_confirmed"):
                p0.append({"code": "BLUEPRINT_UNCONFIRMED", "message": "入口 A 原创二创尚未完成并确认 Step 2 故事蓝图，严禁绕过蓝图直接定稿锁本。"})
        # Soft P1: check Chapter 4 adaptation traceability when adaptation decisions exist
        dec_ids = entry_a_context.get("decision_ids") or []
        if dec_ids and not any(did in text for did in dec_ids):
            p1.append({
                "code": "MISSING_DECISION_TRACEABILITY",
                "message": f"第 4 章建议引用已确认的改编决策编号（如 {'、'.join(dec_ids[:4])}），便于核对配置落地情况。",
            })

    # Soft P1 advisories (non-blocking), calibrated by genre_track & video_model (G1-05, G1-S3)
    actor_cap = 6 if str(genre_track) == "serial_drama" else 3
    space_cap = 4 if str(genre_track) == "serial_drama" else 2
    if len(actor_ids) > actor_cap:
        p1.append({"code": "TOO_MANY_ACTORS", "message": f"当前出现 {len(actor_ids)} 个角色编码（当前体裁轨建议 ≤{actor_cap} 个 A 级核心锚点，其余群演按 B 级免建档处理）。"})
    if len(space_ids) > space_cap:
        p1.append({"code": "TOO_MANY_SPACES", "message": f"当前出现 {len(space_ids)} 个空间编码（当前体裁轨建议收敛核心常驻单空间 ≤{space_cap} 个，其余过场空间按 B 级直出）。"})
    if "黄金 3 秒" not in text and "黄金3秒" not in text:
        p1.append({"code": "MISSING_HOOK_3S", "message": "建议显式写明「黄金 3 秒钩子（视觉 + 听觉）」，提升开场抓人速度。"})
    if mode == "adaptation" and not re.search(r"(?:改编对照|留骨架|换血肉|原片节拍|叙事功能)", text):
        p1.append({"code": "MISSING_ADAPTATION_TABLE", "message": "对标改编模式建议补充第 4 章《参考视频改编对照与确认记录》，清晰对照继承机制与原创替换。"})

    vid_model = str(video_model or "seedance-2.5").strip().lower()
    dlg_cjk_limit = 15 if "2.0" in vid_model else 30
    over_dialogue_examples: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(("|", ">", "#", "- **全片", "- **纯灰底")):
            continue
        for grp in SPOKEN_QUOTE_RE.findall(stripped):
            spoken = next((g for g in grp if g), "").strip()
            if len(DIALOGUE_CJK_RE.findall(spoken)) > dlg_cjk_limit:
                over_dialogue_examples.append(spoken[:18])
                break
        else:
            if len(stripped) > 90 and ("「" in stripped or "“" in stripped or "：" in stripped):
                over_dialogue_examples.append(stripped[:18])
    if over_dialogue_examples:
        p1.append({
            "code": "LONG_DIALOGUE",
            "message": f"检测到单句对白超过 {dlg_cjk_limit} 字高稳甜区（当前视频档 {vid_model}，如「{over_dialogue_examples[0]}...」），建议拆短口语或转为动作眼神潜台词（通用建议 25–35 字内，Seedance 2.0 档建议 ≤15 字）。",
        })

    risk_hits = sorted(set(HIGH_RISK_ACTION_RE.findall(text)))
    if risk_hits:
        p1.append({
            "code": "HIGH_RISK_AI_ACTION",
            "message": f"检测到高危 AI 难拍动作/元素（{'、'.join(risk_hits[:5])}），建议锁本前改用特写切镜、听者反应、剪影或动作结果代替直拍。",
        })

    fast_hits = sorted(set(FAST_CUT_PACING_RE.findall(text)))
    if fast_hits:
        p1.append({
            "code": "FAST_CUT_PACING_RISK",
            "message": f"检测到疑似 1 秒碎切节奏写法（{'、'.join(fast_hits[:4])}）：AI 视频最短单段为 4 秒，请合并为连续动作拍或标注多镜连拍装箱，防成片硬切塞不下。",
        })

    return {
        "ok": len(p0) == 0,
        "p0": p0,
        "p1": p1,
        "fixed_style_sentence": fixed_style,
        "asset_style_sentence": asset_style,
        "stats": {
            "actors": len(actor_ids),
            "spaces": len(space_ids),
            "props": len(prop_ids),
            "actor_ids": actor_ids,
            "space_ids": space_ids,
            "prop_ids": prop_ids,
        },
        "mechanical_disclaimer": MECHANICAL_CHECK_DISCLAIMER,
    }


def check_entry_a_lock_gate(root: Path, manifest: dict[str, Any], script_text: str) -> None:
    """Backend lock-script hard gate: prevents any API/CLI/Python path from bypassing Entry A blueprint or pre-lock checks."""
    if manifest.get("project", {}).get("script_locked"):
        return
    state_path = sandbox_path(root, STATE_REL)
    rep_path = sandbox_path(root, "reference_replica.json")
    has_workshop = state_path.is_file() or rep_path.is_file()
    if not has_workshop:
        # Even outside Darkroom Workshop, enforce pre-lock storyboard/prompt leakage and duplicate ID boundary.
        qa_min = validate_script_pack(script_text, mode="original")
        hard_boundary = [
            item["message"]
            for item in qa_min["p0"]
            if item["code"] in {"PRELOCK_STORYBOARD_LEAK", "PRELOCK_PROMPT_LEAK", "DUPLICATE_ENTITY_ID"}
        ]
        if hard_boundary:
            raise ManifestError("锁本被拦截：" + "；".join(hard_boundary))
        return

    state = read_workshop_state(root, manifest, script_text)
    requires_bp = requires_blueprint_gate(root, state, False, manifest=manifest)
    ctx = build_entry_a_context(root, state, script_text, False, manifest=manifest)
    if requires_bp and ctx:
        if ctx.get("has_replica_config") and not ctx.get("config_confirmed"):
            raise ManifestError("锁本被拦截：入口 A 原创二创的改编配置尚未经创作者确认，请先确认配置。")
        if ctx.get("config_stale"):
            raise ManifestError("锁本被拦截：原片拆解报告已更新，当前改编配置已过期，请先重新确认配置与蓝图。")
        if ctx.get("blocking_linkage_conflicts"):
            raise ManifestError("锁本被拦截：改编配置存在未解决的硬性联动冲突。")
        if not ctx.get("blueprint_confirmed"):
            raise ManifestError("锁本被拦截：入口 A 原创二创必须先完成并确认 Step 2 故事蓝图，严禁绕过蓝图直接锁本。")
    # Enforce the same P0 script validation on direct lock as on candidate adoption.
    proj_cfg = manifest.get("project") or {}
    qa = validate_script_pack(
        script_text,
        mode="adaptation" if (requires_bp or state["brief"].get("mode") == "adaptation") else state["brief"].get("mode", "original"),
        target_act=state["brief"].get("target_act", "01"),
        entry_a_context=ctx,
        genre_track=str(proj_cfg.get("genre_track") or "boutique_short"),
        video_model=str(proj_cfg.get("default_video_model") or "seedance-2.5"),
    )
    if not qa["ok"]:
        raise ManifestError("锁本被拦截：" + "；".join(item["message"] for item in qa["p0"]))


def normalize_semantic_review(
    raw: dict[str, Any],
    *,
    script_digest: str,
    config_version: str,
    report_version: str,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ManifestError("入口 A 语义质量验收结果必须是结构化 JSON 对象。")
    dim_labels = {d["id"]: d["label"] for d in ENTRY_A_SEMANTIC_DIMENSIONS}
    raw_dims = raw.get("dimensions") if isinstance(raw.get("dimensions"), list) else []
    if not raw_dims:
        raise ManifestError("语义质量验收必须包含具体维度的分析结论（dimensions），不能提交空报告。")

    dimensions: list[dict[str, Any]] = []
    seen_dims: set[str] = set()
    for item in raw_dims:
        if not isinstance(item, dict):
            continue
        did = str(item.get("id") or item.get("dimension") or "").strip()
        if not did:
            continue
        verdict = str(item.get("verdict") or "warn").strip().lower()
        if verdict not in {"pass", "warn", "fail"}:
            verdict = "warn"
        refs = item.get("evidence_refs") or item.get("refs") or []
        if isinstance(refs, str):
            refs = [r.strip() for r in re.split(r"[,，;；\n]+", refs) if r.strip()]
        elif isinstance(refs, list):
            refs = [str(r).strip() for r in refs if str(r or "").strip()]
        else:
            refs = []
        analysis = str(item.get("analysis") or "").strip()[:1200]
        if not analysis:
            raise ManifestError(f"语义验收维度 {did} 缺少具体剧作分析说明（analysis）。")
        dimensions.append({
            "id": did,
            "label": str(item.get("label") or dim_labels.get(did) or did).strip(),
            "verdict": verdict,
            "evidence_refs": refs[:20],
            "analysis": analysis,
            "minimal_fix": str(item.get("minimal_fix") or "").strip()[:800],
        })
        seen_dims.add(did)

    missing_dims = [d["id"] for d in ENTRY_A_SEMANTIC_DIMENSIONS if d["id"] not in seen_dims]
    overall = str(raw.get("overall_verdict") or "").strip().lower()
    if overall not in {"pass", "revise", "fail"}:
        if any(d["verdict"] == "fail" for d in dimensions):
            overall = "fail"
        elif any(d["verdict"] == "warn" for d in dimensions) or missing_dims:
            overall = "revise"
        else:
            overall = "pass"

    independent = bool(raw.get("independent_context", False))
    disclosure = str(raw.get("context_disclosure") or "").strip()[:500] or (
        "本次语义验收在独立只读审查上下文中完成。"
        if independent
        else "当前宿主未提供独立只读审查上下文，本次语义验收在同上下文完成，请创作者重点人工复核。"
    )
    return {
        "overall_verdict": overall,
        "summary": str(raw.get("summary") or "").strip()[:1500],
        "dimensions": dimensions,
        "missing_dimensions": missing_dims,
        "reviewed_by": str(raw.get("reviewed_by") or "dialog-agent").strip()[:80],
        "independent_context": independent,
        "context_disclosure": disclosure,
        "disclaimer": SEMANTIC_REVIEW_DISCLAIMER,
        "script_digest": script_digest,
        "config_version": config_version,
        "report_version": report_version,
        "reviewed_at": utcnow(),
    }


def present_semantic_review(
    review: dict[str, Any] | None,
    *,
    current_script_digest: str,
    current_config_version: str,
    current_report_version: str,
) -> dict[str, Any] | None:
    if not isinstance(review, dict):
        return None
    out = dict(review)
    stale_reasons: list[str] = []
    if review.get("script_digest") and current_script_digest and review["script_digest"] != current_script_digest:
        stale_reasons.append("剧本正文已变更")
    if review.get("config_version") and current_config_version and review["config_version"] != current_config_version:
        stale_reasons.append("改编配置已变更")
    if review.get("report_version") and current_report_version and review["report_version"] != current_report_version:
        stale_reasons.append("原片拆解报告已变更")
    out["stale"] = bool(stale_reasons)
    out["stale_reasons"] = stale_reasons
    return out


def lock_project_script(
    slug: str,
    projects_root: Path | None = None,
    fixed_style_sentence: str | None = None,
) -> dict[str, Any]:
    with MANIFEST_LOCK:
        directory = project_dir(slug, projects_root)
        script = sandbox_path(directory, "01_script_pack.md")
        try:
            body = script.read_text(encoding="utf-8-sig")
        except FileNotFoundError as exc:
            raise ManifestError("01_script_pack.md does not exist") from exc
        if not has_script_body(body.splitlines()):
            raise ManifestError("01_script_pack.md has no script content")
        data = load_manifest(slug, projects_root)
        check_entry_a_lock_gate(directory, data, body)
        data["project"]["script_locked"] = True
        data["project"]["script_locked_at"] = utcnow()
        extracted = fixed_style_sentence.strip() if fixed_style_sentence is not None else extract_fixed_style_sentence(body)
        if extracted:
            data["project"]["fixed_style_sentence"] = extracted
        save_manifest(slug, data, projects_root)
        return data
