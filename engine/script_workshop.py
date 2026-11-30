"""Script Workshop V2.1: 3-step progressive co-creation, Entry A adaptation inheritance, blueprint anti-bypass gate, staleness detection, P0/P1 + 9-dim semantic review, and multi-act append."""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import tempfile
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .manifest import (
    MANIFEST_LOCK,
    REPO_ROOT,
    ManifestError,
    atomic_write_json,
    extract_fixed_style_sentence,
    has_script_body,
    load_manifest,
    lock_script,
    normalize_act_id,
    project_dir,
    sandbox_path,
    save_manifest,
    utcnow,
)
from .reference_breakdown import breakdown_report_version, list_reference_breakdowns, load_breakdown


_DRAFT_WRITE_LOCK = threading.RLock()


WORKSHOP_DIR = "script_workshop"
STATE_REL = f"{WORKSHOP_DIR}/state.json"
VERSIONS_REL = f"{WORKSHOP_DIR}/versions"
MAX_TEXT = 192 * 1024
TEMPLATE_PATH = REPO_ROOT / "skills/visual-storyboard-director/references/script-pack-template.md"
PLAYBOOK_PATH = REPO_ROOT / "skills/visual-storyboard-director/references/story-craft-playbook.md"
VISUAL_BIBLE_PATH = REPO_ROOT / "skills/visual-storyboard-director/references/visual-bible-starter.md"

_CHINESE_NUMS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}

ENTRY_A_SEMANTIC_DIMENSIONS: list[dict[str, str]] = [
    {"id": "opening_hook", "label": "开场是否建立明确的异常、冲突或悬念"},
    {"id": "mechanism_transfer", "label": "原片值得继承的叙事机制是否得到有效迁移"},
    {"id": "emotion_climax", "label": "情绪是否自然递进，高潮及情绪释放是否成立"},
    {"id": "character_motivation", "label": "角色行为是否符合其身份、关系及动机"},
    {"id": "plot_causality", "label": "关键事件、信息揭示、反转及结局是否因果自洽"},
    {"id": "original_expression", "label": "新故事是否具备独立的情节、对白及表达"},
    {"id": "config_adherence", "label": "是否遵守创作者已经确认的改编配置"},
    {"id": "ai_producibility", "label": "是否符合 AI 制片能力及制作成本要求"},
    {"id": "platform_fit", "label": "故事时长、对白密度和动作表达是否适配目标平台"},
]

MECHANICAL_CHECK_DISCLAIMER = (
    "机械检查仅核验结构完整性、编号引用、改编配置确认状态与锁本阶段边界，不等同于剧本故事优秀；"
    "剧作质量须结合 AI 9 维语义验收与创作者人工审阅。"
)

