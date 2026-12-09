from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from .project_state import abstract_entity_ids, is_approved_file_missing, known_asset_ids, normalize_act_id
from .registry import (
    KNOWN_MODEL_SLUG_RE, REGISTRY_ROOT, RegistryError, compile_pattern, compiled_rule_patterns,
    load_common_advisories, load_models, style_matrix_model,
)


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
OBS_SOLUTION_RE = re.compile(r"^- \*\*候选解法\*\*：([\s\S]*?)(?=^- \*\*|\Z)", re.MULTILINE)
NB_WEAK_SPACE_LOCK_RE = re.compile(r"\bImage\s*1\s+(?:sets|provides|supplies)\b", re.IGNORECASE)
NB_REFRAME_OR_EDIT_OPEN_RE = re.compile(
    r"\b(?:Combine\s+the\s+provided|Create\s+a\s+new|Edit\s+Image\s*1)\b",
    re.IGNORECASE,
)
PROP_EXCLUDE_PHRASE_RE = re.compile(r"\b(?:ignoring|without|exclude)\b|不继承|不含", re.IGNORECASE)
ACTIVE_OBS_STATUSES = {"hypothesis", "observing", "ready-for-candidate"}
GENERIC_STAGE_HINT_RE = re.compile(r"Stage\s*[01]|分镜|00_geometry_fact_card", re.IGNORECASE)
CLOCK_MENTION_RE = re.compile(r"\bwall\s+clock\b|挂钟", re.IGNORECASE)
CLOCK_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\b|\d{1,2}\s*点(?:半|\d{1,2}分?)?")
STATE_TRANSITION_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*(?:->|→)\s*([A-Za-z0-9_.-]+)(?:\s*\|\s*(.+?))?\s*$")
LENS_MM_RE = re.compile(
    r"(?<![A-Za-z0-9])(18|21|24|28|32|35|40|50|65|85|100|135)\s*mm\b"
    r"(?!\s*(?:胶片|彩色负片|黑白负片|负片|底片|颗粒|电影胶片|film|color\s+negative|negative|grain|stock|cinema\s+film))",
    re.IGNORECASE,
)
GREY_BACKDROP_RE = re.compile(r"纯灰底|neutral\s+gr[ae]y|gr[ae]y\s+(?:studio|backdrop|background)", re.IGNORECASE)
GREY_ENV_LIGHT_RE = re.compile(
    r"霓虹|neon|夜景|night\s+street|雨夜|rainy\s+night|夕阳|sunset|黄昏|dusk|路灯|streetlight|月光|moonlight|暖钨丝吊灯|warm\s+tungsten\s+lamp",
    re.IGNORECASE,
)
GENERIC_FACE_CLICHE_RE = re.compile(
    r"瓜子脸|网红脸|精致五官|绝世美女|帅气逼人|完美对称脸|flawless\s+porcelain\s+skin|perfect\s+symmetrical\s+face|generic\s+handsome|instagram\s+model",
    re.IGNORECASE,
)
PLATFORM_REDLINE_RE = re.compile(
    r"(?:安全区|字幕区|遮挡区|底部\s*\d+%|safe\s*zone|subtitle\s*zone|bottom\s+\d+%|"
    r"(?:占画面|画面底部|顶部|右侧|左侧)\s*\d+%|"
    r"(?<!50)\b(?:10|15|20|25|28|30|35|40|60|70|75|80)%\s*(?:frame|height|width|bottom|top|area)|"
    r"黄金三秒|黄金3秒|爽点钩子|反派工具人|留存钩子|情绪爆点)",
    re.IGNORECASE,
)
BACK_OR_EWS_RE = re.compile(
    r"背影|背身|背面|极远景|大远景|航拍远景|\b(?:from\s+behind|back\s+view|extreme\s+wide\s+shot|extreme\s+long\s+shot)\b",
    re.IGNORECASE,
)
OFFSCREEN_DIALOGUE_RE = re.compile(
    r"画外音|旁白|听者反应|反应镜|\b(?:V\.O\.|O\.S\.|offscreen|voiceover|reaction)\b",
    re.IGNORECASE,
)
FACELESS_HANDS_RE = re.compile(
    r"俯拍手部|仅拍双手|只拍手|无脸|不露脸|手部特写|\b(?:hands[- ]only|top[- ]down\s+hands|faceless|no\s+face\s+visible)\b",
    re.IGNORECASE,
)
SHOT_SIZE_BUCKETS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("wide", re.compile(r"大远景|远景|全景|\b(?:extreme\s+wide|wide|full|establishing)\s+(?:shot|frame)\b", re.IGNORECASE)),
    ("medium", re.compile(r"中全景|中景|中近景|\b(?:medium|two-shot|over-the-shoulder|OTS)\b", re.IGNORECASE)),
    ("close", re.compile(r"大特写|极特写|特写|近景|\b(?:close-up|extreme\s+close-up|macro|insert)\b", re.IGNORECASE)),
    ("angle", re.compile(r"俯拍|仰拍|微仰|微俯|荷兰角|鸟瞰|蚁视|\b(?:low-angle|high-angle|worm's-eye|bird's-eye|dutch\s+angle|POV)\b", re.IGNORECASE)),
)
REF_EXCLUDE_HINT_RE = re.compile(
    r"不继承|不含|去除|移除|空手|不再持|已交出|without|exclude|do\s+not\s+inherit|empty[\s-]hand",
    re.IGNORECASE,
)
SLOT_RANK = {"start": 0, "mid": 1, "end": 2}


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
            sol_m = OBS_SOLUTION_RE.search(block)
            sol_raw = sol_m.group(1) if sol_m else ""
            sol_clean = re.sub(r"[`*_>#]+", "", sol_raw)
            sol_clean = re.sub(r"\s+", " ", sol_clean).strip()
            if len(sol_clean) > 220:
                sol_clean = sol_clean[:217].rstrip() + "..."
            results.append({"id": obs_id, "title": title, "status": status, "scope": scope, "solution": sol_clean})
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


