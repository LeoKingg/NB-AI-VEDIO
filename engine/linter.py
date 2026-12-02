from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from .manifest import _approved_file_missing, abstract_entity_ids, known_asset_ids
from .registry import REGISTRY_ROOT, RegistryError, load_models, validate_model_patterns


PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME)\b|\[待填[^\]]*\]|<<[^>]+>>", re.IGNORECASE)
BRACE_TOKEN_RE = re.compile(r"\{\{([^}]+)\}\}")
DRAFT_BRACE_INNER_RE = re.compile(
    r"^\s*(?:TODO|TBD|FIXME|PLACEHOLDER|待填.*|填写.*|此处.*|xxx)\s*$",
    re.IGNORECASE,
)
SCENE_ASSET_BOKEH_RE = re.compile(
    r"虚化|散景|浅景深|焦外|大光圈|\bbokeh\b|\bshallow\s+depth\s+of\s+field\b",
    re.IGNORECASE,
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
TECH_TOKEN_RE = re.compile(
    r"\b(?:\d+(?:mm|fps|k|p|s)|"
    r"LED|LCD|OLED|RGB|RGBA|PNG|JPG|JPEG|WEBP|POV|HUD|UI|UX|SUV|BMW|VIP|BGM|SFX|HDR|LUT|RAW|ISO|"
    r"AI|3D|2D|VR|AR|GPS|SMS|APP|USB|TV|ID|CEO|ICU|CCTV|ATM|KTV|CBD|iPhone|iPad|MacBook|Kodak|ARRI)\b",
    re.IGNORECASE,
)
LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
REF_ROLE_HINT_RE = re.compile(
    r"(?:\{\{[^}]+\}\}|图\s*[1-9]|参考图|参考|角色|人物|背景|场景|空景|道具|风格|底图|涂鸦|Image\s*[1-9]|reference|@)",
    re.IGNORECASE,
)

DEFAULT_OBSERVATIONS_PATH = Path(__file__).resolve().parent.parent / "evolution" / "observations.md"
OBS_HEADING_RE = re.compile(r"^###\s+`(OBS-\d+)`｜(.+?)\s*$", re.MULTILINE)
OBS_STATUS_RE = re.compile(r"^- \*\*状态\*\*：\s*`([^`]+)`", re.MULTILINE)
OBS_SCOPE_RE = re.compile(r"^- \*\*涉及模型\s*/\s*环节\*\*：\s*(.+?)\s*$", re.MULTILINE)
ACTIVE_OBS_STATUSES = {"hypothesis", "observing", "ready-for-candidate"}
KNOWN_MODEL_SLUG_RE = re.compile(
    r"\b(?:nano-banana-2\.1|seedream-5\.5|seedance-2\.5|seedance-2\.0|chatgpt-image)\b",
    re.IGNORECASE,
)
GENERIC_STAGE_HINT_RE = re.compile(r"Stage\s*[01]|分镜|00_geometry_fact_card", re.IGNORECASE)
STYLE_MATRIX_MODEL_RE = re.compile(
    r"主力生图[^\n]*?\b(seedream-5\.5|nano-banana-2\.1|chatgpt-image)\b",
    re.IGNORECASE,
)
PROP_META_WORD_RE = re.compile(r"\b(?:film\s+)?prop\s+(?:sheet|card)\b", re.IGNORECASE)
GLASS_UNDER_RE = re.compile(
    r"\bunder(?:neath)?\s+(?:the\s+)?(?:clear\s+|thick\s+|8mm\s+|dusty\s+)*glass|玻璃板?下",
    re.IGNORECASE,
)
CURLED_EDGE_RE = re.compile(
    r"\b(?:curled|curling|lifting)\s+(?:edges?|corners?)\b|卷边|翘边",
    re.IGNORECASE,
)
INPLACE_EDIT_RE = re.compile(r"\bEdit\s+Image\s+1\b|同机位原位|原位编辑", re.IGNORECASE)
EDIT_LIGHT_TIME_RE = re.compile(
    r"\b(?:turn|switch|change|shift)\b[^.\n]{0,50}\b(?:night|dawn|dusk|sunset|overcast|lighting|lamp|afternoon|morning|autumn)\b"
    r"|(?:改为|切换为|重打光)[^，。\n]{0,20}(?:夜|清晨|傍晚|阴天|暮秋|顶光|光)",
    re.IGNORECASE,
)
EDIT_MULTI_CHAR_RE = re.compile(r"Image\s*2[\s\S]{0,260}Image\s*3|图\s*2[\s\S]{0,160}图\s*3", re.IGNORECASE)
EDIT_TABLETOP_PROP_RE = re.compile(
    r"\b(?:place|add|set)\b[^.\n]{0,50}\b(?:tabletop|table|bills|medicine|congee|watermelon|bowls?|dishes)\b"
    r"|桌面[^，。\n]{0,20}(?:摆|放|换)",
    re.IGNORECASE,
)
CLOCK_MENTION_RE = re.compile(r"\bwall\s+clock\b|挂钟", re.IGNORECASE)
CLOCK_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\b|\d{1,2}\s*点(?:半|\d{1,2}分?)?")


def active_observations_for_models(
    model_ids: set[str],
    observations_path: Path | None = None,
    include_generic: bool = False,
) -> list[dict[str, str]]:
    """Return active L1 observation entries matching the given model IDs."""
    path = observations_path or DEFAULT_OBSERVATIONS_PATH
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    matches = list(OBS_HEADING_RE.finditer(text))
    norm_models = {m.strip().lower() for m in model_ids if str(m).strip()}
    if not norm_models:
        return []
    results: list[dict[str, str]] = []
    for idx, m in enumerate(matches):
        obs_id = m.group(1)
        title = m.group(2).strip()
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        block = text[start:end]
        st_m = OBS_STATUS_RE.search(block)
        status = st_m.group(1).strip() if st_m else ""
        if status not in ACTIVE_OBS_STATUSES:
            continue
        sc_m = OBS_SCOPE_RE.search(block)
        scope = sc_m.group(1).strip() if sc_m else ""
        scope_lower = scope.lower()
        model_matched = any(mid in scope_lower for mid in norm_models)
        generic_matched = (
            include_generic
            and not KNOWN_MODEL_SLUG_RE.search(scope)
            and bool(GENERIC_STAGE_HINT_RE.search(scope))
        )
        if model_matched or generic_matched:
            results.append({"id": obs_id, "title": title, "status": status, "scope": scope})
    return results


def observation_preflight_findings(
    model_ids: set[str],
    observations_path: Path | None = None,
    include_generic: bool = False,
) -> list[Finding]:
    """Emit a single non-blocking P1 Pre-Flight/Post-Check reminder for active L1 observations."""
    active_obs = active_observations_for_models(
        model_ids,
        observations_path=observations_path,
        include_generic=include_generic,
    )
    if not active_obs:
        return []
    obs_labels = "、".join(f"{item['id']}({item['status']})" for item in active_obs)
    ready_ids = [item["id"] for item in active_obs if item["status"] == "ready-for-candidate"]
    ready_hint = f"；其中 {'、'.join(ready_ids)} 已满 3/3，可提报 evolution/candidates.md" if ready_ids else ""
    return [
        Finding(
            "P1",
            "ADV-OBS-PREFLIGHT",
            f"L1 观察本存在对应活跃条目：{obs_labels}。写词/核验前请扫描 evolution/observations.md 套用命中解法，出图核验后诚实结算计数{ready_hint}",
            None,
        )
    ]


@dataclass(frozen=True)
class Finding:
    level: str
    rule_id: str
    message: str
    unit_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _is_english_prompt(prompt: str, card: dict[str, Any]) -> bool:
    cleaned = TECH_TOKEN_RE.sub(" ", prompt)
    words = LATIN_WORD_RE.findall(cleaned)
    if not words:
        return False
    languages = [str(lang).lower() for lang in (card.get("capabilities", {}).get("languages") or [])]
    if languages == ["en"]:
        return True
    cjk_count = len(CJK_RE.findall(cleaned))
    latin_chars = sum(len(w) for w in words)
    if cjk_count == 0:
        return len(words) >= 2
    return len(words) >= 4 and latin_chars > cjk_count * 2


def _has_unfinished_placeholder(prompt: str, refs: list[Any], card: dict[str, Any]) -> bool:
    if PLACEHOLDER_RE.search(prompt):
        return True
    brace_tokens = BRACE_TOKEN_RE.findall(prompt)
    if not brace_tokens:
        return False
    if any(DRAFT_BRACE_INNER_RE.fullmatch(tok) for tok in brace_tokens):
        return True
    supports_alias = bool((card.get("capabilities") or {}).get("supports_alias_refs"))
    if supports_alias and refs:
        return False
    return True


def _hook_camera_prestaging_advisory(
    unit_id: str,
    unit: dict[str, Any],
    data: dict[str, Any],
    card: dict[str, Any],
) -> list[Finding]:
    del card
    if unit.get("layer") != "shot":
        return []
    move = str(unit.get("planned_camera_move") or "").strip().lower()
    if move not in {"rack-focus", "dolly-out", "pan", "crane"}:
        return []
    shot_id = unit.get("shot_id")
    if not shot_id:
        return []
    siblings = [u for u in data.get("units", {}).values() if u.get("shot_id") == shot_id]
    slots = {str(u.get("keyframe_slot") or "start") for u in siblings}
    if "end" not in slots and str(unit.get("keyframe_slot") or "start") == "start":
        return [
            Finding(
                "P1",
                "ADV-PRESTAGE-END",
                f"镜头计划运镜为 '{move}'，如幅度较大或需明确落点焦平面，建议为 {shot_id} 增配 end 关键帧槽",
                unit_id,
            )
        ]
    return []


def _hook_space_asset_clarity_advisory(
    unit_id: str,
    unit: dict[str, Any],
    data: dict[str, Any],
    card: dict[str, Any],
) -> list[Finding]:
    del data, card
    if unit.get("layer") != "entity" or unit.get("entity_group") != "spaces":
        return []
    prompt = str(unit.get("prompt") or "")
    if SCENE_ASSET_BOKEH_RE.search(prompt):
        return [
            Finding(
                "P1",
                "ADV-SCENE-ASSET-BOKEH",
                "空间资产底图建议保持全画面清晰可读，避免景深虚化糊掉门窗与家具几何锚点（虚化留到正片分镜首帧再写）",
                unit_id,
            )
        ]
    return []


HOOK_REGISTRY: dict[str, Callable[[str, dict[str, Any], dict[str, Any], dict[str, Any]], list[Finding]]] = {
    "camera_prestaging_advisory": _hook_camera_prestaging_advisory,
    "space_asset_clarity_advisory": _hook_space_asset_clarity_advisory,
}


def lint_manifest(
    data: dict[str, Any],
    registry_root: Path | None = None,
    project_root: Path | None = None,
    mode: str = "ready",
    unit_ids: set[str] | None = None,
    observations_path: Path | None = None,
) -> list[Finding]:
    """Run deterministic P0 engineering gates and P1 advisory checks.

    mode:
      - "ready" (default): referenced units must already have an approved version (and file on disk if project_root set).
      - "plan": planning-stage lint; unapproved upstream references emit P1 ADV-REF-PENDING instead of P0.
    """
    if mode not in {"ready", "plan"}:
        raise ValueError(f"Unsupported lint mode: {mode}")
    findings: list[Finding] = []
    if not data.get("project", {}).get("script_locked"):
        findings.append(Finding("P0", "ENG-SCRIPT-LOCK", "Script is not locked"))
    models = load_models(registry_root or REGISTRY_ROOT)
    known = known_asset_ids(data)
    abstract_ids = abstract_entity_ids(data)
    units_map = data.get("units", {})
    hero = units_map.get("HERO-LOOKDEV")
    hero_approved = bool(
        hero
        and hero.get("review_status", "approved") == "approved"
        and hero.get("approved_version")
        and not hero.get("dirty")
        and not _approved_file_missing(hero, project_root)
    )
    hero_plan_warned = False
    used_models: set[str] = set()
    used_image_models: set[str] = set()
    has_dynamic_clock = False
    if project_root is not None:
        geo_path = project_root / "00_geometry_fact_card.md"
        if geo_path.is_file():
            geo_text = geo_path.read_text(encoding="utf-8", errors="replace")
            has_dynamic_clock = ("动态时间锚点" in geo_text) and ("挂钟" in geo_text or "clock" in geo_text.lower())

    for unit_id, unit in units_map.items():
        if unit_ids is not None and unit_id not in unit_ids:
            continue
        prompt = str(unit.get("prompt") or "")
        unit_kind = str(unit.get("kind") or "image")
        model_id = str(unit.get("model") or data.get("project", {}).get("default_image_model", ""))
        card = models.get(model_id)
        if not card:
            findings.append(Finding("P0", "ENG-MODEL", f"Unknown model: {model_id}", unit_id))
            continue
        used_models.add(model_id)
        if unit_kind == "image":
            used_image_models.add(model_id)
        validate_model_patterns(card, model_id)
        if card.get("status", "active") != "active" or (card.get("category") and card.get("category") != unit_kind):
            findings.append(
                Finding(
                    "P0",
                    "ENG-MODEL-STAGE",
                    f"Model {model_id} ({card.get('category')}/{card.get('status')}) cannot execute {unit_kind} unit",
                    unit_id,
                )
            )
        if unit.get("layer") == "shot" and not hero_approved:
            if mode == "ready":
                findings.append(
                    Finding(
                        "P0",
                        "ENG-HERO-NOT-APPROVED",
                        "HERO-LOOKDEV must be approved (non-dirty, on disk) before ready-mode shot lint",
                        unit_id,
                    )
                )
            elif not hero_plan_warned:
                findings.append(
                    Finding(
                        "P1",
                        "ADV-HERO-PENDING",
                        "HERO-LOOKDEV 尚未定稿过审，请先完成阶段 0 定调帧再放行整幕静态出图",
                        "HERO-LOOKDEV",
                    )
                )
                hero_plan_warned = True

        if not prompt.strip():
            findings.append(Finding("P0", "ENG-EMPTY-PROMPT", "Prompt is empty", unit_id))
        refs = unit.get("refs", []) or []
        if _has_unfinished_placeholder(prompt, refs, card):
            findings.append(Finding("P0", "ENG-TODO", "Prompt contains an unfinished placeholder", unit_id))

        caps = card.get("capabilities") or {}
        aspect = unit.get("aspect_ratio")
        supported_ratios = caps.get("aspect_ratios") or []
        if aspect and supported_ratios and str(aspect) not in supported_ratios:
            findings.append(
                Finding("P0", "ENG-ASPECT-RATIO", f"Aspect ratio {aspect} not supported by {model_id}", unit_id)
            )
        resolution = unit.get("resolution")
        supported_res = caps.get("resolutions") or []
        if resolution and supported_res and str(resolution) not in supported_res:
            findings.append(
                Finding("P0", "ENG-RESOLUTION", f"Resolution {resolution} not supported by {model_id}", unit_id)
            )

        max_refs = int(caps.get("max_refs", 0) or 0)
        if max_refs and len(refs) > max_refs:
            findings.append(Finding("P0", "ENG-MAX-REFS", f"Reference count {len(refs)} exceeds {max_refs}", unit_id))
        for ref in refs:
            if ref not in known:
                findings.append(Finding("P0", "ENG-MISSING-REF", f"Unknown reference: {ref}", unit_id))
                continue
            referenced = units_map.get(ref)
            if referenced is None:
                if ref in abstract_ids:
                    findings.append(
                        Finding(
                            "P0",
                            "ENG-REF-ABSTRACT-ENTITY",
                            f"Reference {ref} is an abstract entity ID; bind a concrete asset unit ID instead",
                            unit_id,
                        )
                    )
                elif mode == "plan":
                    findings.append(Finding("P1", "ADV-REF-PENDING", f"Reference has no unit in manifest yet: {ref}", unit_id))
                else:
                    findings.append(
                        Finding(
                            "P0",
                            "ENG-REF-NO-UNIT",
                            f"Reference {ref} is declared in entities but has no prompt unit in manifest",
                            unit_id,
                        )
                    )
                continue

            if referenced.get("dirty"):
                if mode == "plan":
                    findings.append(Finding("P1", "ADV-REF-PENDING", f"Reference is dirty and pending re-approval: {ref}", unit_id))
                else:
                    findings.append(
                        Finding("P0", "ENG-REF-DIRTY", f"Reference is dirty and must be re-approved: {ref}", unit_id)
                    )
                continue

            approved = referenced.get("approved_version")
            record = next((item for item in referenced.get("versions", []) if item.get("version") == approved), None)
            is_approved = bool(approved and record is not None and referenced.get("review_status", "approved") == "approved")
            if not is_approved:
                if mode == "plan":
                    findings.append(Finding("P1", "ADV-REF-PENDING", f"Reference not approved yet: {ref}", unit_id))
                else:
                    findings.append(
                        Finding("P0", "ENG-REF-NOT-APPROVED", f"Reference has no approved version: {ref}", unit_id)
                    )
            elif project_root is not None:
                relative = record.get("file")
                base = project_root.resolve()
                target = (base / str(relative)).resolve() if relative else None
                if target is None or (target != base and base not in target.parents) or not target.is_file():
                    findings.append(
                        Finding("P0", "ENG-REF-NOT-ON-DISK", f"Approved reference file is missing: {ref}", unit_id)
                    )

        speaker_id = str(unit.get("speaker_id") or "").strip()
        if speaker_id:
            actors_bucket = data.get("entities", {}).get("actors", {})
            if speaker_id not in actors_bucket:
                findings.append(Finding("P0", "ENG-UNKNOWN-SPEAKER", f"Unknown speaker_id actor: {speaker_id}", unit_id))

        state_tags = unit.get("state_tags") or {}
        if not isinstance(state_tags, dict):
            findings.append(Finding("P0", "ENG-STATE", "state_tags must be a prop->state mapping", unit_id))
        else:
            props_bucket = data.get("entities", {}).get("props", {})
            for prop_id, state_id in state_tags.items():
                states = props_bucket.get(prop_id, {}).get("states", {})
                if state_id not in states:
                    findings.append(Finding("P0", "ENG-STATE", f"Unknown state {prop_id}:{state_id}", unit_id))

        requires_cn = bool(caps.get("require_cn_translation_when_en"))
        if requires_cn and _is_english_prompt(prompt, card) and not str(unit.get("prompt_cn") or "").strip():
            findings.append(Finding("P0", "ENG-BILINGUAL", "English prompt requires a Chinese translation", unit_id))

        for rule in card.get("hard_forbidden_patterns", []):
            pattern = str(rule.get("pattern", ""))
            try:
                matched = re.search(pattern, prompt, re.IGNORECASE)
            except re.error as exc:
                raise RegistryError(f"Invalid regex in model '{model_id}' rule '{rule.get('rule_id', 'MODEL-HARD')}': {exc}") from exc
            if matched and rule.get("rule_id") != "ENG-TODO":
                findings.append(
                    Finding("P0", str(rule.get("rule_id", "MODEL-HARD")), str(rule.get("message", "Model rule violation")), unit_id)
                )

        for rule in card.get("soft_warning_patterns", []):
            pattern = str(rule.get("pattern", ""))
            try:
                matched = re.search(pattern, prompt, re.IGNORECASE)
            except re.error as exc:
                raise RegistryError(f"Invalid regex in model '{model_id}' rule '{rule.get('rule_id', 'MODEL-SOFT')}': {exc}") from exc
            if matched:
                findings.append(
                    Finding("P1", str(rule.get("rule_id", "MODEL-SOFT")), str(rule.get("message", "Model advisory")), unit_id)
                )

        # P1 advisory heuristics (never block).
        advisory = card.get("advisory") or {}
        compact_len = len(re.sub(r"\s+", "", prompt))
        soft_min = int(advisory.get("soft_min_chars", 0) or 0)
        soft_max = int(advisory.get("soft_max_chars", 0) or 0)
        if soft_min and 0 < compact_len < soft_min:
            findings.append(
                Finding("P1", "ADV-PROMPT-SHORT", f"提示词较短（{compact_len} 字符），请确认画面与光影信息已充分表达", unit_id)
            )
        if soft_max and compact_len > soft_max:
            findings.append(
                Finding("P1", "ADV-PROMPT-LONG", f"提示词较长（{compact_len} 字符），建议检查是否存在冗余信息稀释重点", unit_id)
            )
        if advisory.get("check_ref_role_assignment") and len(refs) >= 2 and not REF_ROLE_HINT_RE.search(prompt):
            findings.append(
                Finding("P1", "ADV-REF-ROLE", "绑定了多张参考图，建议在提示词中明确每张参考图各自负责人物、空间或道具", unit_id)
            )

        for hook_name in card.get("hooks", []) or []:
            hook = HOOK_REGISTRY.get(str(hook_name))
            if hook:
                findings.extend(hook(unit_id, unit, data, card))

        if (
            model_id == "nano-banana-2.1"
            and (unit.get("layer") == "entity" or unit.get("entity_group") == "props")
            and PROP_META_WORD_RE.search(prompt)
        ):
            findings.append(
                Finding(
                    "P1",
                    "ADV-PROP-META-WORDS",
                    "Nano Banana 2.1 道具/资产提示词包含 'prop sheet/card' 制片元词，易把标签文字印进画面；建议改写为纯物理棚拍描述",
                    unit_id,
                )
            )
        if GLASS_UNDER_RE.search(prompt) and CURLED_EDGE_RE.search(prompt):
            findings.append(
                Finding(
                    "P1",
                    "ADV-GLASS-CURLED-CONFLICT",
                    "同时写了“玻璃板下压物”与“curled/卷边”，易诱导模型丢弃玻璃板；压平物请移除卷边词并刻画厚玻璃物理反光/斜边",
                    unit_id,
                )
            )
        if (
            unit.get("layer") in {"shot", "hero"}
            and INPLACE_EDIT_RE.search(prompt)
            and EDIT_LIGHT_TIME_RE.search(prompt)
            and EDIT_MULTI_CHAR_RE.search(prompt)
            and EDIT_TABLETOP_PROP_RE.search(prompt)
        ):
            findings.append(
                Finding(
                    "P1",
                    "ADV-EDIT-OVERLOAD",
                    "同机位原位 Edit 单轮同时叠加跨时段重打光、双人入画与满桌道具，易触发 15%-20% 隐式裁切推近；建议拆为「空景底板 → 原位落人」两步法",
                    unit_id,
                )
            )
        if (
            has_dynamic_clock
            and unit.get("layer") == "shot"
            and CLOCK_MENTION_RE.search(prompt)
            and not CLOCK_TIME_RE.search(prompt)
        ):
            findings.append(
                Finding(
                    "P1",
                    "ADV-TIME-ANCHOR-MISSING",
                    "《空间既定几何事实卡》已将挂钟列为动态时间锚点，本镜提及挂钟但未显式指定目标时刻（如 2:30 / 11:20），易默退母板读数",
                    unit_id,
                )
            )

    default_img = str(data.get("project", {}).get("default_image_model") or "").strip()
    if unit_ids is None and default_img and used_image_models and default_img not in used_image_models:
        findings.append(
            Finding(
                "P1",
                "ADV-MODEL-DRIFT",
                f"manifest.project.default_image_model={default_img!r} 与实际图片单元模型 {sorted(used_image_models)} 不一致，建议运行 studio.py set-project <slug> --image-model <model> 对齐",
                None,
            )
        )
    if project_root is not None and default_img:
        sm_path = project_root / "00_style_matrix.md"
        if sm_path.is_file():
            sm_match = STYLE_MATRIX_MODEL_RE.search(sm_path.read_text(encoding="utf-8", errors="replace"))
            if sm_match and sm_match.group(1).lower() != default_img.lower():
                findings.append(
                    Finding(
                        "P1",
                        "ADV-MODEL-DRIFT",
                        f"00_style_matrix.md 声明主力生图={sm_match.group(1)}，与 manifest.project.default_image_model={default_img} 不一致",
                        None,
                    )
                )

    findings.extend(
        observation_preflight_findings(
            used_models,
            observations_path=observations_path,
            include_generic=(registry_root is None or observations_path is not None),
        )
    )
    return findings


def summary(findings: list[Finding]) -> dict[str, Any]:
    p0 = sum(item.level == "P0" for item in findings)
    p1 = sum(item.level == "P1" for item in findings)
    return {"status": "PASS" if p0 == 0 else "FAIL", "p0": p0, "p1": p1, "findings": [item.to_dict() for item in findings]}
