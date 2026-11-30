"""Structured Reference Breakdown V2.1 schema, 4-table Markdown renderer, integrity audit, atomic persistence, and Agent handoff."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .manifest import ManifestError, atomic_write_json, load_manifest, project_dir, sandbox_path, utcnow
from .media import VIDEO_EXTS, valid_component


SCHEMA_VERSION = "2.1"
BREAKDOWN_DIR = "reference/breakdown"
UNCONFIRMED_MARK = "未确认"
LEGACY_UNANALYZED_MARK = "旧版报告未拆解"

REVIEW_STATUS_LABELS: dict[str, str] = {
    "pending": "待拆解",
    "needs_evidence": "已拆解，待补充关键证据",
    "ready_for_review": "可供审阅",
    "confirmed": "创作者已确认",
}

REVIEW_STATUS_ALIASES: dict[str, str] = {
    "待拆解": "pending",
    "已拆解，待补充关键证据": "needs_evidence",
    "已拆解,待补充关键证据": "needs_evidence",
    "待补充关键证据": "needs_evidence",
    "可供审阅": "ready_for_review",
    "创作者已确认": "confirmed",
    "已确认": "confirmed",
}

COVERAGE_STATE_LABELS: dict[str, str] = {
    "yes": "已确认",
    "partial": "部分确认",
    "no": "未获取/未听辨",
    "unconfirmed": "未确认",
}

STORY_ELEMENT_CATEGORIES = ("人物", "人物关系", "服装与造型", "场景", "道具")

ADAPTATION_ATTRIBUTE_TYPES: dict[str, str] = {
    "core_narrative_function": "核心叙事功能",
    "linked_adaptation": "联动改编项",
    "free_adaptation": "自由改编项",
}

ADAPTATION_ATTRIBUTE_ALIASES: dict[str, str] = {
    "核心叙事功能": "core_narrative_function",
    "core": "core_narrative_function",
    "联动改编项": "linked_adaptation",
    "linked": "linked_adaptation",
    "自由改编项": "free_adaptation",
    "free": "free_adaptation",
}

MARKDOWN_EDIT_WARNING = (
    "手动修改 Markdown 仅更新阅读报告，不会自动同步结构化 JSON 与后续改编/剧本生成依据；"
    "涉及剧情事实、镜头字段或故事要素纠错，请使用结构化编辑保存。"
)

MECHANICAL_CHECK_DISCLAIMER = (
    "程序校验仅确认已登记数据结构、编号引用与证据字段状态，不能证明 AI 已实际完整观看或理解原片。"
)

DEFAULT_INFERENCE_DISCLAIMER = (
    "目标受众、情感痛点、共鸣与留存机制均为基于原片内容的分析推断，非真实平台播放量、完播率或用户画像数据。"
)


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


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".bd-", delete=False) as fh:
            tmp = Path(fh.name)
            fh.write(text.encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _str(value: Any, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).strip()
    return text if text else default


def _str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [item for item in (_str(v) for v in value) if item]
    if isinstance(value, str) and value.strip():
        return [part.strip(" -•\t") for part in re.split(r"[\n；;]+", value) if part.strip(" -•\t")]
    return []


def _num(value: Any, default: float = 0.0) -> float:
    try:
        val = float(value)
        return round(val, 2)
    except (TypeError, ValueError):
        return round(default, 2)


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "1", "yes", "y", "是", "有"}:
            return True
        if low in {"false", "0", "no", "n", "否", "无"}:
            return False
    return default


def _coverage_state(value: Any, default: str = "unconfirmed") -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    text = _str(value).lower()
    if text in {"yes", "true", "confirmed", "已确认", "是", "完整", "已读取", "已听辨"}:
        return "yes"
    if text in {"partial", "部分", "部分确认", "不完整"}:
        return "partial"
    if text in {"no", "false", "none", "否", "无", "未获取", "未听辨", "未读取"}:
        return "no"
    if text in {"unconfirmed", "unknown", "未确认", "待复核"}:
        return "unconfirmed"
    return default


def _normalize_review_status(value: Any, default: str = "ready_for_review") -> str:
    raw = _str(value)
    if raw in REVIEW_STATUS_LABELS:
        return raw
    if raw in REVIEW_STATUS_ALIASES:
        return REVIEW_STATUS_ALIASES[raw]
    return default


def _normalize_category(value: Any) -> str:
    raw = _str(value)
    if raw in STORY_ELEMENT_CATEGORIES:
        return raw
    mapping = {
        "character": "人物",
        "actor": "人物",
        "角色": "人物",
        "relationship": "人物关系",
        "relation": "人物关系",
        "关系": "人物关系",
        "costume": "服装与造型",
        "wardrobe": "服装与造型",
        "服化": "服装与造型",
        "造型": "服装与造型",
        "scene": "场景",
        "space": "场景",
        "空间": "场景",
        "prop": "道具",
        "物证": "道具",
    }
    return mapping.get(raw.lower(), raw or "人物")


def _normalize_attribute_type(value: Any) -> str:
    raw = _str(value)
    if raw in ADAPTATION_ATTRIBUTE_TYPES:
        return raw
    return ADAPTATION_ATTRIBUTE_ALIASES.get(raw.lower(), ADAPTATION_ATTRIBUTE_ALIASES.get(raw, "linked_adaptation"))


def _parse_time_token(token: str) -> float | None:
    text = (token or "").strip().lower().rstrip("s秒")
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text)
    parts = text.split(":")
    if len(parts) == 2 and all(re.fullmatch(r"\d+(?:\.\d+)?", p) for p in parts):
        return int(parts[0]) * 60.0 + float(parts[1])
    if len(parts) == 3 and all(re.fullmatch(r"\d+(?:\.\d+)?", p) for p in parts):
        return int(parts[0]) * 3600.0 + int(parts[1]) * 60.0 + float(parts[2])
    return None


def _parse_time_range(time_range: str) -> tuple[float | None, float | None, bool]:
    """Return (start_sec, end_sec, is_valid_format_and_order). Empty string is treated as not provided."""
    text = (time_range or "").strip()
    if not text or text in {UNCONFIRMED_MARK, "待复核", "不适用", "—"}:
        return (None, None, True)
    m = re.match(r"^\s*([0-9:.]+(?:s|秒)?)\s*[-–—~至]\s*([0-9:.]+(?:s|秒)?)\s*$", text, re.I)
    if not m:
        return (None, None, False)
    start = _parse_time_token(m.group(1))
    end = _parse_time_token(m.group(2))
    if start is None or end is None or start < 0 or end < start:
        return (start, end, False)
    return (start, end, True)


def is_legacy_breakdown(data: dict[str, Any] | None) -> bool:
    """Return True if a stored breakdown uses the pre-V2.1 schema."""
    if not isinstance(data, dict):
        return False
    ver = str(data.get("schema_version") or "2.0").strip()
    return ver != SCHEMA_VERSION


def _strip_volatile_coverage_meta(core_diagnosis: Any) -> Any:
    if not isinstance(core_diagnosis, dict):
        return core_diagnosis
    cloned = dict(core_diagnosis)
    cov = cloned.get("evidence_coverage")
    if isinstance(cov, dict):
        cloned["evidence_coverage"] = {
            k: v
            for k, v in cov.items()
            if k not in {"creator_fact_confirmed_at", "creator_fact_confirmed_digest", "creator_fact_confirmation_invalidated"}
        }
    return cloned


def _core_facts_digest(data: dict[str, Any]) -> str:
    """Fingerprint of original video core facts used to verify creator_fact_confirmed validity."""
    core = dict(data.get("core_diagnosis") or {})
    cov = core.get("evidence_coverage")
    if isinstance(cov, dict):
        core["evidence_coverage"] = {
            k: v
            for k, v in cov.items()
            if k not in {
                "creator_fact_confirmed",
                "creator_fact_confirmed_at",
                "creator_fact_confirmed_digest",
                "creator_fact_confirmation_invalidated",
            }
        }
    dna = data.get("visual_dna_and_subtraction") if isinstance(data.get("visual_dna_and_subtraction"), dict) else {}
    canonical = {
        "source_file": data.get("source_file") or "",
        "transcript_source": data.get("transcript_source") or "none",
        "core_diagnosis": core,
        "beats": data.get("beats") or [],
        "shots": data.get("shots") or [],
        "story_elements": dna.get("story_elements") or [],
    }
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:12]


def breakdown_report_version(data: dict[str, Any] | None) -> str:
    """Compute a deterministic content fingerprint for a breakdown's 5 core modules."""
    if not isinstance(data, dict):
        return ""
    canonical = {
        "schema_version": data.get("schema_version") or "2.0",
        "source_file": data.get("source_file") or "",
        "transcript_source": data.get("transcript_source") or "none",
        "core_diagnosis": _strip_volatile_coverage_meta(data.get("core_diagnosis") or {}),
        "beats": data.get("beats") or [],
        "shots": data.get("shots") or [],
        "visual_dna_and_subtraction": data.get("visual_dna_and_subtraction") or {},
        "adaptation_blueprint": data.get("adaptation_blueprint") or {},
    }
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:12]