def _shot_sort_key(item: tuple[str, dict[str, Any]]) -> tuple[float, str, int, str]:
    uid, unit = item
    raw_order = unit.get("shot_order")
    try:
        order_num = float(raw_order) if raw_order is not None and not isinstance(raw_order, bool) else float("inf")
    except (TypeError, ValueError):
        order_num = float("inf")
    slot_rank = SLOT_RANK.get(str(unit.get("keyframe_slot") or "start").strip().lower(), 3)
    return (order_num, str(unit.get("shot_id") or uid), slot_rank, uid)


def _check_prop_state_continuity(data: dict[str, Any], unit_ids: set[str] | None) -> list[Finding]:
    """Verify cross-shot prop state continuity and warn when changed props collide with old actor cards."""
    findings: list[Finding] = []
    units_map = data.get("units", {})
    entities = data.get("entities", {})
    props_bucket = entities.get("props", {})
    actors_bucket = entities.get("actors", {})

    actor_unit_ids: set[str] = set()
    for actor in actors_bucket.values():
        if isinstance(actor, dict):
            for aid in actor.get("anchors") or []:
                actor_unit_ids.add(str(aid))
    for uid, u in units_map.items():
        if u.get("layer") == "entity" and u.get("entity_group") == "actors":
            actor_unit_ids.add(uid)

    shots_by_act: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for uid, unit in units_map.items():
        if unit.get("layer") == "shot":
            act_key = normalize_act_id(unit.get("act")) or "00"
            shots_by_act.setdefault(act_key, []).append((uid, unit))

    # G3-05: carry prop states across acts chronologically instead of resetting per act.
    current_state: dict[str, tuple[str, str]] = {}
    initial_seen: dict[str, str] = {}

    for _act_key, act_items in sorted(shots_by_act.items()):
        act_items.sort(key=_shot_sort_key)

        for uid, unit in act_items:
            emit = unit_ids is None or uid in unit_ids
            state_tags = unit.get("state_tags")
            state_transitions = unit.get("state_transitions")
            handled_props: set[str] = set()

            if isinstance(state_transitions, dict):
                for prop_id, raw_spec in state_transitions.items():
                    prop_entry = props_bucket.get(prop_id)
                    if not isinstance(prop_entry, dict):
                        continue
                    states = prop_entry.get("states") or {}
                    match = STATE_TRANSITION_RE.match(str(raw_spec))
                    if not match:
                        continue
                    from_st, to_st, _ = match.groups()
                    if from_st not in states or to_st not in states:
                        continue
                    if isinstance(state_tags, dict) and prop_id in state_tags and state_tags[prop_id] != to_st:
                        continue
                    prev = current_state.get(prop_id)
                    if prev is not None and prev[0] != from_st and emit:
                        findings.append(
                            Finding(
                                "P0",
                                "ENG-STATE-CONTINUITY",
                                f"道具 {prop_id} 状态链断裂：前序镜头 {prev[1]} 终态为 {prev[0]}，本镜 state_transitions 却从 {from_st} 起算",
                                uid,
                            )
                        )
                    initial_seen.setdefault(prop_id, from_st)
                    current_state[prop_id] = (to_st, uid)
                    handled_props.add(prop_id)

            if isinstance(state_tags, dict):
                for prop_id, cur_st in state_tags.items():
                    if prop_id in handled_props:
                        continue
                    prop_entry = props_bucket.get(prop_id)
                    if not isinstance(prop_entry, dict):
                        continue
                    if cur_st not in (prop_entry.get("states") or {}):
                        continue
                    prev = current_state.get(prop_id)
                    if prev is not None and prev[0] != cur_st and emit:
                        findings.append(
                            Finding(
                                "P0",
                                "ENG-STATE-CONTINUITY",
                                f"道具 {prop_id} 状态无事件跳变或复位：前序镜头 {prev[1]} 为 {prev[0]}，本镜未登记 state_transitions 却变为 {cur_st}",
                                uid,
                            )
                        )
                    initial_seen.setdefault(prop_id, str(cur_st))
                    current_state[prop_id] = (str(cur_st), uid)

            if not emit:
                continue

            ref_excludes = unit.get("ref_excludes") if isinstance(unit.get("ref_excludes"), dict) else {}
            prompt_text = str(unit.get("prompt") or "")
            prompt_cn_text = str(unit.get("prompt_cn") or "")
            combined_prompt = f"{prompt_text}\n{prompt_cn_text}"
            refs = [str(r) for r in (unit.get("refs") or [])]
            for prop_id, (cur_st, _) in current_state.items():
                prop_entry = props_bucket.get(prop_id) if isinstance(props_bucket.get(prop_id), dict) else {}
                prop_name = str(prop_entry.get("name") or "").strip()
                prop_tokens = [prop_name] if prop_name else []
                for alias in [prop_entry.get("en_name"), *(prop_entry.get("aliases") or [])]:
                    if str(alias or "").strip():
                        prop_tokens.append(str(alias).strip())

                # Bilingual stale-state contamination check across states (e.g., English prompt echoing S0 tokens when S1 is active).
                states_map = prop_entry.get("states") if isinstance(prop_entry.get("states"), dict) else {}
                states_en_map = prop_entry.get("states_en") if isinstance(prop_entry.get("states_en"), dict) else {}
                active_tokens = {
                    tok.lower()
                    for tok in re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]{2,}", f"{states_map.get(cur_st, '')} {states_en_map.get(cur_st, '')}")
                }
                for st_key, st_desc in states_map.items():
                    if st_key == cur_st:
                        continue
                    other_desc = f"{st_desc} {states_en_map.get(st_key, '')}"
                    stale_tokens = [
                        tok
                        for tok in re.findall(r"[A-Za-z]{4,}|[\u4e00-\u9fff]{2,}", other_desc)
                        if tok.lower() not in active_tokens and tok not in prop_tokens
                    ]
                    if stale_tokens and any(
                        (
                            re.search(rf"\b{re.escape(tok)}\b", combined_prompt, re.IGNORECASE)
                            if tok.isascii()
                            else tok in combined_prompt
                        )
                        for tok in stale_tokens
                    ) and not REF_EXCLUDE_HINT_RE.search(combined_prompt):
                        findings.append(
                            Finding(
                                "P1",
                                "ADV-PROP-BILINGUAL-CONTAMINATION",
                                f"道具 {prop_id}（{prop_name or prop_id}）当前态为 {cur_st}，但提示词出现疑似旧态 {st_key} 描写，请核对中英双语是否污染",
                                uid,
                            )
                        )
                        break

                if cur_st == initial_seen.get(prop_id) or not prop_tokens:
                    continue
                for ref_id in refs:
                    if ref_id not in actor_unit_ids:
                        continue
                    ref_u = units_map.get(ref_id) or {}
                    ref_prompt = f"{ref_u.get('prompt') or ''}\n{ref_u.get('prompt_cn') or ''}".lower()
                    if not any(tok.lower() in ref_prompt for tok in prop_tokens):
                        continue
                    excluded = bool(str(ref_excludes.get(ref_id) or "").strip()) or bool(REF_EXCLUDE_HINT_RE.search(combined_prompt))
                    if not excluded:
                        findings.append(
                            Finding(
                                "P1",
                                "ADV-REF-PROP-CARRYOVER",
                                f"道具 {prop_id}（{prop_name or prop_tokens[0]}）已变更至 {cur_st}，但参考图 {ref_id} 正文含旧道具描写且未在 ref_excludes 或提示词中排除旧道具继承",
                                uid,
                            )
                        )

    return findings