SEMANTIC_REVIEW_DISCLAIMER = (
    "AI 语义质量验收仅供参考，不等同于创作者最终批准，也不构成法律意义上的原创性认证。"
)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _outline_version(outline: dict[str, Any] | None) -> str:
    """Deterministic fingerprint of substantive outline content (excludes timestamps & lineage meta)."""
    if not isinstance(outline, dict):
        return ""
    canonical = {
        k: v
        for k, v in outline.items()
        if k not in {"updated_at", "lineage", "outline_version"}
    }
    return hashlib.sha256(json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".sw-", delete=False) as fh:
            tmp = Path(fh.name)
            fh.write(text.encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _read_script(root: Path) -> str:
    path = sandbox_path(root, "01_script_pack.md")
    if not path.is_file():
        return ""
    if path.stat().st_size > MAX_TEXT:
        raise ManifestError("剧本超过单次改稿长度，请按幕整理后重试。")
    return path.read_text(encoding="utf-8-sig")


def _write_script(root: Path, content: str) -> None:
    _atomic_write_text(sandbox_path(root, "01_script_pack.md"), content)


def _has_meaningful_body(text: str) -> bool:
    return has_script_body((text or "").splitlines())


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


def _parse_act_numbers(script_text: str, manifest: dict[str, Any]) -> list[int]:
    nums: set[int] = set()
    for key in (manifest.get("acts") or {}):
        norm = normalize_act_id(key)
        if norm and norm.isdigit():
            nums.add(int(norm))
    for line in (script_text or "").splitlines():
        if not line.lstrip().startswith("###"):
            continue
        m_num = re.search(r"第\s*0*(\d+)\s*[集幕]", line)
        if m_num:
            nums.add(int(m_num.group(1)))
            continue
        m_cn = re.search(r"第([一二三四五六七八九十])[集幕]", line)
        if m_cn and m_cn.group(1) in _CHINESE_NUMS:
            nums.add(_CHINESE_NUMS[m_cn.group(1)])
    return sorted(nums)


def next_act_id(script_text: str, manifest: dict[str, Any]) -> str:
    existing = _parse_act_numbers(script_text, manifest)
    nxt = (max(existing) + 1) if existing else (2 if manifest.get("project", {}).get("script_locked") else 1)
    return f"{nxt:02d}"


def _act_heading_matches(line: str, act_id: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("###"):
        return False
    target = int(normalize_act_id(act_id) or "1")
    m_num = re.search(r"第\s*0*(\d+)\s*[集幕]", stripped)
    if m_num and int(m_num.group(1)) == target:
        return True
    m_cn = re.search(r"第([一二三四五六七八九十])[集幕]", stripped)
    if m_cn and _CHINESE_NUMS.get(m_cn.group(1)) == target:
        return True
    if re.search(rf"\b(?:act|ep|e)0*{target}\b", stripped, re.I):
        return True
    return False


def _active_replica_context(root: Path) -> dict[str, Any] | None:
    from .reference_replica import replica_prompt_context

    return replica_prompt_context(root)


def _requires_blueprint_gate(root: Path, state: dict[str, Any], locked: bool) -> bool:
    """Entry A reskin/adaptation MUST pass Step 2 Story Blueprint confirmation; faithful & free/Entry B are exempt."""
    if locked:
        return False
    brief = state.get("brief") or {}
    if brief.get("mode") == "adaptation":
        return True
    rep = _active_replica_context(root)
    if rep and rep.get("enabled") and rep.get("profile") == "reskin":
        return True
    return False


def _compute_staleness(
    root: Path,
    state: dict[str, Any],
    script_text: str,
    locked: bool,
) -> dict[str, Any]:
    """Detect downstream staleness when breakdown report, adaptation config, or outline changes (never silently mutates)."""
    brief = state.get("brief") or {}
    rep = _active_replica_context(root)
    ref_file = (rep or {}).get("source_file") or brief.get("reference_file") or ""
    bd, _ = load_breakdown(root, ref_file) if ref_file else (None, "")
    cur_rep_ver = (bd.get("report_version") or breakdown_report_version(bd)) if bd else ""
    cur_cfg_ver = (rep or {}).get("config_version") or ""
    outline = state.get("outline") if isinstance(state.get("outline"), dict) else None
    cur_ol_ver = _outline_version(outline)
    ol_conf = state.get("outline_confirmation") if isinstance(state.get("outline_confirmation"), dict) else {}
    script_lin = state.get("script_lineage") if isinstance(state.get("script_lineage"), dict) else {}

    reasons: list[str] = []
    config_stale = False
    outline_stale = False
    script_stale = False

    if rep and rep.get("is_report_stale"):
        config_stale = True
        reasons.append(
            f"原片拆解报告已更新（最新 {cur_rep_ver}，改编配置基于旧版 {rep.get('report_version', '')}），请重新核对并确认改编配置。"
        )
    elif brief.get("mode") == "adaptation" and brief.get("source_report_version") and cur_rep_ver and brief["source_report_version"] != cur_rep_ver:
        config_stale = True
        reasons.append(
            f"原片拆解报告已更新（最新 {cur_rep_ver}，当前改编简报基于旧版 {brief['source_report_version']}），请复核改编设置。"
        )

    if outline:
        ol_lin = outline.get("lineage") if isinstance(outline.get("lineage"), dict) else {}
        ol_rep = str(ol_lin.get("report_version") or ol_conf.get("source_report_version") or "")
        ol_cfg = str(ol_lin.get("config_version") or ol_conf.get("source_config_version") or "")
        if ol_rep and cur_rep_ver and ol_rep != cur_rep_ver:
            outline_stale = True
            reasons.append("原片拆解报告已变更，当前故事蓝图可能已过期，请重新审核确认蓝图。")
        if ol_cfg and cur_cfg_ver and ol_cfg != cur_cfg_ver:
            outline_stale = True
            reasons.append("改编配置已变更，当前故事蓝图基于旧配置生成，请重新审核确认蓝图。")

    has_body = _has_meaningful_body(script_text)
    job = state.get("active_job") or {}
    has_candidate = job.get("kind") == "script" and job.get("status") == "ready" and bool(job.get("content"))
    if (has_body or has_candidate) and script_lin:
        sc_rep = str(script_lin.get("report_version") or "")
        sc_cfg = str(script_lin.get("config_version") or "")
        sc_ol = str(script_lin.get("outline_version") or "")
        if sc_rep and cur_rep_ver and sc_rep != cur_rep_ver:
            script_stale = True
            reasons.append("原片拆解报告已更新，当前剧本/候选稿与最新原片事实不一致，请审核决定是否修订。")
        if sc_cfg and cur_cfg_ver and sc_cfg != cur_cfg_ver:
            script_stale = True
            reasons.append("改编配置已更新，当前剧本/候选稿基于旧版改编配置撰写，请重新审核（不会自动覆盖原稿）。")
        if sc_ol and cur_ol_ver and sc_ol != cur_ol_ver:
            script_stale = True
            reasons.append("故事蓝图已更新，当前剧本/候选稿基于旧蓝图撰写，请复核同步。")

    has_stale = config_stale or outline_stale or script_stale
    if locked and has_stale:
        reasons.append("当前剧目已锁本，已锁定正文与分幕资产受保护不会被覆盖或自动解锁。")

    return {
        "has_stale": has_stale,
        "config_stale": config_stale,
        "outline_stale": outline_stale,
        "script_stale": script_stale,
        "reasons": reasons,
        "current_report_version": cur_rep_ver,
        "current_config_version": cur_cfg_ver,
        "current_outline_version": cur_ol_ver,
        "locked_protected": bool(locked and has_stale),
    }


def _is_outline_confirmed_current(
    state: dict[str, Any],
    staleness: dict[str, Any],
) -> bool:
    outline = state.get("outline")
    if not isinstance(outline, dict):
        return False
    conf = state.get("outline_confirmation")
    if not isinstance(conf, dict) or not conf.get("confirmed"):
        return False
    if conf.get("confirmed_outline_version") != _outline_version(outline):
        return False
    if staleness.get("outline_stale") or staleness.get("config_stale"):
        return False
    return True


def _build_entry_a_context(
    root: Path,
    state: dict[str, Any],
    script_text: str,
    locked: bool,
) -> dict[str, Any] | None:
    rep = _active_replica_context(root)
    brief = state.get("brief") or {}
    requires_bp = _requires_blueprint_gate(root, state, locked)
    if not requires_bp and not (rep and rep.get("enabled")) and brief.get("mode") != "adaptation":
        return None
    staleness = _compute_staleness(root, state, script_text, locked)
    bp_confirmed = _is_outline_confirmed_current(state, staleness)
    mech_conflicts = list(((rep or {}).get("linkage_check") or {}).get("mechanical", {}).get("conflicts") or [])
    return {
        "active": True,
        "requires_blueprint_gate": requires_bp,
        "profile": (rep or {}).get("profile") or ("reskin" if brief.get("mode") == "adaptation" else "original"),
        "has_replica_config": bool(rep and rep.get("enabled")),
        "config_confirmed": bool((rep or {}).get("is_confirmed_current")) if (rep and rep.get("enabled")) else True,
        "config_stale": bool(staleness.get("config_stale")),
        "blueprint_confirmed": bp_confirmed,
        "blocking_linkage_conflicts": mech_conflicts,
        "decision_ids": [
            did for did, sel in ((rep or {}).get("decision_selections") or {}).items()
            if isinstance(sel, dict) and sel.get("action") not in {"", "unconfirmed"}
        ],
        "report_version": staleness.get("current_report_version") or "",
        "config_version": staleness.get("current_config_version") or "",
    }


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


def validate_script_pack(
    content: str,
    *,
    mode: str = "original",
    target_act: str = "01",
    locked_prefix: str = "",
    entry_a_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run hard P0 checks (including pre-lock boundary & Entry A deterministic gates) and soft P1 advisories."""
    text = (content or "").strip()
    p0: list[dict[str, str]] = []
    p1: list[dict[str, str]] = []

    if not _has_meaningful_body(text):
        p0.append({"code": "EMPTY_BODY", "message": "缺少可读的剧本正文内容。"})
        return {
            "ok": False,
            "p0": p0,
            "p1": p1,
            "stats": {"actors": 0, "spaces": 0, "props": 0},
            "mechanical_disclaimer": MECHANICAL_CHECK_DISCLAIMER,
        }

    fixed_style = extract_fixed_style_sentence(text)
    asset_style = extract_asset_style_sentence(text)
    if not fixed_style:
        p0.append({"code": "MISSING_FIXED_STYLE", "message": "缺少确切的「全片固定风格句：」。"})
    if not asset_style:
        p0.append({"code": "MISSING_ASSET_STYLE", "message": "缺少确切的「纯灰底资产风格句：」。"})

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
        if not re.search(r"(?:跨幕\s*4\s*维交接|交接维度|上一(?:集|幕)末镜)", added_tail):
            p0.append({"code": "MISSING_HANDOFF_4D", "message": "追加第 N≥2 幕必须包含「跨幕 4 维交接卡」（妆容余韵/情绪弧/站坐位/道具状态）。"})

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

    # Soft P1 advisories (non-blocking)
    if len(actor_ids) > 3:
        p1.append({"code": "TOO_MANY_ACTORS", "message": f"当前出现 {len(actor_ids)} 个角色编码，建议做人物减法收敛至 1–2 主角 + 1 功能对手以降低 AI 跨镜一致性成本。"})
    if len(space_ids) > 2:
        p1.append({"code": "TOO_MANY_SPACES", "message": f"当前出现 {len(space_ids)} 个空间编码，建议收敛为 1–2 个强氛围独立单空间。"})
    if "黄金 3 秒" not in text and "黄金3秒" not in text:
        p1.append({"code": "MISSING_HOOK_3S", "message": "建议显式写明「黄金 3 秒钩子（视觉 + 听觉）」，提升开场抓人速度。"})
    if mode == "adaptation" and not re.search(r"(?:改编对照|留骨架|换血肉|原片节拍|叙事功能)", text):
        p1.append({"code": "MISSING_ADAPTATION_TABLE", "message": "对标改编模式建议补充第 4 章《参考视频改编对照与确认记录》，清晰对照继承机制与原创替换。"})
    long_dialogue = any(
        len(line.strip()) > 90 and ("「" in line or "“" in line or "：" in line) and not line.strip().startswith(("|", ">", "- **全片"))
        for line in text.splitlines()
    )
    if long_dialogue:
        p1.append({"code": "LONG_DIALOGUE", "message": "检测到较长对白行，建议精简口语并把至少 30% 信息转为动作、眼神与道具潜台词。"})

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
    if not state_path.is_file() and not rep_path.is_file():
        return
    state = _read_state(root, manifest, script_text)
    requires_bp = _requires_blueprint_gate(root, state, False)
    ctx = _build_entry_a_context(root, state, script_text, False)
    if requires_bp and ctx:
        if ctx.get("has_replica_config") and not ctx.get("config_confirmed"):
            raise ManifestError("锁本被拦截：入口 A 原创二创的改编配置尚未经创作者确认，请先确认配置。")
        if ctx.get("config_stale"):
            raise ManifestError("锁本被拦截：原片拆解报告已更新，当前改编配置已过期，请先重新确认配置与蓝图。")
        if ctx.get("blocking_linkage_conflicts"):
            raise ManifestError("锁本被拦截：改编配置存在未解决的硬性联动冲突。")
        if not ctx.get("blueprint_confirmed"):
            raise ManifestError("锁本被拦截：入口 A 原创二创必须先完成并确认 Step 2 故事蓝图，严禁绕过蓝图直接锁本。")
    # Pre-lock hard boundary check (no storyboard / generation prompt leaks in 01_script_pack.md)
    qa = validate_script_pack(
        script_text,
        mode="adaptation" if requires_bp else state["brief"].get("mode", "original"),
        entry_a_context=ctx,
    )
    boundary_errors = [item["message"] for item in qa["p0"] if item["code"] in {"PRELOCK_STORYBOARD_LEAK", "PRELOCK_PROMPT_LEAK"}]
    if boundary_errors:
        raise ManifestError("锁本被拦截：" + "；".join(boundary_errors))


def _normalize_semantic_review(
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


def _present_semantic_review(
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


def diff_texts(before: str, after: str, from_label: str = "当前稿", to_label: str = "候选稿") -> list[dict[str, str]]:
    """Return structured line diff entries for clean UI rendering."""
    diff_lines = list(
        difflib.unified_diff(
            (before or "").splitlines(),
            (after or "").splitlines(),
            fromfile=from_label,
            tofile=to_label,
            lineterm="",
            n=2,
        )
    )
    rows: list[dict[str, str]] = []
    for line in diff_lines[:600]:
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("@@"):
            rows.append({"kind": "hunk", "text": line})
        elif line.startswith("+"):
            rows.append({"kind": "add", "text": line[1:]})
        elif line.startswith("-"):
            rows.append({"kind": "del", "text": line[1:]})
        else:
            rows.append({"kind": "ctx", "text": line[1:] if line.startswith(" ") else line})
    return rows


def _extract_section_span(content: str, scope: str) -> tuple[int, int] | None:
    """Locate line indices [start, end) of a markdown section for guarded local revision."""
    lines = content.splitlines(keepends=True)
    if scope == "full":
        return (0, len(lines))

    if scope.startswith("act:"):
        act_id = normalize_act_id(scope.split(":", 1)[1]) or "01"
        start = next((i for i, ln in enumerate(lines) if _act_heading_matches(ln, act_id)), None)
        if start is None:
            return None
        end = len(lines)
        for i in range(start + 1, len(lines)):
            if re.match(r"^#{2,3}\s+", lines[i]):
                end = i
                break
        return (start, end)

    patterns = {
        "style": r"^##\s*(?:1\.|定调卡)",
        "cast_space": r"^##\s*(?:2\.|人物)",
        "adaptation_table": r"^##\s*(?:4\.|.*改编对照)",
    }
    pat = patterns.get(scope)
    if not pat:
        return None
    start = next((i for i, ln in enumerate(lines) if re.search(pat, ln.strip())), None)
    if start is None:
        return None
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"^##\s+", lines[i]):
            end = i
            break
    return (start, end)


def _splice_section(content: str, scope: str, replacement: str) -> str:
    if scope == "full":
        return replacement.strip() + "\n"
    span = _extract_section_span(content, scope)
    if span is None:
        return content.rstrip() + "\n\n" + replacement.strip() + "\n"
    lines = content.splitlines(keepends=True)
    start, end = span
    prefix = "".join(lines[:start])
    suffix = "".join(lines[end:])
    body = replacement.strip() + "\n\n"
    return (prefix + body + suffix.lstrip("\n")).rstrip() + "\n"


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


def _normalize_brief(raw: dict[str, Any], *, script_locked: bool, nxt_act: str) -> dict[str, Any]:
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
        act_count = max(1, min(20, int(raw.get("act_count") or 1)))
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


def _normalize_outline(raw: dict[str, Any]) -> dict[str, Any]:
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
    outline["outline_version"] = _outline_version(outline)
    return outline


def _read_state(root: Path, manifest: dict[str, Any], script_text: str) -> dict[str, Any]:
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
    brief = _normalize_brief(saved_brief, script_locked=locked, nxt_act=nxt)
    has_body = _has_meaningful_body(script_text)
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
        "semantic_review": loaded.get("semantic_review") if isinstance(loaded.get("semantic_review"), dict) else None,
        "versions": loaded.get("versions") if isinstance(loaded.get("versions"), list) else [],
        "active_job": loaded.get("active_job") if isinstance(loaded.get("active_job"), dict) else None,
    }


def _save_state(root: Path, state: dict[str, Any]) -> None:
    sandbox_path(root, WORKSHOP_DIR).mkdir(parents=True, exist_ok=True)
    atomic_write_json(sandbox_path(root, STATE_REL), state)


def _record_version(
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
    digest = _digest(content)
    if versions:
        last_path = sandbox_path(root, versions[-1]["file"])
        if last_path.is_file() and _digest(last_path.read_text(encoding="utf-8")) == digest:
            return versions[-1]
    next_num = max((int(v["version_id"][1:]) for v in versions), default=0) + 1
    vid = f"v{next_num:03d}"
    rel = f"{VERSIONS_REL}/{vid}.md"
    _atomic_write_text(sandbox_path(root, rel), content)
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


def _build_handoff(
    root: Path,
    slug: str,
    project: dict[str, Any],
    state: dict[str, Any],
    stage: str,
) -> str:
    brief = state.get("brief") or {}
    rep = _active_replica_context(root)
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


def _latest_saved_draft(root, state):
    for version in reversed(state["versions"]):
        try:
            content = sandbox_path(root, version["file"]).read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            continue
        if _has_meaningful_body(content):
            return {"version_id": version["version_id"], "content": content}
    return None


def _reader_sources(root, state, script_text):
    job = state.get("active_job") or {}
    candidate = job.get("content") if job.get("kind") == "script" and job.get("status") == "ready" else None
    saved = None
    if not candidate and not _has_meaningful_body(script_text):
        saved = _latest_saved_draft(root, state)
    return candidate or (saved or {}).get("content"), saved


def _reader_snapshot(state, script_text, locked, candidate):
    versions = state["versions"]

    def describe(text, fallback):
        digest = _digest(text)
        record = next((v for v in reversed(versions) if v.get("digest") == digest), {})
        return {"version": record.get("version_id") or fallback, "digest": digest}

    formal = describe(script_text, "正文") if _has_meaningful_body(script_text) else None
    draft = describe(candidate, "候选稿") if candidate else None
    job = state.get("active_job") or {}
    key = [locked, _digest(script_text), draft, job.get("job_id"), job.get("status"),
           versions[-1]["version_id"] if versions else ""]
    return {"formal": formal, "candidate": draft, "key": _digest(json.dumps(key, sort_keys=True))}


@contextmanager
def _draft_write_lock(root):
    with _DRAFT_WRITE_LOCK:
        yield


def _present_workshop(root: Path, slug: str, manifest: dict[str, Any], state: dict[str, Any], script_text: str) -> dict[str, Any]:
    job = dict(state.get("active_job") or {})
    if job.get("status") == "running":
        job = {"status": "idle", "message": "旧版后台生成任务已下线，请通过对话 AI 接力。"}
        state["active_job"] = job
        _save_state(root, state)

    locked = bool(manifest["project"].get("script_locked"))
    brief = state["brief"]
    staleness = _compute_staleness(root, state, script_text, locked)
    requires_bp = _requires_blueprint_gate(root, state, locked)
    bp_confirmed = _is_outline_confirmed_current(state, staleness)
    entry_a_ctx = _build_entry_a_context(root, state, script_text, locked)
    rep_ctx = _active_replica_context(root)

    validation = validate_script_pack(
        script_text,
        mode="adaptation" if (requires_bp or (brief.get("reference_file") and not locked and brief.get("mode") == "adaptation")) else "original",
        target_act=brief.get("target_act", "01"),
        entry_a_context=entry_a_ctx,
    ) if _has_meaningful_body(script_text) else {
        "ok": False,
        "p0": [],
        "p1": [],
        "stats": {"actors": 0, "spaces": 0, "props": 0},
        "mechanical_disclaimer": MECHANICAL_CHECK_DISCLAIMER,
    }

    candidate_content = job.get("content") if job.get("kind") == "script" else ""
    candidate_validation = None
    candidate_diff = None
    outdated = False
    if candidate_content:
        outdated = bool(job.get("base_digest")) and _digest(script_text) != job.get("base_digest")
        candidate_validation = validate_script_pack(
            candidate_content,
            mode=brief.get("mode", "original"),
            target_act=brief.get("target_act", "01"),
            locked_prefix=script_text if locked and brief.get("mode") == "append_act" else "",
            entry_a_context=entry_a_ctx,
        )
        candidate_diff = diff_texts(script_text, candidate_content, "当前剧本", "新候选稿")

    reader_candidate, saved = _reader_sources(root, state, script_text)
    ref_dir = root / "reference"
    ref_videos = [
        {"name": p.name, "file": f"reference/{p.name}"}
        for p in sorted(ref_dir.iterdir())
        if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}
    ] if ref_dir.is_dir() else []

    active_digest = _digest(candidate_content or script_text) if (candidate_content or _has_meaningful_body(script_text)) else ""
    sem_review = _present_semantic_review(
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
        "existing_acts": [f"{n:02d}" for n in _parse_act_numbers(script_text, manifest)],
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
        "semantic_review": sem_review,
        "semantic_dimensions": ENTRY_A_SEMANTIC_DIMENSIONS,
        "versions": state.get("versions") or [],
        "active_job": {
            **{k: v for k, v in job.items() if k != "base_digest"},
            "outdated": outdated,
        } if job else {"status": "idle"},
        "validation": validation,
        "candidate_validation": candidate_validation,
        "reader": _reader_snapshot(state, script_text, locked, reader_candidate),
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
        script_text = _read_script(root)
        state = _read_state(root, manifest, script_text)
        return _present_workshop(root, slug, manifest, state, script_text)


def _read_guide(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig") if path.is_file() else ""


def _unfence(text: str) -> str:
    raw = (text or "").strip()
    m = re.fullmatch(r"```(?:markdown|md)?\s*\n(.*)\n```", raw, re.S | re.I)
    return m.group(1).strip() if m else raw


def _attach_outline_lineage(root: Path, state: dict[str, Any], normalized: dict[str, Any]) -> None:
    staleness = _compute_staleness(root, state, "", False)
    normalized["lineage"] = {
        "report_version": staleness["current_report_version"],
        "config_version": staleness["current_config_version"],
    }
    new_ver = normalized["outline_version"]
    prev_conf = state.get("outline_confirmation") or {}
    if not (
        prev_conf.get("confirmed")
        and prev_conf.get("confirmed_outline_version") == new_ver
        and prev_conf.get("source_report_version") == staleness["current_report_version"]
        and prev_conf.get("source_config_version") == staleness["current_config_version"]
    ):
        state["outline_confirmation"] = {
            "confirmed": False,
            "confirmed_at": "",
            "confirmed_outline_version": "",
            "source_report_version": staleness["current_report_version"],
            "source_config_version": staleness["current_config_version"],
        }


def save_outline_direct(slug: str, raw_outline: dict[str, Any], *, projects_root: Path | None = None) -> dict[str, Any]:
    """Save or update Step 2 structured outline (from Darkroom UI or Antigravity/Agent CLI)."""
    root = project_dir(slug, projects_root)
    normalized = _normalize_outline(raw_outline)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        script_text = _read_script(root)
        state = _read_state(root, manifest, script_text)
        _attach_outline_lineage(root, state, normalized)
        state["outline"] = normalized
        if state["step"] < 2:
            state["step"] = 2
        if (state.get("active_job") or {}).get("kind") == "outline":
            state["active_job"] = {"status": "idle", "message": "故事蓝图已保存，请审阅并确认蓝图后再写剧本。"}
        _save_state(root, state)
        return _present_workshop(root, slug, manifest, state, script_text)


def confirm_outline_direct(slug: str, *, projects_root: Path | None = None) -> dict[str, Any]:
    """Explicit creator confirmation of Step 2 Story Blueprint (required before Step 3 in Entry A adaptation)."""
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        locked = bool(manifest["project"].get("script_locked"))
        script_text = _read_script(root)
        state = _read_state(root, manifest, script_text)
        outline = state.get("outline")
        if not isinstance(outline, dict):
            raise ManifestError("尚未保存故事蓝图，无法确认。")
        rep = _active_replica_context(root)
        if rep and rep.get("enabled") and rep.get("profile") == "reskin":
            if not rep.get("is_confirmed_current"):
                raise ManifestError("请先在改编决策面板确认最新的改编配置，再确认故事蓝图。")
            if rep.get("is_report_stale"):
                raise ManifestError("原片拆解报告已更新，请先核对并重新确认改编配置，再确认故事蓝图。")
            mech_conflicts = ((rep.get("linkage_check") or {}).get("mechanical") or {}).get("conflicts") or []
            if mech_conflicts:
                raise ManifestError("改编配置存在未解决的硬性联动冲突，请先修正后再确认蓝图。")

        staleness = _compute_staleness(root, state, script_text, locked)
        ol_ver = _outline_version(outline)
        outline["outline_version"] = ol_ver
        outline["lineage"] = {
            "report_version": staleness["current_report_version"],
            "config_version": staleness["current_config_version"],
        }
        state["outline"] = outline
        state["outline_confirmation"] = {
            "confirmed": True,
            "confirmed_at": utcnow(),
            "confirmed_outline_version": ol_ver,
            "source_report_version": staleness["current_report_version"],
            "source_config_version": staleness["current_config_version"],
        }
        state["step"] = 2
        _save_state(root, state)
        return _present_workshop(root, slug, manifest, state, script_text)


def save_semantic_review_direct(
    slug: str,
    review_payload: dict[str, Any],
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Save AI's Entry A 9-dimension semantic quality review (advisory, never auto-locks or overrides creator)."""
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        locked = bool(manifest["project"].get("script_locked"))
        script_text = _read_script(root)
        state = _read_state(root, manifest, script_text)
        job = state.get("active_job") or {}
        candidate = job.get("content") if job.get("kind") == "script" and job.get("status") == "ready" else ""
        target_text = candidate or script_text
        if not _has_meaningful_body(target_text):
            raise ManifestError("当前尚无可供验收的剧本或候选稿。")
        staleness = _compute_staleness(root, state, script_text, locked)
        normalized = _normalize_semantic_review(
            review_payload,
            script_digest=_digest(target_text),
            config_version=staleness["current_config_version"],
            report_version=staleness["current_report_version"],
        )
        state["semantic_review"] = normalized
        _save_state(root, state)
        return _present_workshop(root, slug, manifest, state, script_text)


def save_script_draft_direct(
    slug: str,
    content: str,
    *,
    summary: str = "Agent / 手动提交候选稿",
    scope: str = "full",
    append_act: str | None = None,
    accept: bool = False,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Validate, snapshot, and publish a script draft (enforces Entry A blueprint gate & pre-lock boundary)."""
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK, _draft_write_lock(root):
        manifest = load_manifest(slug, projects_root)
        locked = bool(manifest["project"].get("script_locked"))
        current = _read_script(root)
        state = _read_state(root, manifest, current)
        mode = "append_act" if (locked or append_act) else state["brief"].get("mode", "original")
        target_act = normalize_act_id(append_act) if append_act else state["brief"].get("target_act", "01")
        if locked and mode != "append_act":
            raise ManifestError("剧本已锁本，请以追加新幕模式提交后续分幕。")

        requires_bp = _requires_blueprint_gate(root, state, locked)
        staleness = _compute_staleness(root, state, current, locked)
        entry_a_ctx = _build_entry_a_context(root, state, current, locked)
        if requires_bp and mode != "append_act":
            if entry_a_ctx and entry_a_ctx.get("has_replica_config") and not entry_a_ctx.get("config_confirmed"):
                raise ManifestError("原创���创必须先由创作者确认改编配置，再生成 Step 3 完整剧本。")
            if entry_a_ctx and entry_a_ctx.get("config_stale"):
                raise ManifestError("原片拆解报告已更新，当前改编配置已过期，请先重新确认配置与蓝图。")
            if not _is_outline_confirmed_current(state, staleness):
                raise ManifestError("原创二创必须先完成并确认 Step 2 故事蓝图，严禁绕过蓝图直接生成 Step 3 完整剧本。")

        cleaned = _unfence(content)
        if mode == "append_act":
            if current.strip() and not cleaned.startswith(current.rstrip()):
                candidate = current.rstrip() + "\n\n---\n\n" + cleaned + "\n"
            else:
                candidate = cleaned + "\n"
        else:
            candidate = cleaned + "\n"
        qa = validate_script_pack(
            candidate,
            mode="adaptation" if (requires_bp and mode != "append_act") else mode,
            target_act=target_act or "02",
            locked_prefix=current if mode == "append_act" else "",
            entry_a_context=entry_a_ctx if mode != "append_act" else None,
        )
        if not qa["ok"]:
            missing = "；".join(item["message"] for item in qa["p0"])
            raise ManifestError(f"剧本未通过制片必检：{missing}")
        ver = _record_version(root, state, candidate, source="agent", scope=scope, summary=summary, qa=qa)
        state["step"] = 3
        state["script_lineage"] = {
            "report_version": staleness["current_report_version"],
            "config_version": staleness["current_config_version"],
            "outline_version": staleness["current_outline_version"],
            "script_digest": _digest(candidate),
        }
        if accept:
            _write_script(root, candidate)
            extracted = extract_fixed_style_sentence(candidate)
            if extracted and (not locked or not manifest["project"].get("fixed_style_sentence")):
                manifest["project"]["fixed_style_sentence"] = extracted
                save_manifest(slug, manifest, projects_root)
            state["active_job"] = {
                "job_id": str(uuid.uuid4()),
                "kind": "script",
                "status": "accepted",
                "message": f"已采纳版本 {ver['version_id']} 并写入剧本。",
                "version_id": ver["version_id"],
            }
            current = candidate
        else:
            state["active_job"] = {
                "job_id": str(uuid.uuid4()),
                "kind": "script",
                "status": "ready",
                "message": f"新候选稿 {ver['version_id']} 已通过 P0 体检，请在暗房比对差异后采纳。",
                "content": candidate,
                "base_digest": _digest(current),
                "scope": scope,
                "version_id": ver["version_id"],
            }
        _save_state(root, state)
        return _present_workshop(root, slug, manifest, state, current)


def _leave_replica(root: Path, state: dict[str, Any]) -> None:
    from .reference_replica import disable_replica

    disable_replica(root)
    if (state.get("active_job") or {}).get("source") == "replica":
        state["active_job"] = None


def workshop_action(payload: dict[str, Any], projects_root: Path | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ManifestError("剧本工坊请求无效。")
    slug = payload.get("project")
    action = payload.get("action")
    if not isinstance(slug, str) or not slug.strip():
        raise ManifestError("请选择剧目。")
    root = project_dir(slug, projects_root)

    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        locked = bool(manifest["project"].get("script_locked"))
        script_text = _read_script(root)
        state = _read_state(root, manifest, script_text)
        nxt = next_act_id(script_text, manifest)

        if action == "confirm_reader_version":
            with _draft_write_lock(root):
                manifest = load_manifest(slug, projects_root)
                locked = bool(manifest["project"].get("script_locked"))
                script_text = _read_script(root)
                state = _read_state(root, manifest, script_text)
                candidate, _ = _reader_sources(root, state, script_text)
                reader = _reader_snapshot(state, script_text, locked, candidate)
                chosen = reader["candidate"] or reader["formal"]
                job = state.get("active_job") or {}
                if (not chosen or reader["key"] != payload.get("key") or chosen["digest"] != payload.get("digest")
                        or job.get("status") == "running" or (locked and not candidate)
                        or (candidate and job.get("base_digest") and job["base_digest"] != _digest(script_text))):
                    return {"changed": True, "message": "剧本状态已更新，请重新查看后定稿。"}
                entry_a_ctx = _build_entry_a_context(root, state, script_text, locked)
                if not locked and _requires_blueprint_gate(root, state, locked):
                    staleness = _compute_staleness(root, state, script_text, locked)
                    if not _is_outline_confirmed_current(state, staleness):
                        return {"blocked": True, "message": "原创二创必须先确认 Step 2 故事蓝图，不能绕过蓝图直接定稿锁本。"}
                if candidate:
                    qa = validate_script_pack(
                        candidate,
                        mode="append_act" if locked else state["brief"]["mode"],
                        target_act=state["brief"]["target_act"],
                        locked_prefix=script_text if locked else "",
                        entry_a_context=entry_a_ctx if not locked else None,
                    )
                    if not qa["ok"]:
                        return {"blocked": True, "message": "请先补齐候选稿：" + "；".join(i["message"] for i in qa["p0"])}
                    if locked and not candidate.startswith(script_text.rstrip()):
                        return {"blocked": True, "message": "追加稿改变了已锁正文，请重新核对。"}
                    _write_script(root, candidate)
                try:
                    if not locked:
                        lock_script(slug, projects_root)
                except Exception:
                    if candidate:
                        _write_script(root, script_text)
                    raise
                if candidate:
                    state["active_job"] = {"kind": "script", "status": "accepted", "version_id": chosen["version"]}
                state["step"] = 3
                _save_state(root, state)
                return {"confirmed": True, "version": chosen["version"]}

        if action == "set_step":
            step = max(1, min(3, int(payload.get("step") or 1)))
            if step == 3 and _requires_blueprint_gate(root, state, locked):
                staleness = _compute_staleness(root, state, script_text, locked)
                if not _is_outline_confirmed_current(state, staleness):
                    raise ManifestError("原创二创必须先完成并确认 Step 2 故事蓝图，不可直接跳转进入 Step 3 完整剧本。")
            state["step"] = step
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, script_text)

        if action == "save_brief":
            state["brief"] = _normalize_brief(payload.get("brief") or {}, script_locked=locked, nxt_act=nxt)
            if payload.get("disable_replica") is True:
                _leave_replica(root, state)
                state["free_reference"] = str(payload.get("reference") or "")
            if payload.get("step"):
                target_step = max(1, min(3, int(payload["step"])))
                if target_step == 3 and _requires_blueprint_gate(root, state, locked):
                    staleness = _compute_staleness(root, state, script_text, locked)
                    if not _is_outline_confirmed_current(state, staleness):
                        raise ManifestError("原创二创必须先完成并确认 Step 2 故事蓝图，不可直接跳过进入 Step 3。")
                state["step"] = target_step
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, script_text)

        if action == "prefill_from_ref":
            ref_file = str(payload.get("reference") or "").strip()
            direction_id = str(payload.get("direction_id") or "").strip()
            if not ref_file:
                raise ManifestError("请选择已完成拆解的对标原片。")
            breakdown, _ = load_breakdown(root, ref_file)
            if breakdown is None:
                raise ManifestError("请先完成这部原片的结构化拆解。")
            blueprint = breakdown.get("adaptation_blueprint") or {}
            directions = blueprint.get("directions") or []
            chosen = next((d for d in directions if d.get("id") == direction_id), None) or (directions[0] if directions else {})
            brief = dict(state["brief"])
            brief["mode"] = "append_act" if locked else "adaptation"
            brief["reference_file"] = ref_file
            brief["direction_id"] = str(chosen.get("id") or "")
            brief["source_report_version"] = breakdown.get("report_version") or breakdown_report_version(breakdown)
            brief["premise"] = str(chosen.get("one_line_new_story") or chosen.get("premise") or chosen.get("title") or brief.get("premise") or "")
            brief["keep_items"] = list(chosen.get("inherited_mechanisms") or chosen.get("keep") or blueprint.get("keep_skeleton") or [])
            brief["swap_items"] = {
                "theme": " / ".join(chosen.get("major_original_changes") or chosen.get("swap") or blueprint.get("swap_dimensions") or []),
                "characters": str(chosen.get("core_characters_relations") or ""),
                "space": str(chosen.get("target_space") or ""),
                "prop": str(chosen.get("core_prop") or ""),
                "hook_idea": str(chosen.get("hook_idea") or ""),
            }
            brief["apply_subtraction"] = True
            state["brief"] = _normalize_brief(brief, script_locked=locked, nxt_act=nxt)
            state["step"] = 1
            _leave_replica(root, state)
            state["free_reference"] = ref_file
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, script_text)

        if action == "save_outline":
            normalized = _normalize_outline(payload.get("outline") or {})
            _attach_outline_lineage(root, state, normalized)
            state["outline"] = normalized
            state["step"] = 2
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, script_text)

        if action == "confirm_outline":
            return confirm_outline_direct(slug, projects_root=projects_root)

        if action == "save_semantic_review":
            review_payload = payload.get("review") if isinstance(payload.get("review"), dict) else payload
            return save_semantic_review_direct(slug, review_payload, projects_root=projects_root)

        if action == "read_version":
            record = next((v for v in state["versions"] if v["version_id"] == payload.get("version_id")), None)
            if not record:
                raise ManifestError("找不到这版剧本。")
            return {"version_id": record["version_id"], "content": sandbox_path(root, record["file"]).read_text(encoding="utf-8-sig")}

        if action == "save_candidate_edit":
            job = state.get("active_job") or {}
            if locked or job.get("status") == "running":
                raise ManifestError("剧本已锁定或正在生成，请重新查看当前稿件。")
            if job.get("kind") == "script" and job.get("status") == "ready":
                same_source = job.get("job_id") == payload.get("job_id") and job.get("base_digest") == _digest(script_text)
            else:
                saved = _latest_saved_draft(root, state)
                same_source = saved and saved["version_id"] == payload.get("version_id") and not _has_meaningful_body(script_text)
            if not same_source:
                raise ManifestError("稿件已有更新，你输入的文字仍在编辑框中，请复制后对照最新版本。")
            content = payload.get("content")
            if not isinstance(content, str) or not content.strip() or len(content.encode("utf-8")) > MAX_TEXT:
                raise ManifestError("请填写剧本，单份修改稿最多 192 KB。")
            entry_a_ctx = _build_entry_a_context(root, state, script_text, locked)
            qa = validate_script_pack(content, mode=state["brief"]["mode"], target_act=state["brief"]["target_act"], entry_a_context=entry_a_ctx)
            version = _record_version(root, state, content, source="manual-candidate", summary="手动修改的草稿", qa=qa)
            state["active_job"] = {"kind": "script", "status": "ready", "job_id": str(uuid.uuid4()),
                                   "content": content, "scope": job.get("scope") or "full", "base_digest": _digest(script_text),
                                   "version_id": version["version_id"], "message": "修改稿已保存。"}
            state["step"] = 3
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, script_text)

        if action == "accept_candidate":
            job = state.get("active_job") or {}
            expected_id = str(payload.get("job_id") or "")
            if job.get("kind") != "script" or job.get("job_id") != expected_id or job.get("status") != "ready":
                raise ManifestError("当前没有可采纳的候选剧本，请刷新后重试。")
            if job.get("base_digest") and _digest(script_text) != job.get("base_digest"):
                raise ManifestError("当前剧本已被手动���改，请以最新剧本重新生成或手动合并。")
            if not locked and _requires_blueprint_gate(root, state, locked):
                staleness = _compute_staleness(root, state, script_text, locked)
                if not _is_outline_confirmed_current(state, staleness):
                    raise ManifestError("原创二创必须先确认最新的 Step 2 故事蓝图，才能采纳完整剧本。")
            candidate = str(job.get("content") or "")
            entry_a_ctx = _build_entry_a_context(root, state, script_text, locked)
            qa = validate_script_pack(
                candidate,
                mode=state["brief"].get("mode", "original"),
                target_act=state["brief"].get("target_act", "01"),
                locked_prefix=script_text if locked and state["brief"].get("mode") == "append_act" else "",
                entry_a_context=entry_a_ctx if not locked else None,
            )
            if not qa["ok"]:
                raise ManifestError("候选稿未通过 P0 必检：" + "；".join(item["message"] for item in qa["p0"]))
            if _has_meaningful_body(script_text):
                _record_version(root, state, script_text, source="backup", summary="采纳前自动备份")
            _write_script(root, candidate)
            _record_version(root, state, candidate, source="accepted", scope=str(job.get("scope") or "full"), summary="已采纳定稿", qa=qa)
            staleness = _compute_staleness(root, state, candidate, locked)
            state["script_lineage"] = {
                "report_version": staleness["current_report_version"],
                "config_version": staleness["current_config_version"],
                "outline_version": staleness["current_outline_version"],
                "script_digest": _digest(candidate),
            }
            extracted = extract_fixed_style_sentence(candidate)
            if extracted and (not locked or not manifest["project"].get("fixed_style_sentence")):
                manifest["project"]["fixed_style_sentence"] = extracted
                save_manifest(slug, manifest, projects_root)
            job.update(status="accepted", message="已采用这版剧本，可以审阅并锁本（或继续推进下一幕）。")
            job.pop("content", None)
            state["active_job"] = job
            state["step"] = 3
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, candidate)

        if action == "restore_version":
            if locked:
                raise ManifestError("剧本已锁本，为保护前幕不可直接回退覆盖整本；可在追加新幕流程中迭代后续分幕。")
            vid = str(payload.get("version_id") or "").strip()
            rec = next((v for v in (state.get("versions") or []) if v.get("version_id") == vid), None)
            if not rec:
                raise ManifestError("找不到指定的历史剧本版本。")
            ver_path = sandbox_path(root, rec["file"])
            if not ver_path.is_file():
                raise ManifestError("该历史版本文件已缺失。")
            restored = ver_path.read_text(encoding="utf-8")
            if _has_meaningful_body(script_text):
                _record_version(root, state, script_text, source="backup", summary=f"回退到 {vid} 前备份")
            _write_script(root, restored)
            extracted = extract_fixed_style_sentence(restored)
            if extracted:
                manifest["project"]["fixed_style_sentence"] = extracted
                save_manifest(slug, manifest, projects_root)
            state["active_job"] = {"status": "idle", "message": f"已恢复历史版本 {vid}。"}
            state["step"] = 3
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, restored)

        if action == "diff_versions":
            left_id = str(payload.get("left_version") or "").strip()
            right_id = str(payload.get("right_version") or "current").strip()

            def _load_side(token: str) -> tuple[str, str]:
                if token == "current":
                    return "当前剧本", script_text
                if token == "candidate":
                    return "当前候选稿", str((state.get("active_job") or {}).get("content") or "")
                rec = next((v for v in (state.get("versions") or []) if v.get("version_id") == token), None)
                if not rec:
                    raise ManifestError(f"找不到版本 {token}。")
                return token, sandbox_path(root, rec["file"]).read_text(encoding="utf-8")

            l_label, l_text = _load_side(left_id)
            r_label, r_text = _load_side(right_id)
            return {"left": l_label, "right": r_label, "diff": diff_texts(l_text, r_text, l_label, r_label)}

        if action in {"generate_outline", "generate_script", "revise_script"}:
            if isinstance(payload.get("brief"), dict):
                state["brief"] = _normalize_brief(payload["brief"], script_locked=locked, nxt_act=nxt)
            if isinstance(payload.get("outline"), dict):
                norm_ol = _normalize_outline(payload["outline"])
                _attach_outline_lineage(root, state, norm_ol)
                state["outline"] = norm_ol
            brief = state["brief"]
            feedback = str(payload.get("feedback") or "").strip()[:3000]
            if action == "revise_script" and locked and brief.get("mode") != "append_act":
                raise ManifestError("剧本已锁本，已锁前幕受保护；请使用「追加新幕」模式编写后续分幕。")
            if action == "generate_outline" and not brief.get("premise") and not brief.get("reference_file") and not feedback:
                raise ManifestError("请先填写故事点子/改编前提，或关联已拆解的对标原片。")
            if action == "generate_script" and _requires_blueprint_gate(root, state, locked):
                staleness = _compute_staleness(root, state, script_text, locked)
                if not _is_outline_confirmed_current(state, staleness):
                    raise ManifestError("原创二创必须先确认 Step 2 故事蓝图，才能进入 Step 3 生成完整剧本。")
            if action == "revise_script" and not feedback:
                raise ManifestError("请先填写具体的局部修改意见。")

            _save_state(root, state)
            presented = _present_workshop(root, slug, manifest, state, script_text)
            presented["needs_agent_handoff"] = True
            presented["message"] = "已保存简报/蓝图；请点击「复制给对话 AI 助手」在当前对话中继续完成，落盘后暗房将自动同步。"
            return presented

        raise ManifestError("不支持的剧本工坊操作。")