def parse_json_payload(raw_text: str) -> dict[str, Any] | None:
    """Extract a JSON object from model output, tolerating fenced markdown blocks."""
    text = (raw_text or "").strip()
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*\n(.*?)\n```", text, re.S | re.I)
    if fenced:
        text = fenced.group(1).strip()
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start:end + 1]
    for candidate in (text, re.sub(r",\s*([}\]])", r"\1", text)):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            continue
    return None


def _normalize_evidence_coverage(
    raw_cov: Any,
    *,
    transcript_source: str,
    evidence: dict[str, Any] | None,
) -> dict[str, Any]:
    src = raw_cov if isinstance(raw_cov, dict) else {}
    has_ev_shots = bool(evidence and (evidence.get("shots") or []))
    has_transcript = transcript_source in {"user_srt", "user_transcript", "embedded_subtitle", "local_asr"}
    return {
        "full_video_read": _coverage_state(src.get("full_video_read"), "partial" if has_ev_shots else "unconfirmed"),
        "full_timeline_confirmed": _coverage_state(src.get("full_timeline_confirmed"), "yes" if has_ev_shots else "unconfirmed"),
        "full_shot_cuts_confirmed": _coverage_state(src.get("full_shot_cuts_confirmed"), "yes" if has_ev_shots else "unconfirmed"),
        "audio_listened": _coverage_state(src.get("audio_listened"), "unconfirmed"),
        "subtitle_or_transcript_available": _coverage_state(
            src.get("subtitle_or_transcript_available"),
            "yes" if has_transcript else "no",
        ),
        "unconfirmed_items": _str_list(src.get("unconfirmed_items")),
        "missing_affects_core_plot": _bool(src.get("missing_affects_core_plot"), False),
        # Never trust raw JSON to self-confirm facts; resolved explicitly in validate_and_normalize_breakdown.
        "creator_fact_confirmed": False,
        "creator_supplement_note": _str(src.get("creator_supplement_note")),
        "creator_fact_confirmed_at": "",
        "creator_fact_confirmed_digest": "",
        "creator_fact_confirmation_invalidated": False,
        "has_unresolved_plot_conflict": _bool(src.get("has_unresolved_plot_conflict"), False),
        "unresolved_conflict_note": _str(src.get("unresolved_conflict_note")),
        "inference_disclaimer": _str(src.get("inference_disclaimer")) or DEFAULT_INFERENCE_DISCLAIMER,
    }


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

    if not _str(core.get("one_liner")):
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

    incoming_shot_ids = raw_shot_ids if raw_shot_ids is not None else [_str(s.get("shot_id")) for s in shots if isinstance(s, dict)]
    check_duplicates(incoming_shot_ids, "DUPLICATE_SHOT_ID", "镜头")
    valid_shot_ids = {_str(s.get("shot_id")) for s in shots if isinstance(s, dict) and _str(s.get("shot_id"))}
    valid_beat_ids = check_duplicates([_str(b.get("beat_id")) for b in beats if isinstance(b, dict)], "DUPLICATE_BEAT_ID", "节拍")
    valid_element_ids = check_duplicates([_str(e.get("element_id")) for e in elements if isinstance(e, dict)], "DUPLICATE_ELEMENT_ID", "故事要素")
    check_duplicates([_str(d.get("id")) for d in directions if isinstance(d, dict)], "DUPLICATE_DIRECTION_ID", "改编方向")
    valid_decision_ids = check_duplicates([_str(m.get("decision_id")) for m in menu if isinstance(m, dict)], "DUPLICATE_DECISION_ID", "改编决策")

    # 2. Time interval checks (shots & beats)
    for shot in shots:
        if not isinstance(shot, dict):
            continue
        sid = _str(shot.get("shot_id")) or "unknown"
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
        bid = _str(beat.get("beat_id")) or "unknown"
        tr = _str(beat.get("time_range"))
        _, _, ok_tr = _parse_time_range(tr)
        if not ok_tr:
            add_struct("INVALID_TIME_RANGE", bid, f"节拍 {bid} 的时间区间不合法：「{tr}」。")
        for ref_sid in beat.get("shot_ids") or []:
            if valid_shot_ids and ref_sid not in valid_shot_ids:
                add_struct("INVALID_SHOT_REF", bid, f"节拍 {bid} 引用了不存在的原片镜号：{ref_sid}。")

    # 3. Story element reference checks
    for elem in elements:
        if not isinstance(elem, dict):
            continue
        eid = _str(elem.get("element_id")) or "unknown"
        if not _str(elem.get("name")):
            add_struct("MISSING_ELEMENT_NAME", eid, f"故事要素 {eid} 缺少名称。")
        for ref_sid in elem.get("evidence_shots") or []:
            if valid_shot_ids and ref_sid not in valid_shot_ids:
                add_struct("INVALID_SHOT_REF", eid, f"故事要素 {eid} 引用了不存在的证据镜号：{ref_sid}。")

    # 4. Adaptation decision menu reference checks
    for item in menu:
        if not isinstance(item, dict):
            continue
        did = _str(item.get("decision_id")) or "unknown"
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
        rec = _str(item.get("ai_recommended_option"))
        if rec and opts:
            valid_opt_tokens = {
                tok
                for opt in opts
                if isinstance(opt, dict)
                for tok in (_str(opt.get("option_id")), _str(opt.get("label")))
                if tok
            }
            if rec not in valid_opt_tokens:
                add_struct("INVALID_OPTION_REF", did, f"改编决策 {did} 的 AI 推荐项「{rec}」不在候选选项列表中。")

    # 5. Trusted shot evidence package coverage check
    ev = evidence or {}
    ev_shots = [s for s in (ev.get("shots") or []) if isinstance(s, dict) and _str(s.get("shot_id"))]
    evidence_coverage_stats: dict[str, Any] | None = None
    if ev_shots:
        ev_ids = [_str(s.get("shot_id")) for s in ev_shots]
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
        sup_note = _str(cov.get("creator_supplement_note"))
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
        note = _str(cov.get("unresolved_conflict_note"))
        add_ev(
            "UNRESOLVED_PLOT_CONFLICT",
            "core_diagnosis",
            "存在重大未解决剧情冲突，当前拆解不得标记为完整可靠。" + (f"（{note}）" if note else ""),
            severity="error",
        )
    if cov.get("audio_listened") == "no" and _str(data.get("transcript_source") or "none") == "none":
        for shot in shots:
            if isinstance(shot, dict) and _str(shot.get("sound_evidence_source")) == "实际听辨":
                add_ev(
                    "SOUND_EVIDENCE_CONTRADICTION",
                    _str(shot.get("shot_id")) or "shots",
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
    requested_status = _normalize_review_status(data.get("review_status"), "ready_for_review")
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


def validate_and_normalize_breakdown(
    raw: dict[str, Any],
    *,
    source_file: str,
    evidence: dict[str, Any] | None = None,
    source_identity: str = "",
    model: str = "",
    focus_note: str = "",
    review_status: str | None = None,
    existing_breakdown: dict[str, Any] | None = None,
    creator_confirmed_facts: bool = False,
    creator_supplement_note: str | None = None,
) -> dict[str, Any]:
    """Validate and normalize the 5-module V2.1 breakdown structure without dropping new fields."""
    if not isinstance(raw, dict):
        raise ManifestError("拆解结果必须是结构化 JSON 对象。")

    ev = evidence or {}
    ev_shots = {s["shot_id"]: s for s in (ev.get("shots") or []) if isinstance(s, dict) and s.get("shot_id")}
    ev_shot_order = [s["shot_id"] for s in (ev.get("shots") or []) if isinstance(s, dict) and s.get("shot_id")]

    raw_core = raw.get("core_diagnosis") if isinstance(raw.get("core_diagnosis"), dict) else {}
    one_liner = _str(raw_core.get("one_liner") or raw.get("one_liner"))
    if not one_liner:
        raise ManifestError("拆解结果缺少「一句话片核（core_diagnosis.one_liner）」。")

    transcript_source = _str(raw.get("transcript_source") or ev.get("transcript_source") or "none")
    default_boundary = {
        "user_srt": "依据真实切镜抽帧与创作者提供的 SRT 时间码字幕；未提供额外音频听审结论。",
        "user_transcript": "依据真实切镜抽帧与创作者补充的原片逐字稿；未提供额外音效/配乐听审结论。",
        "embedded_subtitle": "依据真实切镜抽帧与视频内嵌文本字幕轨；未编造画面外音频信息。",
        "local_asr": "依据真实切镜抽帧与本机语音转写逐字稿；细节字句以画面字幕为准。",
        "none": "仅依据可见画面与已有文本证据；未实际听辨语音对白、声线、音效或配乐时按「未确认」如实标注。",
    }.get(transcript_source, "严格区分直接观察、实际听辨、字幕/转写、人工补充与分析推断。")

    evidence_coverage = _normalize_evidence_coverage(
        raw_core.get("evidence_coverage"),
        transcript_source=transcript_source,
        evidence=evidence,
    )

    core_diagnosis = {
        "one_liner": one_liner,
        "protagonist_desire_obstacle": _str(raw_core.get("protagonist_desire_obstacle"), UNCONFIRMED_MARK),
        "target_audience_inference": _str(raw_core.get("target_audience_inference"), UNCONFIRMED_MARK),
        "core_pain_point": _str(raw_core.get("core_pain_point"), UNCONFIRMED_MARK),
        "emotion_arc": _str(raw_core.get("emotion_arc"), UNCONFIRMED_MARK),
        "core_conflict_mechanism": _str(raw_core.get("core_conflict_mechanism"), UNCONFIRMED_MARK),
        "hook_3s": _str(raw_core.get("hook_3s"), UNCONFIRMED_MARK),
        "twist_points": _str_list(raw_core.get("twist_points")),
        "climax_release_mechanism": _str(raw_core.get("climax_release_mechanism"), UNCONFIRMED_MARK),
        "ending_hook": _str(raw_core.get("ending_hook"), UNCONFIRMED_MARK),
        "overall_av_style": _str(raw_core.get("overall_av_style"), UNCONFIRMED_MARK),
        "evidence_boundary": _str(raw_core.get("evidence_boundary")) or default_boundary,
        "evidence_coverage": evidence_coverage,
    }

    # Module 2: beats (Table 1B)
    raw_beats = raw.get("beats") if isinstance(raw.get("beats"), list) else []
    beats: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_beats, start=1):
        if not isinstance(item, dict):
            continue
        beats.append({
            "beat_id": _str(item.get("beat_id")) or f"B{idx:02d}",
            "phase": _str(item.get("phase")) or "推进",
            "time_range": _str(item.get("time_range")),
            "shot_ids": _str_list(item.get("shot_ids")),
            "plot_event": _str(item.get("plot_event")),
            "info_delta": _str(item.get("info_delta")),
            "knowledge_gap": _str(item.get("knowledge_gap")),
            "character_emotion": _str(item.get("character_emotion")),
            "audience_cognition_emotion": _str(item.get("audience_cognition_emotion")),
            "emotion_driver": _str(item.get("emotion_driver")),
            "retention_mechanisms": _str_list(item.get("retention_mechanisms")),
            "pacing_note": _str(item.get("pacing_note")),
            "function": _str(item.get("function")),
            "if_removed_loss": _str(item.get("if_removed_loss")),
            "inherit_guidance": _str(item.get("inherit_guidance")),
            "adaptable_slot": _str(item.get("adaptable_slot")),
        })

    # Module 3: shots (Table 2 — 5 column groups with fixed subfields)
    raw_shots = raw.get("shots") if isinstance(raw.get("shots"), list) else []
    raw_shot_ids: list[str] = []
    shots_by_id: dict[str, dict[str, Any]] = {}
    ordered_incoming: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_shots, start=1):
        if not isinstance(item, dict):
            continue
        sid = _str(item.get("shot_id")) or f"S{idx:02d}"
        raw_shot_ids.append(sid)
        if sid not in shots_by_id:
            shots_by_id[sid] = item
        ordered_incoming.append({"shot_id": sid, **item})

    def _normalize_shot(sid: str, ms: dict[str, Any], es: dict[str, Any] | None) -> dict[str, Any]:
        if es is not None:
            start = _num(es.get("start_sec"))
            end = _num(es.get("end_sec"), start)
            dur = _num(es.get("duration_sec"), max(0.0, end - start))
            frame_file = _str(es.get("frame_file"))
            cue = _str(es.get("cue_text"))
            default_tc_status = "confirmed"
        else:
            start = _num(ms.get("start_sec"))
            end = _num(ms.get("end_sec"), start)
            raw_dur = ms.get("duration_sec")
            dur = _num(raw_dur, round(end - start, 2)) if raw_dur is not None else round(end - start, 2)
            frame_file = _str(ms.get("frame_file"))
            cue = ""
            default_tc_status = "confirmed" if end > start else "pending_review"

        tc_status = _str(ms.get("timecode_status")) or default_tc_status
        shot_size = _str(ms.get("shot_size"), UNCONFIRMED_MARK)
        camera_angle = _str(ms.get("camera_angle"), UNCONFIRMED_MARK)
        composition = _str(ms.get("composition"), UNCONFIRMED_MARK)
        camera_movement = _str(ms.get("camera_movement"), UNCONFIRMED_MARK)
        camera_angle_move = _str(ms.get("camera_angle_move"))
        if not camera_angle_move:
            parts = [p for p in (camera_angle, camera_movement) if p and p != UNCONFIRMED_MARK]
            camera_angle_move = " / ".join(parts) if parts else UNCONFIRMED_MARK

        dialogue = _str(ms.get("dialogue"))
        dialogue_or_caption = _str(ms.get("dialogue_or_caption"))
        if not dialogue_or_caption and cue:
            tag = "[逐字稿]" if transcript_source in {"user_srt", "local_asr"} else "[字幕]"
            dialogue_or_caption = f"{tag} {cue}"
        if not dialogue and dialogue_or_caption and not dialogue_or_caption.startswith("[画面无可读字幕"):
            dialogue = dialogue_or_caption
        if not dialogue:
            dialogue = UNCONFIRMED_MARK
        if not dialogue_or_caption:
            dialogue_or_caption = dialogue if dialogue != UNCONFIRMED_MARK else "[画面无可读字幕/未提供逐字稿]"

        default_sound_src = (
            "转写" if cue and transcript_source in {"user_srt", "local_asr"}
            else "字幕" if cue
            else "实际听辨" if evidence_coverage["audio_listened"] == "yes"
            else UNCONFIRMED_MARK
        )
        sound_evidence_source = _str(ms.get("sound_evidence_source")) or default_sound_src
        visual_evidence_source = _str(ms.get("evidence_source")) or (
            "直接观察" if (frame_file or evidence_coverage["full_video_read"] == "yes") else UNCONFIRMED_MARK
        )

        return {
            "shot_id": sid,
            "frame_file": frame_file,
            "start_sec": start,
            "end_sec": end,
            "duration_sec": dur,
            "timecode_status": tc_status,
            # 摄影语言
            "shot_size": shot_size,
            "camera_angle": camera_angle,
            "composition": composition,
            "camera_movement": camera_movement,
            "camera_angle_move": camera_angle_move,
            # 画面与表演
            "characters_in_frame": _str(ms.get("characters_in_frame"), UNCONFIRMED_MARK),
            "scene": _str(ms.get("scene"), UNCONFIRMED_MARK),
            "costume_makeup": _str(ms.get("costume_makeup"), UNCONFIRMED_MARK),
            "props_state": _str(ms.get("props_state"), UNCONFIRMED_MARK),
            "visual_action": _str(ms.get("visual_action"), UNCONFIRMED_MARK),
            "expression_micro_acting": _str(ms.get("expression_micro_acting"), UNCONFIRMED_MARK),
            "eyeline_interaction": _str(ms.get("eyeline_interaction"), UNCONFIRMED_MARK),
            # 对白与声音
            "speaker": _str(ms.get("speaker"), UNCONFIRMED_MARK),
            "dialogue": dialogue,
            "narration": _str(ms.get("narration"), UNCONFIRMED_MARK),
            "voiceover_offscreen": _str(ms.get("voiceover_offscreen"), UNCONFIRMED_MARK),
            "ambient_sound": _str(ms.get("ambient_sound"), UNCONFIRMED_MARK),
            "sfx": _str(ms.get("sfx"), UNCONFIRMED_MARK),
            "music": _str(ms.get("music"), UNCONFIRMED_MARK),
            "silence_pause": _str(ms.get("silence_pause"), UNCONFIRMED_MARK),
            "sound_evidence_source": sound_evidence_source,
            "dialogue_or_caption": dialogue_or_caption,
            # 剪辑与叙事
            "transition": _str(ms.get("transition"), UNCONFIRMED_MARK),
            "sound_bridge": _str(ms.get("sound_bridge"), UNCONFIRMED_MARK),
            "emotional_effect": _str(ms.get("emotional_effect"), UNCONFIRMED_MARK),
            "narrative_role": _str(ms.get("narrative_role"), UNCONFIRMED_MARK),
            "evidence_source": visual_evidence_source,
        }

    shots: list[dict[str, Any]] = []
    if ev_shot_order:
        for sid in ev_shot_order:
            shots.append(_normalize_shot(sid, shots_by_id.get(sid) or {}, ev_shots[sid]))
    else:
        for item in ordered_incoming:
            shots.append(_normalize_shot(item["shot_id"], item, None))

    # Module 4: visual_dna_and_subtraction + Table 3 story_elements
    raw_dna = (
        raw.get("visual_dna_and_subtraction")
        if isinstance(raw.get("visual_dna_and_subtraction"), dict)
        else {}
    )
    editing_stats = dict(ev.get("editing_stats") or {})
    if not editing_stats and shots:
        durs = [s["duration_sec"] for s in shots if s["duration_sec"] > 0]
        total_dur = max((s["end_sec"] for s in shots), default=0.0)
        editing_stats = {
            "shot_count": len(shots),
            "duration_sec": round(total_dur, 2),
            "avg_shot_sec": round(sum(durs) / len(durs), 2) if durs else 0.0,
            "fastest_shot_sec": round(min(durs), 2) if durs else 0.0,
            "longest_shot_sec": round(max(durs), 2) if durs else 0.0,
            "first_10s_shot_count": sum(1 for s in shots if s["start_sec"] < 10.0),
        }
    elif isinstance(raw_dna.get("editing_stats"), dict) and not editing_stats:
        editing_stats = raw_dna["editing_stats"]

    raw_elements = raw_dna.get("story_elements")
    if raw_elements is None and isinstance(raw.get("story_elements"), list):
        raw_elements = raw.get("story_elements")
    story_elements: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_elements if isinstance(raw_elements, list) else [], start=1):
        if not isinstance(item, dict):
            continue
        raw_details = item.get("details") if isinstance(item.get("details"), dict) else {}
        details = {str(k).strip(): _str(v) for k, v in raw_details.items() if str(k).strip() and _str(v)}
        story_elements.append({
            "element_id": _str(item.get("element_id")) or f"EL{idx:02d}",
            "category": _normalize_category(item.get("category")),
            "name": _str(item.get("name")),
            "key_traits": _str(item.get("key_traits"), UNCONFIRMED_MARK),
            "story_function": _str(item.get("story_function"), UNCONFIRMED_MARK),
            "evidence_shots": _str_list(item.get("evidence_shots")),
            "timecodes": _str_list(item.get("timecodes")),
            "is_inferred": _bool(item.get("is_inferred"), False),
            "inference_note": _str(item.get("inference_note")),
            "details": details,
        })

    visual_dna = {
        "lighting_and_color": _str(raw_dna.get("lighting_and_color")),
        "composition_and_texture": _str(raw_dna.get("composition_and_texture")),
        "editing_stats": editing_stats,
        "original_actor_count": _int_or_none(raw_dna.get("original_actor_count")),
        "original_space_count": _int_or_none(raw_dna.get("original_space_count")),
        "ai_subtraction_advice": _str_list(raw_dna.get("ai_subtraction_advice")),
        "story_elements": story_elements,
    }

    # Module 5: adaptation_blueprint (Table 4A directions + Table 4B decision_menu)
    raw_adapt = (
        raw.get("adaptation_blueprint")
        if isinstance(raw.get("adaptation_blueprint"), dict)
        else {}
    )
    raw_dirs = raw_adapt.get("directions") if isinstance(raw_adapt.get("directions"), list) else []
    directions: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_dirs, start=1):
        if isinstance(item, str) and item.strip():
            text = item.strip()
            directions.append({
                "id": f"DIR-{idx:02d}",
                "title": text[:48],
                "premise": text,
                "one_line_new_story": text,
                "core_characters_relations": UNCONFIRMED_MARK,
                "core_conflict_motivation": UNCONFIRMED_MARK,
                "inherited_mechanisms": [],
                "major_original_changes": [],
                "emotional_outlet": UNCONFIRMED_MARK,
                "required_linkages": [],
                "potential_risks": [],
                "keep": [],
                "swap": [],
                "target_space": "",
                "core_prop": "",
                "hook_idea": "",
                "comparison": {
                    "emotional_resonance": UNCONFIRMED_MARK,
                    "mechanism_inheritance": UNCONFIRMED_MARK,
                    "originality_space": UNCONFIRMED_MARK,
                    "plot_coherence": UNCONFIRMED_MARK,
                    "ai_production_difficulty": UNCONFIRMED_MARK,
                    "recommendation_summary": UNCONFIRMED_MARK,
                },
                "preset_decisions": {},
            })
        elif isinstance(item, dict):
            title = _str(item.get("title") or item.get("name"))
            one_line = _str(item.get("one_line_new_story") or item.get("premise") or item.get("summary") or title)
            if not title and not one_line:
                continue
            raw_comp = item.get("comparison") if isinstance(item.get("comparison"), dict) else {}
            raw_preset = item.get("preset_decisions") if isinstance(item.get("preset_decisions"), dict) else {}
            preset_decisions = {
                str(k).strip(): _str(v)
                for k, v in raw_preset.items()
                if str(k).strip() and _str(v)
            }
            inherited = _str_list(item.get("inherited_mechanisms") or item.get("keep"))
            changes = _str_list(item.get("major_original_changes") or item.get("swap"))
            directions.append({
                "id": _str(item.get("id")) or f"DIR-{idx:02d}",
                "title": title or one_line[:48],
                "premise": _str(item.get("premise")) or one_line,
                "one_line_new_story": one_line,
                "core_characters_relations": _str(item.get("core_characters_relations"), UNCONFIRMED_MARK),
                "core_conflict_motivation": _str(item.get("core_conflict_motivation"), UNCONFIRMED_MARK),
                "inherited_mechanisms": inherited,
                "major_original_changes": changes,
                "emotional_outlet": _str(item.get("emotional_outlet"), UNCONFIRMED_MARK),
                "required_linkages": _str_list(item.get("required_linkages")),
                "potential_risks": _str_list(item.get("potential_risks")),
                "keep": _str_list(item.get("keep")) or inherited,
                "swap": _str_list(item.get("swap")) or changes,
                "target_space": _str(item.get("target_space")),
                "core_prop": _str(item.get("core_prop")),
                "hook_idea": _str(item.get("hook_idea")),
                "comparison": {
                    "emotional_resonance": _str(raw_comp.get("emotional_resonance"), UNCONFIRMED_MARK),
                    "mechanism_inheritance": _str(raw_comp.get("mechanism_inheritance"), UNCONFIRMED_MARK),
                    "originality_space": _str(raw_comp.get("originality_space"), UNCONFIRMED_MARK),
                    "plot_coherence": _str(raw_comp.get("plot_coherence"), UNCONFIRMED_MARK),
                    "ai_production_difficulty": _str(raw_comp.get("ai_production_difficulty"), UNCONFIRMED_MARK),
                    "recommendation_summary": _str(raw_comp.get("recommendation_summary"), UNCONFIRMED_MARK),
                },
                "preset_decisions": preset_decisions,
            })

    raw_menu = raw_adapt.get("decision_menu") if isinstance(raw_adapt.get("decision_menu"), list) else []
    decision_menu: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_menu, start=1):
        if not isinstance(item, dict):
            continue
        attr_type = _normalize_attribute_type(item.get("attribute_type") or item.get("attribute_label"))
        raw_opts = item.get("options") if isinstance(item.get("options"), list) else []
        options: list[dict[str, str]] = []
        for oidx, opt in enumerate(raw_opts, start=1):
            if isinstance(opt, str) and opt.strip():
                options.append({"option_id": f"OPT-{oidx}", "label": opt.strip(), "detail": ""})
            elif isinstance(opt, dict):
                label = _str(opt.get("label") or opt.get("title") or opt.get("value"))
                detail = _str(opt.get("detail") or opt.get("description"))
                if not label and not detail:
                    continue
                options.append({
                    "option_id": _str(opt.get("option_id") or opt.get("id")) or f"OPT-{oidx}",
                    "label": label or detail[:40],
                    "detail": detail,
                })
        decision_menu.append({
            "decision_id": _str(item.get("decision_id") or item.get("id")) or f"AD{idx:02d}",
            "dimension": _str(item.get("dimension"), "核心剧情"),
            "sub_dimension": _str(item.get("sub_dimension")),
            "original_setting": _str(item.get("original_setting"), UNCONFIRMED_MARK),
            "linked_elements": _str_list(item.get("linked_elements")),
            "linked_beats": _str_list(item.get("linked_beats")),
            "options": options,
            "ai_recommended_option": _str(item.get("ai_recommended_option")),
            "ai_recommendation_reason": _str(item.get("ai_recommendation_reason")),
            "attribute_type": attr_type,
            "attribute_label": ADAPTATION_ATTRIBUTE_TYPES[attr_type],
            "linkage_rules": _str_list(item.get("linkage_rules")),
            "depends_on": _str_list(item.get("depends_on")),
            "can_delete": _bool(item.get("can_delete"), attr_type != "core_narrative_function"),
        })

    adaptation_blueprint = {
        "keep_skeleton": _str_list(raw_adapt.get("keep_skeleton")),
        "swap_dimensions": _str_list(raw_adapt.get("swap_dimensions")),
        "directions": directions,
        "decision_menu": decision_menu,
    }

    requested_status = _normalize_review_status(
        review_status if review_status is not None else raw.get("review_status"),
        "ready_for_review",
    )
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "source_file": source_file,
        "source_identity": source_identity or _str(raw.get("source_identity")),
        "model": model or _str(raw.get("model")),
        "updated_at": utcnow(),
        "focus_note": focus_note.strip() or _str(raw.get("focus_note")) or _str(ev.get("focus_note")),
        "transcript_source": transcript_source,
        "review_status": requested_status,
        "review_status_label": REVIEW_STATUS_LABELS[requested_status],
        "data_isolation": {
            "original_facts_locked_from_adaptation": True,
            "ai_recommendations_require_creator_confirmation": True,
        },
        "core_diagnosis": core_diagnosis,
        "beats": beats,
        "shots": shots,
        "visual_dna_and_subtraction": visual_dna,
        "adaptation_blueprint": adaptation_blueprint,
    }

    # Resolve creator_fact_confirmed strictly from explicit creator action or unchanged prior confirmation.
    # Never allow AI-authored raw JSON to self-confirm missing core evidence.
    cov = result["core_diagnosis"]["evidence_coverage"]
    if creator_supplement_note is not None:
        cov["creator_supplement_note"] = _str(creator_supplement_note)
    prev_cov = (
        (existing_breakdown.get("core_diagnosis") or {}).get("evidence_coverage")
        if isinstance(existing_breakdown, dict)
        and isinstance(existing_breakdown.get("core_diagnosis"), dict)
        and isinstance((existing_breakdown.get("core_diagnosis") or {}).get("evidence_coverage"), dict)
        else {}
    )
    if not cov["creator_supplement_note"] and prev_cov.get("creator_supplement_note"):
        cov["creator_supplement_note"] = _str(prev_cov.get("creator_supplement_note"))

    current_facts_digest = _core_facts_digest(result)
    if creator_confirmed_facts:
        if cov["missing_affects_core_plot"] and not cov["creator_supplement_note"]:
            raise ManifestError("核心证据缺失时，创作者人工确认必须填写具体补充事实说明。")
        cov["creator_fact_confirmed"] = True
        cov["creator_fact_confirmed_at"] = utcnow()
        cov["creator_fact_confirmed_digest"] = current_facts_digest
        cov["creator_fact_confirmation_invalidated"] = False
    elif prev_cov.get("creator_fact_confirmed"):
        prev_digest = _str(prev_cov.get("creator_fact_confirmed_digest"))
        if prev_digest and prev_digest == current_facts_digest and cov["creator_supplement_note"]:
            cov["creator_fact_confirmed"] = True
            cov["creator_fact_confirmed_at"] = _str(prev_cov.get("creator_fact_confirmed_at"))
            cov["creator_fact_confirmed_digest"] = prev_digest
            cov["creator_fact_confirmation_invalidated"] = False
        else:
            cov["creator_fact_confirmed"] = False
            cov["creator_fact_confirmed_at"] = ""
            cov["creator_fact_confirmed_digest"] = ""
            cov["creator_fact_confirmation_invalidated"] = True

    validation = audit_breakdown(result, evidence=evidence, raw_shot_ids=raw_shot_ids)
    # Enforce honest degradation: never allow confirmed/ready_for_review if blocking core evidence/conflict exists.
    result["review_status"] = validation["completeness_level"]
    result["review_status_label"] = validation["completeness_label"]
    result["report_version"] = breakdown_report_version(result)
    result["validation"] = validation
    return result


def _esc_cell(text: Any) -> str:
    return _str(text).replace("|", "\\|").replace("\n", "<br>")


def _val_or_fallback(value: Any, legacy: bool, default: str = UNCONFIRMED_MARK) -> str:
    text = _str(value)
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
            col1 = f"{_str(beat.get('beat_id'))}（{_str(beat.get('phase'), '推进')}） / {_val_or_fallback(beat.get('time_range'), legacy)} / {shot_ref}"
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
                f"{_str(shot.get('shot_id'))} / "
                f"{_num(shot.get('start_sec')):.2f}s–{_num(shot.get('end_sec')):.2f}s{tc_tag} / "
                f"{_num(shot.get('duration_sec')):.2f}s"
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
                ("表情微表演", _val_or_fallback(shot.get("expression_micro_acting"), legacy)),
                ("视线互动", _val_or_fallback(shot.get("eyeline_interaction"), legacy)),
            ])
            col4 = _format_kv([
                ("说话人", _val_or_fallback(shot.get("speaker"), legacy)),
                ("对白", _val_or_fallback(shot.get("dialogue") or shot.get("dialogue_or_caption"), legacy)),
                ("旁白", _val_or_fallback(shot.get("narration"), legacy)),
                ("画外音", _val_or_fallback(shot.get("voiceover_offscreen"), legacy)),
                ("环境音", _val_or_fallback(shot.get("ambient_sound"), legacy)),
                ("音效", _val_or_fallback(shot.get("sfx"), legacy)),
                ("配乐", _val_or_fallback(shot.get("music"), legacy)),
                ("静默停顿", _val_or_fallback(shot.get("silence_pause"), legacy)),
                ("声音证据来源", _val_or_fallback(shot.get("sound_evidence_source"), legacy)),
            ])
            col5 = _format_kv([
                ("转场", _val_or_fallback(shot.get("transition"), legacy)),
                ("声音衔接", _val_or_fallback(shot.get("sound_bridge"), legacy)),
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
                note = _str(elem.get("inference_note"))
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
            dim = _str(item.get("dimension"))
            sub = _str(item.get("sub_dimension"))
            col1 = f"{_str(item.get('decision_id'))} / {dim}{('·' + sub) if sub else ''}"
            linked_e = "、".join(item.get("linked_elements") or [])
            linked_b = "、".join(item.get("linked_beats") or [])
            refs = " / ".join([x for x in (linked_e, linked_b) if x])
            col2 = _str(item.get("original_setting")) + (f"（关联：{refs}）" if refs else "")
            opts_text = "；".join(
                f"{o.get('option_id')}:{o.get('label')}{(' - ' + o.get('detail')) if o.get('detail') else ''}"
                for o in (item.get("options") or [])
            ) or UNCONFIRMED_MARK
            rec_text = _format_kv([
                ("推荐", _str(item.get("ai_recommended_option"), "无")),
                ("理由", _str(item.get("ai_recommendation_reason"), "—")),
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
    _atomic_write_text(paths["md"], markdown)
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
    note = _str(supplement_note)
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
    _atomic_write_text(paths["md"], cleaned)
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


def build_breakdown_llm_prompt(
    project: dict[str, Any],
    platform: dict[str, Any],
    evidence_prompt: str,
    shots: list[dict[str, Any]],
) -> str:
    brief = json.dumps(
        {
            "片名": project.get("title", ""),
            "目标平台": platform.get("name", project.get("platform", "")),
            "画幅": platform.get("aspect_ratio", ""),
            "镜头清单": [
                {
                    "shot_id": s["shot_id"],
                    "start_sec": s["start_sec"],
                    "end_sec": s["end_sec"],
                    "duration_sec": s["duration_sec"],
                    "cue_text": s.get("cue_text", ""),
                }
                for s in shots
            ],
        },
        ensure_ascii=False,
    )
    schema_hint = (
        "{\n"
        '  "review_status": "ready_for_review | needs_evidence",\n'
        '  "core_diagnosis": {\n'
        '    "one_liner": "一句话故事核",\n'
        '    "protagonist_desire_obstacle": "主角核心欲望及阻碍",\n'
        '    "target_audience_inference": "目标受众推测及判断依据（注明分析推断，不编造平台数据）",\n'
        '    "core_pain_point": "核心情感痛点",\n'
        '    "emotion_arc": "全片情绪主线",\n'
        '    "core_conflict_mechanism": "核心冲突及叙事机制",\n'
        '    "hook_3s": "黄金3秒钩子",\n'
        '    "twist_points": ["关键反转与信息增量1"],\n'
        '    "climax_release_mechanism": "高潮与情绪释放机制",\n'
        '    "ending_hook": "结尾收束或悬念机制",\n'
        '    "overall_av_style": "整体视听风格",\n'
        '    "evidence_boundary": "如实说明证据来源与限制",\n'
        '    "evidence_coverage": {\n'
        '      "full_video_read": "yes|partial|no|unconfirmed",\n'
        '      "full_timeline_confirmed": "yes|partial|no|unconfirmed",\n'
        '      "full_shot_cuts_confirmed": "yes|partial|no|unconfirmed",\n'
        '      "audio_listened": "yes|partial|no|unconfirmed",\n'
        '      "subtitle_or_transcript_available": "yes|partial|no|unconfirmed",\n'
        '      "unconfirmed_items": ["尚未确认项"],\n'
        '      "missing_affects_core_plot": false,\n'
        '      "has_unresolved_plot_conflict": false\n'
        "    }\n"
        "  },\n"
        '  "beats": [\n'
        '    {"beat_id": "B01", "phase": "起势|升温|反转|爆点|收束", "time_range": "00:00-00:05", "shot_ids": ["S01"], '
        '"plot_event": "实际发生事件", "info_delta": "观众获得的新信息", "knowledge_gap": "角色与观众信息差", '
        '"character_emotion": "人物情绪变化", "audience_cognition_emotion": "预期观众认知与情绪", '
        '"emotion_driver": "情绪驱动力", "retention_mechanisms": ["期待建立与落空"], '
        '"pacing_note": "节奏要点", "function": "叙事功能", "if_removed_loss": "删除该节拍损失", "inherit_guidance": "二创应继承叙事功能说明"}\n'
        "  ],\n"
        '  "shots": [\n'
        '    {"shot_id": "S01", "start_sec": 0.0, "end_sec": 3.0, "duration_sec": 3.0, "timecode_status": "confirmed|pending_review", '
        '"shot_size": "特写/近景/中景/全景", "camera_angle": "机位角度", "composition": "关键构图", "camera_movement": "运镜/未确认", '
        '"characters_in_frame": "出镜人物", "scene": "场景", "costume_makeup": "服化", "props_state": "道具与物理状态", '
        '"visual_action": "人物动作", "expression_micro_acting": "表情与微表演", "eyeline_interaction": "视线互动", '
        '"speaker": "说话人/无/未确认", "dialogue": "人物对白/无/未确认", "narration": "无/未确认", "voiceover_offscreen": "无/未确认", '
        '"ambient_sound": "环境音/未确认", "sfx": "特殊音效/未确认", "music": "配乐/未确认", "silence_pause": "静默停顿/未确认", '
        '"sound_evidence_source": "实际听辨|字幕|转写|人工补充|未确认", "transition": "硬切/未确认", '
        '"sound_bridge": "声音衔接/未确认", "emotional_effect": "情绪作用", "narrative_role": "叙事功能", "evidence_source": "直接观察"}\n'
        "  ],\n"
        '  "visual_dna_and_subtraction": {\n'
        '    "lighting_and_color": "光影色彩", "composition_and_texture": "构图质感", '
        '"original_actor_count": 2, "original_space_count": 1, "ai_subtraction_advice": ["人物与单空间减法建议"], '
        '"story_elements": [\n'
        '      {"element_id": "EL01", "category": "人物|人物关系|服装与造型|场景|道具", "name": "要素名", '
        '"key_traits": "关键特征", "story_function": "剧情功能", "evidence_shots": ["S01"], "timecodes": ["00:00-00:03"], "is_inferred": false}\n'
        "    ]\n"
        "  },\n"
        '  "adaptation_blueprint": {\n'
        '    "keep_skeleton": ["应继承的核心情绪与叙事机制"], "swap_dimensions": ["可替换维度"], '
        '"directions": [\n'
        '      {"id": "DIR-01", "title": "方案标题", "one_line_new_story": "一句话新故事", '
        '"core_characters_relations": "核心人物与关系", "core_conflict_motivation": "核心矛盾与动机", '
        '"inherited_mechanisms": ["继承机制"], "major_original_changes": ["原创变化"], "emotional_outlet": "情绪出口", '
        '"required_linkages": ["必要联动"], "potential_risks": ["潜在风险"], "target_space": "收敛单空间", '
        '"core_prop": "核心道具", "hook_idea": "3秒钩子", '
        '"comparison": {"emotional_resonance": "高/中（附简短理由）", "mechanism_inheritance": "完整/部分", '
        '"originality_space": "高/中", "plot_coherence": "高/中", "ai_production_difficulty": "低/中/高", "recommendation_summary": "综合推荐理由"}}\n'
        "    ],\n"
        '    "decision_menu": [\n'
        '      {"decision_id": "AD01", "dimension": "人物|人物关系|故事背景|核心剧情|视觉表达|道具|声音表达|故事结尾", '
        '"original_setting": "原片设定", "linked_elements": ["EL01"], "linked_beats": ["B01"], '
        '"options": [{"option_id": "OPT-1", "label": "具象替换方案1", "detail": "说明"}], '
        '"ai_recommended_option": "OPT-1", "ai_recommendation_reason": "推荐理由", '
        '"attribute_type": "core_narrative_function|linked_adaptation|free_adaptation", "linkage_rules": ["联动检查点"], "depends_on": []}\n'
        "    ]\n"
        "  }\n"
        "}"
    )
    return (
        "你是电影拉片师与爆款短剧改编策划。请基于真实提供的原片画面与文本证据，只输出严格合法的 V2.1 五模块 JSON（不要输出解释性前缀）。\n"
        "强制规则：\n"
        "1. 有证据如实填写；无法确认标「未确认」；确无且有证据标「无」；不适用标「不适用」；严禁省略字段或编造画面、声音、配乐、时间码或平台数据。\n"
        "2. 严禁凭单张静态截图断言连续运镜；严禁把字幕等同于实际听辨声音；严禁为适配 AI 生成时长提前合并原片镜头。\n"
        "3. 输出直接对应四张固定核心表（表1爆款机制与剧情节拍、表2逐镜视听、表3原片故事要素清单、表4二创改编决策表含2-3套整体方向定性比较与逐项菜单），绝不提前设计新片分镜、资产或提示词。\n"
        f"剧目资料：{brief}\n"
        f"采样与声音说明：{evidence_prompt}\n"
        f"请严格按如下 V2.1 JSON 结构输出：\n{schema_hint}"
    )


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