def _check_cinematic_variety(data: dict[str, Any], unit_ids: set[str] | None) -> list[Finding]:
    """Emit non-blocking P1 advisories when an act degenerates into uniform 50mm locked medium shots (calibrated by genre track)."""
    if unit_ids is not None:
        return []
    proj = data.get("project") or {}
    genre_track = str(proj.get("genre_track") or "boutique_short").strip().lower()
    style_mode = str(proj.get("style_mode") or "realistic").strip().lower()
    proj_static_exempt = bool(proj.get("static_camera_exempt"))

    units_map = data.get("units", {})
    shots_by_act: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for uid, unit in units_map.items():
        if unit.get("layer") == "shot" and str(unit.get("keyframe_slot") or "start") == "start":
            act_key = normalize_act_id(unit.get("act")) or "01"
            shots_by_act.setdefault(act_key, []).append((uid, unit))

    findings: list[Finding] = []
    min_monotony_shots = 5 if (genre_track == "serial_drama" or style_mode == "comic") else 4
    min_hero_check_shots = 5 if genre_track == "serial_drama" else 3
    camera_ratio_limit = 0.85 if (genre_track == "serial_drama" or style_mode == "comic") else 0.75

    for act_key, items in sorted(shots_by_act.items()):
        total = len(items)
        act_exempt = proj_static_exempt or any(bool(u.get("static_camera_exempt")) for _, u in items)
        locked_cnt = 0
        hero_cnt = 0
        lens_values: list[str] = []
        size_buckets_seen: set[str] = set()

        for _, unit in items:
            move = str(unit.get("planned_camera_move") or "").strip().lower()
            if not move or move == "locked":
                locked_cnt += 1
            if str(unit.get("shot_tier") or "").strip().lower() == "hero":
                hero_cnt += 1
            prompt = str(unit.get("prompt") or "") + "\n" + str(unit.get("prompt_cn") or "")
            explicit_lens = str(unit.get("lens_mm") or "").strip()
            if explicit_lens:
                lens_values.append(explicit_lens.lower().rstrip("mm"))
            else:
                lenses = LENS_MM_RE.findall(prompt)
                if lenses:
                    lens_values.append(lenses[0])
            explicit_size = str(unit.get("shot_size") or "").strip()
            if explicit_size:
                size_buckets_seen.add(explicit_size.lower())
            for bucket_name, pat in SHOT_SIZE_BUCKETS:
                if pat.search(prompt):
                    size_buckets_seen.add(bucket_name)

        if total >= min_monotony_shots and not (genre_track == "boutique_short" and act_exempt):
            if locked_cnt / total > camera_ratio_limit:
                findings.append(
                    Finding(
                        "P1",
                        "ADV-CINEMA-MONOTONY-CAMERA",
                        f"第 {act_key} 幕 {locked_cnt}/{total} 镜均为固定机位（>{int(camera_ratio_limit * 100)}%），建议按二八配额为高潮/转折镜解锁 dolly-in / track / follow / rack-focus / arc 等动机运镜（若为刻意定机位美学可声明 static_camera_exempt: true）",
                        None,
                    )
                )
            if lens_values:
                top_lens = max(set(lens_values), key=lens_values.count)
                if lens_values.count(top_lens) / total >= 0.8 and len(size_buckets_seen) <= 1:
                    findings.append(
                        Finding(
                            "P1",
                            "ADV-CINEMA-MONOTONY-FRAMING",
                            f"第 {act_key} 幕 {lens_values.count(top_lens)}/{total} 镜集中于 {top_lens}mm 且景别/机位角度缺乏反差，建议拉出远近景别、广角/长焦与高低视角对比",
                            None,
                        )
                    )
        if total >= min_hero_check_shots and hero_cnt == 0:
            findings.append(
                Finding(
                    "P1",
                    "ADV-HERO-QUOTA-MISSING",
                    f"第 {act_key} 幕共 {total} 镜但未标定任何 `shot_tier: hero` 重点表现力镜头，建议划定 20%–30% 高潮/钩子镜优先分配复杂运镜与多候选采样",
                    None,
                )
            )
    return findings


