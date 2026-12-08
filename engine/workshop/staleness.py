from __future__ import annotations

import difflib
import hashlib
import json
import re
from pathlib import Path
from typing import Any
from ..project_state import has_script_body, normalize_act_id
from ..reference_breakdown import breakdown_report_version, load_breakdown
from .constants import CHINESE_NUMS


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def outline_version(outline: dict[str, Any] | None) -> str:
    """Deterministic fingerprint of substantive outline content (excludes timestamps & lineage meta)."""
    if not isinstance(outline, dict):
        return ""
    canonical = {
        k: v
        for k, v in outline.items()
        if k not in {"updated_at", "lineage", "outline_version"}
    }
    return hashlib.sha256(json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def has_meaningful_body(text: str) -> bool:
    return has_script_body((text or "").splitlines())


def parse_act_numbers(script_text: str, manifest: dict[str, Any]) -> list[int]:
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
        if m_cn and m_cn.group(1) in CHINESE_NUMS:
            nums.add(CHINESE_NUMS[m_cn.group(1)])
    return sorted(nums)


def next_act_id(script_text: str, manifest: dict[str, Any]) -> str:
    existing = parse_act_numbers(script_text, manifest)
    nxt = (max(existing) + 1) if existing else (2 if manifest.get("project", {}).get("script_locked") else 1)
    return f"{nxt:02d}"


def active_replica_context(root: Path) -> dict[str, Any] | None:
    from ..adaptation_config import replica_prompt_context

    return replica_prompt_context(root)


def _resolve_genre_track(root: Path, manifest: dict[str, Any] | None = None) -> str:
    if isinstance(manifest, dict):
        return str((manifest.get("project") or {}).get("genre_track") or "boutique_short").strip().lower()
    mpath = root / "manifest.json"
    if mpath.is_file():
        try:
            raw = json.loads(mpath.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return str((raw.get("project") or {}).get("genre_track") or "boutique_short").strip().lower()
        except (OSError, json.JSONDecodeError):
            pass
    return "boutique_short"


def requires_blueprint_gate(
    root: Path,
    state: dict[str, Any],
    locked: bool,
    *,
    manifest: dict[str, Any] | None = None,
) -> bool:
    """Genre-routed blueprint gate (G1-S2): serial/multi-act or explicit blueprint requires Step 2;
    1-3 min single-episode boutique_short reskin skips Step 2 directly to Step 3 screenplay.
    """
    if locked:
        return False
    brief = state.get("brief") or {}
    if brief.get("require_blueprint") is True:
        return True
    genre_track = _resolve_genre_track(root, manifest)
    try:
        planned_acts = int(brief.get("planned_acts") or 1)
    except (TypeError, ValueError):
        planned_acts = 1
    if brief.get("skip_blueprint") is True and genre_track != "serial_drama" and planned_acts <= 1:
        return False

    rep = active_replica_context(root)
    is_reskin = (brief.get("mode") == "adaptation") or bool(rep and rep.get("enabled") and rep.get("profile") == "reskin")
    if not is_reskin:
        return False
    return genre_track == "serial_drama" or planned_acts >= 2


def compute_staleness(
    root: Path,
    state: dict[str, Any],
    script_text: str,
    locked: bool,
) -> dict[str, Any]:
    """Detect downstream staleness when breakdown report, adaptation config, or outline changes (never silently mutates)."""
    brief = state.get("brief") or {}
    rep = active_replica_context(root)
    ref_file = (rep or {}).get("source_file") or brief.get("reference_file") or ""
    bd, _ = load_breakdown(root, ref_file) if ref_file else (None, "")
    cur_rep_ver = (bd.get("report_version") or breakdown_report_version(bd)) if bd else ""
    cur_cfg_ver = (rep or {}).get("config_version") or ""
    outline = state.get("outline") if isinstance(state.get("outline"), dict) else None
    cur_ol_ver = outline_version(outline)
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

    has_body = has_meaningful_body(script_text)
    draft = state.get("pending_draft") or {}
    has_candidate = bool(draft.get("content"))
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


def is_outline_confirmed_current(
    state: dict[str, Any],
    staleness: dict[str, Any],
) -> bool:
    outline = state.get("outline")
    if not isinstance(outline, dict):
        return False
    conf = state.get("outline_confirmation")
    if not isinstance(conf, dict) or not conf.get("confirmed"):
        return False
    if conf.get("confirmed_outline_version") != outline_version(outline):
        return False
    if staleness.get("outline_stale") or staleness.get("config_stale"):
        return False
    return True


def build_entry_a_context(
    root: Path,
    state: dict[str, Any],
    script_text: str,
    locked: bool,
    *,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    rep = active_replica_context(root)
    brief = state.get("brief") or {}
    is_reskin = (brief.get("mode") == "adaptation") or bool(rep and rep.get("enabled") and rep.get("profile") == "reskin")
    requires_bp = requires_blueprint_gate(root, state, locked, manifest=manifest)
    if not requires_bp and not (rep and rep.get("enabled")) and brief.get("mode") != "adaptation":
        return None
    staleness = compute_staleness(root, state, script_text, locked)
    bp_confirmed = is_outline_confirmed_current(state, staleness)
    mech_conflicts = list(((rep or {}).get("linkage_check") or {}).get("mechanical", {}).get("conflicts") or [])
    return {
        "active": True,
        "requires_blueprint_gate": requires_bp,
        "blueprint_skipped_reason": "single_ep_short_adaptation" if (is_reskin and not requires_bp and not locked) else "",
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
