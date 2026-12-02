from __future__ import annotations

import hashlib
import json
import re
from typing import Any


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


def text_value(value: Any, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).strip()
    return text if text else default


def str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [item for item in (text_value(v) for v in value) if item]
    if isinstance(value, str) and value.strip():
        return [part.strip(" -•\t") for part in re.split(r"[\n；;]+", value) if part.strip(" -•\t")]
    return []


def number_value(value: Any, default: float = 0.0) -> float:
    try:
        val = float(value)
        return round(val, 2)
    except (TypeError, ValueError):
        return round(default, 2)


def int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def bool_value(value: Any, default: bool = False) -> bool:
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
    text = text_value(value).lower()
    if text in {"yes", "true", "confirmed", "已确认", "是", "完整", "已读取", "已听辨"}:
        return "yes"
    if text in {"partial", "部分", "部分确认", "不完整"}:
        return "partial"
    if text in {"no", "false", "none", "否", "无", "未获取", "未听辨", "未读取"}:
        return "no"
    if text in {"unconfirmed", "unknown", "未确认", "待复核"}:
        return "unconfirmed"
    return default


def normalize_review_status(value: Any, default: str = "ready_for_review") -> str:
    raw = text_value(value)
    if raw in REVIEW_STATUS_LABELS:
        return raw
    if raw in REVIEW_STATUS_ALIASES:
        return REVIEW_STATUS_ALIASES[raw]
    return default


def normalize_category(value: Any) -> str:
    raw = text_value(value)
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


def normalize_attribute_type(value: Any) -> str:
    raw = text_value(value)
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


def parse_time_range(time_range: str) -> tuple[float | None, float | None, bool]:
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


def core_facts_digest(data: dict[str, Any]) -> str:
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


def normalize_evidence_coverage(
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
        "unconfirmed_items": str_list(src.get("unconfirmed_items")),
        "missing_affects_core_plot": bool_value(src.get("missing_affects_core_plot"), False),
        # Never trust raw JSON to self-confirm facts; resolved explicitly in validate_and_normalize_breakdown.
        "creator_fact_confirmed": False,
        "creator_supplement_note": text_value(src.get("creator_supplement_note")),
        "creator_fact_confirmed_at": "",
        "creator_fact_confirmed_digest": "",
        "creator_fact_confirmation_invalidated": False,
        "has_unresolved_plot_conflict": bool_value(src.get("has_unresolved_plot_conflict"), False),
        "unresolved_conflict_note": text_value(src.get("unresolved_conflict_note")),
        "inference_disclaimer": text_value(src.get("inference_disclaimer")) or DEFAULT_INFERENCE_DISCLAIMER,
    }