def _check_gate2_and_style_rules(
    data: dict[str, Any],
    models: dict[str, dict[str, Any]],
    project_root: Path | None,
    mode: str,
    unit_ids: set[str] | None,
) -> list[Finding]:
    """Static linter rules for G2-05 (Layer-1 style lock, A-tier geometry card, grey card light ban, face clichés, multi-root)."""
    findings: list[Finding] = []
    proj = data.get("project") or {}
    units_map = data.get("units") or {}
    entities = data.get("entities") or {}
    style_layers = proj.get("style_layers") if isinstance(proj.get("style_layers"), dict) else {}
    base_zh = str(style_layers.get("base_imaging_zh") or proj.get("fixed_style_sentence") or "").strip()
    base_en = str(style_layers.get("base_imaging_en") or "").strip()
    selected_treatment = bool((data.get("treatments") or {}).get("selected_id"))
    layer1_engaged = selected_treatment or bool(base_en) or bool(style_layers.get("layer1_locked"))

    # 1 & 3 & 4: unit-level checks
    actor_roots_by_entity: dict[str, list[tuple[str, set[str]]]] = {}
    for uid, unit in units_map.items():
        if unit_ids is not None and uid not in unit_ids:
            continue
        layer = str(unit.get("layer") or "shot")
        prompt = str(unit.get("prompt") or "")
        prompt_cn = str(unit.get("prompt_cn") or "")
        combined = f"{prompt}\n{prompt_cn}"
        refs = [str(r) for r in (unit.get("refs") or [])]

        # Grey card neutral lighting ban
        if layer == "entity" and GREY_BACKDROP_RE.search(combined) and GREY_ENV_LIGHT_RE.search(combined):
            findings.append(
                Finding(
                    "P0",
                    "ENG-GREY-CARD-ENV-LIGHT",
                    "纯灰底角色/道具资产卡严禁混入夜景、霓虹、夕阳或环境氛围光词，防人物/道具带偏色进正片",
                    uid,
                )
            )

        # Generic face cliché advisory on actor anchors
        if layer == "entity" and unit.get("entity_group") == "actors" and GENERIC_FACE_CLICHE_RE.search(combined):
            findings.append(
                Finding(
                    "P1",
                    "ADV-GENERIC-FACE-CLICHE",
                    "角色底图提示词包含泛化“均码脸”模板词（如精致五官/瓜子脸/网红脸），建议改为具体骨相、年龄细纹与生活化服化细节",
                    uid,
                )
            )

        # Same-actor multi-root tracking
        if layer == "entity" and unit.get("entity_group") == "actors" and unit.get("entity_id"):
            actor_roots_by_entity.setdefault(str(unit["entity_id"]), []).append((uid, set(refs)))

        # Layer-1 base imaging lock check (exempting in-place edits, end slots, and blind-test samples)
        is_in_place = bool(unit.get("in_place_edit")) or bool(unit.get("edit_from")) or str(unit.get("keyframe_slot") or "").lower() == "end"
        if layer1_engaged and layer in {"hero", "shot"} and not is_in_place and not uid.startswith("TREAT-"):
            model_id = str(unit.get("model") or proj.get("default_image_model") or "")
            card = models.get(model_id) or {}
            en_mode = _is_english_prompt(prompt, card) if prompt.strip() else False
            drifted = False
            if en_mode and base_en:
                drifted = base_en.lower() not in prompt.lower()
            elif base_zh:
                haystack = prompt_cn if (en_mode and prompt_cn.strip()) else prompt
                drifted = base_zh not in haystack
            if drifted:
                lvl = "P0" if mode == "ready" else "P1"
                rid = "ENG-STYLE-LAYER1-DRIFT" if lvl == "P0" else "ADV-STYLE-LAYER1-DRIFT"
                findings.append(
                    Finding(
                        lvl,
                        rid,
                        "提示词未严格锁定闸 2「第 1 层全片底层成像锁」，请使用 `@STYLE` / `@STYLE_CN` 或原样复制固定底层风格句（原位编辑与尾帧槽豁免）",
                        uid,
                    )
                )

    # 5: Same-actor multiple unlinked root draws
    if unit_ids is None:
        for actor_id, entries in actor_roots_by_entity.items():
            if len(entries) < 2:
                continue
            root_draws = [uid for uid, ref_set in entries if not any(other_uid in ref_set for other_uid, _ in entries if other_uid != uid)]
            if len(root_draws) >= 2:
                findings.append(
                    Finding(
                        "P1",
                        "ADV-ACTOR-MULTI-ROOT",
                        f"角色 {actor_id} 存在多个互不关联的独立根抽卡（{'、'.join(root_draws)}），跨镜易换脸，建议固定单一主锚再做图生图衍生",
                        root_draws[1],
                    )
                )

    # 2: A-tier space geometry fact card check
    if project_root is not None and mode == "ready":
        spaces_bucket = entities.get("spaces") or {}
        has_geo = (project_root / "00_geometry_fact_card.md").is_file() or (project_root / "reference" / "00_geometry_fact_card.md").is_file()
        checking_hero_or_shot = any(
            (unit_ids is None or uid in unit_ids) and str(u.get("layer") or "shot") in {"hero", "shot"}
            for uid, u in units_map.items()
        )
        if checking_hero_or_shot and not has_geo:
            for sid, ent in spaces_bucket.items():
                if not isinstance(ent, dict) or not ent.get("master_asset"):
                    continue
                if str(ent.get("tier") or "A").strip().upper() != "A":
                    continue
                strict_p0 = bool(ent.get("requires_geometry_card")) or layer1_engaged
                lvl = "P0" if strict_p0 else "P1"
                rid = "ENG-GEOMETRY-CARD-MISSING" if strict_p0 else "ADV-GEOMETRY-CARD-MISSING"
                anchor_uid = "HERO-LOOKDEV" if "HERO-LOOKDEV" in units_map else None
                findings.append(
                    Finding(
                        lvl,
                        rid,
                        f"A 级强连戏空间 {sid} 已配主母板，但项目缺少 `00_geometry_fact_card.md` 空间既定几何事实卡（含 2D 平面调度图三分区）",
                        anchor_uid,
                    )
                )
    return findings


def light_cross_shot_scan(data: dict[str, Any], *, act: str | None = None) -> dict[str, Any]:
    """1-minute zero-credit cross-shot hard scan (G4-02): axis flip, EN/CN mismatch, faceless shot with face anchor."""
    units_map = data.get("units") or {}
    norm_act = normalize_act_id(act) if act else None
    shots_by_act: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for uid, unit in units_map.items():
        if unit.get("layer") != "shot" or str(unit.get("keyframe_slot") or "start").lower() != "start":
            continue
        u_act = normalize_act_id(unit.get("act")) or "01"
        if norm_act and u_act != norm_act:
            continue
        shots_by_act.setdefault(u_act, []).append((uid, unit))

    findings: list[Finding] = []
    lr_pat = re.compile(r"left_to_right|left-to-right|面向右|朝右|向右看|面向右侧", re.IGNORECASE)
    rl_pat = re.compile(r"right_to_left|right-to-left|面向左|朝左|向左看|面向左侧", re.IGNORECASE)
    night_en = re.compile(r"\b(?:night|midnight|rainy\s+night|dark\s+alley)\b", re.IGNORECASE)
    day_cn = re.compile(r"白天|晴朗午后|烈日|正午阳光")
    day_en = re.compile(r"\b(?:broad\s+daylight|sunny\s+afternoon|noon\s+sunlight)\b", re.IGNORECASE)
    night_cn = re.compile(r"深夜|黑夜|半夜|夜雨")

    for _act_key, items in sorted(shots_by_act.items()):
        items.sort(key=_shot_sort_key)
        prev_info: tuple[str, str, str, str] | None = None  # (uid, dir_tag, speaker_id, shot_fn)

        for uid, unit in items:
            prompt = str(unit.get("prompt") or "")
            prompt_cn = str(unit.get("prompt_cn") or "")
            combined = f"{prompt}\n{prompt_cn}"
            speaker = str(unit.get("speaker_id") or "").strip()
            shot_fn = str(unit.get("shot_function") or "").strip().lower()

            # 1. Adjacent 180-degree axis flip check (same speaker or explicit direction tag flipping without bridge/reaction)
            raw_dir = str(unit.get("screen_direction") or "").strip()
            dir_text = raw_dir or combined
            cur_dir = "LR" if lr_pat.search(dir_text) else ("RL" if rl_pat.search(dir_text) else "")
            if prev_info and cur_dir and prev_info[1] and cur_dir != prev_info[1]:
                same_subject = bool(speaker and speaker == prev_info[2])
                no_bridge = shot_fn not in {"reaction", "cutaway", "bridge", "empty"} and prev_info[3] not in {"reaction", "cutaway", "bridge", "empty"}
                if same_subject and no_bridge:
                    findings.append(
                        Finding(
                            "P0",
                            "LIGHT-AXIS-FLIP",
                            f"相邻镜头 {prev_info[0]} -> {uid} 同一角色朝向由 {prev_info[1]} 突变为 {cur_dir}，存在 180° 越轴风险",
                            uid,
                        )
                    )
            prev_info = (uid, cur_dir, speaker, shot_fn)

            # 2. Bilingual EN/CN mismatch or missing translation
            if LATIN_WORD_RE.findall(TECH_TOKEN_RE.sub(" ", prompt)) and len(CJK_RE.findall(prompt)) == 0:
                if not prompt_cn.strip():
                    findings.append(
                        Finding("P0", "LIGHT-BILINGUAL-MISMATCH", "英文提示词缺少 `prompt_cn` 中文对照", uid)
                    )
                elif (night_en.search(prompt) and day_cn.search(prompt_cn)) or (day_en.search(prompt) and night_cn.search(prompt_cn)):
                    findings.append(
                        Finding("P0", "LIGHT-BILINGUAL-MISMATCH", "英文提示词与 `prompt_cn` 昼夜/时段描写相反，疑似翻译漏改或写反", uid)
                    )

            # 3. Faceless top-down / hand-insert shot binding actor face anchor without exclude
            if FACELESS_HANDS_RE.search(combined):
                ref_ex = unit.get("ref_excludes") if isinstance(unit.get("ref_excludes"), dict) else {}
                for ref_id in unit.get("refs") or []:
                    ru = units_map.get(str(ref_id))
                    if not ru or ru.get("entity_group") != "actors":
                        continue
                    ref_text = f"{ref_id}\n{ru.get('prompt') or ''}\n{ru.get('prompt_cn') or ''}"
                    looks_like_face = bool(re.search(r"FACE|正脸|半身|定妆|portrait|headshot|face", ref_text, re.IGNORECASE))
                    if looks_like_face and not str(ref_ex.get(str(ref_id)) or "").strip() and not PROP_EXCLUDE_PHRASE_RE.search(combined):
                        findings.append(
                            Finding(
                                "P0",
                                "LIGHT-FACELESS-FACE-ANCHOR",
                                f"无脸俯拍/手部特写镜头绑定了人脸定妆锚 {ref_id} 但未声明排除人脸，易导致 AI 强塞无关正脸",
                                uid,
                            )
                        )

    return summary(findings)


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
    common_rules = load_common_advisories(registry_root)
    models = load_models(registry_root or REGISTRY_ROOT)
    known = known_asset_ids(data)
    abstract_ids = abstract_entity_ids(data)
    units_map = data.get("units", {})
    missing_cache: dict[str, bool] = {}

    def _check_missing(uid_key: str, u_obj: dict[str, Any]) -> bool:
        if uid_key not in missing_cache:
            missing_cache[uid_key] = is_approved_file_missing(u_obj, project_root)
        return missing_cache[uid_key]

    hero = units_map.get("HERO-LOOKDEV")
    hero_approved = bool(
        hero
        and hero.get("review_status", "approved") == "approved"
        and hero.get("approved_version")
        and not hero.get("dirty")
        and not _check_missing("HERO-LOOKDEV", hero)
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
            elif _check_missing(ref, referenced):
                findings.append(
                    Finding("P0", "ENG-REF-NOT-ON-DISK", f"Approved reference file is missing: {ref}", unit_id)
                )

        speaker_id = str(unit.get("speaker_id") or "").strip()
        if speaker_id:
            actors_bucket = data.get("entities", {}).get("actors", {})
            if speaker_id not in actors_bucket:
                findings.append(Finding("P0", "ENG-UNKNOWN-SPEAKER", f"Unknown speaker_id actor: {speaker_id}", unit_id))

        # G3-S1: speaker mouth visibility check on dialogue shots
        dlg_excerpt = str(unit.get("dialogue_excerpt") or "").strip()
        if unit.get("layer") == "shot" and dlg_excerpt and dlg_excerpt not in {"无", "none", "None", "-"}:
            combined_txt = f"{prompt}\n{unit.get('prompt_cn') or ''}"
            if not OFFSCREEN_DIALOGUE_RE.search(combined_txt):
                explicit_hidden = unit.get("mouth_visible") is False
                inferred_hidden = bool(BACK_OR_EWS_RE.search(combined_txt))
                if explicit_hidden or inferred_hidden:
                    lvl = "P0" if (explicit_hidden and mode == "ready") else "P1"
                    findings.append(
                        Finding(
                            lvl,
                            "SHOT-SPEAKER-MOUTH-HIDDEN",
                            "本镜含角色台词，但当前画面标为嘴部不可见或背身/极远景且未声明画外音/反应镜切分，到阶段 4 极易口型穿帮",
                            unit_id,
                        )
                    )

        # G3-05: platform copy-paste redlines (safe zone, framing percentages, textbook nicknames)
        combined_redline = f"{prompt}\n{unit.get('prompt_cn') or ''}"
        if PLATFORM_REDLINE_RE.search(combined_redline):
            findings.append(
                Finding(
                    "P0",
                    "ENG-PLATFORM-REDLINE",
                    "生图提示词混入了平台安全区/百分比参数/教材套话（如「安全区」「底部28%」「黄金3秒」），严禁直接塞入生图正文",
                    unit_id,
                )
            )

        state_tags = unit.get("state_tags") or {}
        if not isinstance(state_tags, dict):
            findings.append(Finding("P0", "ENG-STATE", "state_tags must be a prop->state mapping", unit_id))
        else:
            props_bucket = data.get("entities", {}).get("props", {})
            for prop_id, state_id in state_tags.items():
                states = props_bucket.get(prop_id, {}).get("states", {})
                if state_id not in states:
                    findings.append(Finding("P0", "ENG-STATE", f"Unknown state {prop_id}:{state_id}", unit_id))

        state_transitions = unit.get("state_transitions")
        if state_transitions is not None:
            if not isinstance(state_transitions, dict):
                findings.append(Finding("P0", "ENG-STATE-TRANSITION", "state_transitions must be a prop->transition mapping", unit_id))
            else:
                props_bucket = data.get("entities", {}).get("props", {})
                for prop_id, raw_spec in state_transitions.items():
                    if prop_id not in props_bucket:
                        findings.append(Finding("P0", "ENG-STATE-TRANSITION", f"Unknown prop in state_transitions: {prop_id}", unit_id))
                        continue
                    match = STATE_TRANSITION_RE.match(str(raw_spec))
                    if not match:
                        findings.append(
                            Finding(
                                "P0",
                                "ENG-STATE-TRANSITION",
                                f"Invalid state_transitions syntax for {prop_id}: {raw_spec!r} (expected 'S0->S1 | event')",
                                unit_id,
                            )
                        )
                        continue
                    from_st, to_st, event_desc = match.groups()
                    states = props_bucket.get(prop_id, {}).get("states", {})
                    if from_st not in states or to_st not in states:
                        findings.append(
                            Finding(
                                "P0",
                                "ENG-STATE-TRANSITION",
                                f"Unknown state in state_transitions for {prop_id}: {from_st}->{to_st}",
                                unit_id,
                            )
                        )
                        continue
                    if not (event_desc or "").strip():
                        findings.append(
                            Finding(
                                "P1",
                                "ADV-STATE-EVENT-MISSING",
                                f"道具 {prop_id} 状态变更 {from_st}->{to_st} 建议补充 `| 触发事件` 说明（如递交/归还/损坏）",
                                unit_id,
                            )
                        )
                    if isinstance(state_tags, dict) and prop_id in state_tags and state_tags[prop_id] != to_st:
                        findings.append(
                            Finding(
                                "P0",
                                "ENG-STATE-TRANSITION",
                                f"道具 {prop_id} 同镜 state_tags={state_tags[prop_id]} 与 state_transitions 目标态 {to_st} 冲突",
                                unit_id,
                            )
                        )

        ref_excludes = unit.get("ref_excludes")
        if ref_excludes is not None:
            if not isinstance(ref_excludes, dict):
                findings.append(Finding("P0", "ENG-REF-EXCLUDES", "ref_excludes must be a ref_id->note mapping", unit_id))
            else:
                for ref_id, note in ref_excludes.items():
                    if ref_id not in refs:
                        findings.append(
                            Finding("P1", "ADV-REF-EXCLUDE-UNBOUND", f"ref_excludes 中的 {ref_id} 不在当前镜头 refs 列表中", unit_id)
                        )
                    elif not str(note).strip():
                        findings.append(
                            Finding("P1", "ADV-REF-EXCLUDE-EMPTY", f"ref_excludes 中 {ref_id} 的不继承说明为空", unit_id)
                        )

        requires_cn = bool(caps.get("require_cn_translation_when_en"))
        if requires_cn and _is_english_prompt(prompt, card) and not str(unit.get("prompt_cn") or "").strip():
            findings.append(Finding("P0", "ENG-BILINGUAL", "English prompt requires a Chinese translation", unit_id))

        for rule in card.get("hard_forbidden_patterns", []):
            pattern = str(rule.get("pattern", ""))
            try:
                matched = compile_pattern(pattern).search(prompt)
            except re.error as exc:
                raise RegistryError(f"Invalid regex in model '{model_id}' rule '{rule.get('rule_id', 'MODEL-HARD')}': {exc}") from exc
            if matched and rule.get("rule_id") != "ENG-TODO":
                findings.append(
                    Finding("P0", str(rule.get("rule_id", "MODEL-HARD")), str(rule.get("message", "Model rule violation")), unit_id)
                )

        for rule in [*common_rules, *card.get("soft_warning_patterns", [])]:
            selectors = [
                unit.get(field) in rule[values]
                for field, values in (("layer", "layers"), ("entity_group", "entity_groups"))
                if values in rule
            ]
            if selectors and not any(selectors):
                continue
            matched = all(pat.search(prompt) for pat in compiled_rule_patterns(rule))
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

        if model_id in {"nano-banana-3", "nano-banana-2.1"} and unit.get("layer") == "shot":
            ref_units = [units_map.get(str(r)) for r in refs if units_map.get(str(r))]
            has_space_ref = any(ru.get("layer") == "entity" and ru.get("entity_group") == "spaces" for ru in ref_units)
            lens_val = unit.get("lens_mm")
            try:
                lens_num = int(lens_val) if lens_val is not None and not isinstance(lens_val, bool) else 0
            except (TypeError, ValueError):
                lens_num = 0
            shot_sz = str(unit.get("shot_size") or "").strip().upper()
            tight_target = lens_num >= 50 or shot_sz in {"MS", "MCU", "CU", "ECU"}
            if (
                has_space_ref
                and tight_target
                and NB_WEAK_SPACE_LOCK_RE.search(prompt)
                and not NB_REFRAME_OR_EDIT_OPEN_RE.search(prompt)
            ):
                findings.append(
                    Finding(
                        "P1",
                        "NB-REFRAME-WEAK-VERB",
                        "Nano Banana 3/2.1 从空间母板重构中近/特写（>=50mm 或 MS/MCU/CU）时，请使用 Mode 1 重构动词（`Combine the provided images into a ...` / `Create a new image...`）或 Mode 2 `Edit Image 1...` 并附末尾 Keep Clause（`Change nothing else.`），避免用 `Image 1 sets/provides...` 弱锁定导致模型退回广角监控全景",
                        unit_id,
                    )
                )

            props_bucket = data.get("entities", {}).get("props", {})
            ref_ex_map = unit.get("ref_excludes") if isinstance(unit.get("ref_excludes"), dict) else {}
            for ref_id in refs:
                ru = units_map.get(str(ref_id))
                if not ru or ru.get("entity_group") != "props":
                    continue
                prop_ent = props_bucket.get(str(ru.get("entity_id") or ""))
                if isinstance(prop_ent, dict) and len(prop_ent.get("states") or {}) >= 2:
                    has_exclude = bool(str(ref_ex_map.get(str(ref_id)) or "").strip()) or bool(
                        PROP_EXCLUDE_PHRASE_RE.search(prompt)
                    )
                    if not has_exclude:
                        findings.append(
                            Finding(
                                "P1",
                                "NB-PROP-STATES-NO-EXCLUDE",
                                f"道具底图 {ref_id} 对应实体含多阶段 states（{list((prop_ent.get('states') or {}).keys())}），请在 `ref_excludes` 或提示词中显式声明排除未登场物件（`ignoring...` / `不继承...`），防止后段道具污染前段画面",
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
    matrix_model = style_matrix_model(project_root) if project_root is not None and default_img else None
    if matrix_model and matrix_model != default_img.lower():
        findings.append(
            Finding(
                "P1",
                "ADV-MODEL-DRIFT",
                f"00_style_matrix.md 声明主力生图={matrix_model}，与 manifest.project.default_image_model={default_img} 不一致",
                None,
            )
        )

    findings.extend(_check_gate2_and_style_rules(data, models, project_root, mode, unit_ids))
    findings.extend(_check_prop_state_continuity(data, unit_ids))
    findings.extend(_check_cinematic_variety(data, unit_ids))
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
