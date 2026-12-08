from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

from .linter import BRACE_TOKEN_RE, Finding, _shot_sort_key, observation_preflight_findings, summary
from .project_state import (
    find_unit_by_approved_file,
    load_manifest,
    normalize_act_id,
    phase4_status,
    resolve_approved_unit_file,
)
from .registry import REGISTRY_ROOT, RegistryError, load_models, validate_model_patterns
from .storage import ManifestError, project_dir, sandbox_path


SECTION_HEAD_RE = re.compile(r"^##\s+([A-Za-z0-9_.-]+)\s*$", re.MULTILINE)
TABLE_ROW_RE = re.compile(
    r"^\|\s*([A-Za-z0-9_.-]+)\s*\|\s*(\d+(?:\.\d+)?)s\s*\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|",
    re.MULTILINE,
)
REF_COMMENT_RE = re.compile(r"<!--(.*?)-->", re.DOTALL)
REF_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*:\s*(.+?)\s*$")
STYLE_LINE_RE = re.compile(r"^基础视觉风格：\s*(.+?)\s*$", re.MULTILINE)
SHOT_DUR_RE = re.compile(r"(?:分镜|镜头)\s*\d+\s*[:：|｜]\s*(\d+(?:\.\d+)?)\s*秒")
SHOT_INDEX_RE = re.compile(r"(?:分镜|镜头|Shot)\s*\d+", re.IGNORECASE)
TAIL_LINE_RE = re.compile(r"(?:^|[。；])\s*(声音只有[^\n]+不要生成\s*BGM[^\n]*)$", re.MULTILINE)
SIGNAGE_QUOTE_RE = re.compile(
    r'(?:写着|写有|标牌|招牌|字样|印着|刻着|门牌|书名|封面|标题|屏幕|手机显示|微信|消息|弹窗|弹出|显示|聊天框|横幅|海报|匾额|字幕|笔记|便签|账本|纸条|信封|收据|霓虹灯|LED|公告|告示|提示框|贴着|挂着|亮着)\s*[:：]?\s*["“《][^"”》]+["”》]'
)
QUOTED_DIALOGUE_RE = re.compile(r'["“]([^"”]+)["”]')
BRACED_DIALOGUE_RE = re.compile(r"(?<!\{)\{([^{}]+)\}(?!\})")
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff0-9A-Za-z]")
SILENT_LOCK_RE = re.compile(r"(?:全程不说话|无任何台词|无人出场|保持嘴唇[^，。；]*闭|嘴唇全程轻闭|嘴唇闭合|嘴唇轻闭不说话)")
LIPSYNC_RE = re.compile(
    r"(?:嘴唇[^，。；\n]{0,14}(?:一开一合|开合|张合|微动说话|吐字)"
    r"|口型[^，。；\n]{0,8}(?:清晰|同步|匹配|对齐|自然)"
    r"|一开一合"
    r"|(?:开口说|轻声说|低声说|沉声说|缓声说|冷声说|沙哑地说|急促地说|脱口而出|开口道|自然说话|吐字清晰|语速平稳地说|自然开口)"
    r"|画外音"
    r"|画外[^，。；\n]{0,8}(?:说|独白|声)"
    r"|V\.O\.)"
)
TIMESTAMP_RANGE_RE = re.compile(
    r"(?:\[)?(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*[-–—~到至]\s*(\d+(?:\.\d+)?)\s*(?:s|秒)(?:\])?",
    re.IGNORECASE,
)
EDIT_INTENT_RE = re.compile(
    r"(?:局部修改|编辑视频|修改视频|严格编辑|替换[^，。；\n]{0,12}视频|向后延长|向前延长|续写[^，。；\n]{0,8}视频|延长[^，。；\n]{0,8}视频)"
)
EDIT_MISREF_RE = re.compile(r"参考\s*@?(?:视频|Video)\s*\d*", re.IGNORECASE)
GLOW_EYE_TRIGGER_RE = re.compile(r"(?:狂热膜拜|狂热|极度惊骇|双眼放光|眼神炽热|fanatical|extremely shocked)", re.IGNORECASE)
GLOW_EYE_GUARD_RE = re.compile(r"(?:眼睛不发光|双目不发光|正常人眼|normal human eyes|no glowing eyes|eyes do not glow)", re.IGNORECASE)
SHOT_CLAUSE_SPLIT_RE = re.compile(
    r"(?=(?:镜头|分镜)\s*\d+|^\s*\d+(?:\.\d+)?s\s*-\s*\d+(?:\.\d+)?s)",
    re.MULTILINE,
)
LOCKED_CAM_RE = re.compile(
    r"固定机位|机位固定|机位保持静止|相机保持静止|镜头保持静止|\blocked\s+(?:shot|camera|medium|wide|close)\b",
    re.IGNORECASE,
)
VOICE_TONE_HINT_RE = re.compile(r"男声|女声|童声|嗓音|声线|音色|低哑|粗粝|软糯|偏薄")
NONSPEAKER_LOCK_RE = re.compile(r"未开口|未发言|其余[^。\n]{0,12}闭|双唇[^。\n]{0,12}闭|嘴唇[^。\n]{0,12}闭|不说话|不露嘴")
ACTIVE_CAM_MOVE_RE = re.compile(
    r"(?<!不)(?<!无)(?<!非)(?<!不要)(?<!避免)"
    r"(?:缓慢前推|缓推|推近|拉远|缓拉|横移|移轨|环绕|小弧绕|弧形绕|跟拍|升降|摇摄|上摇|下摇|左摇|右摇"
    r"|\bdolly(?:\s+in|\s+out)?\b|\borbit\b|\bcrane\s+(?:up|down)\b)",
    re.IGNORECASE,
)
ACTIVE_CAM_NEGATED_RE = re.compile(
    r"(?:不要|不|无|避免|绝不|not|no)\s*(?:移动|推近|拉远|摇摄|环绕|横移|变焦)",
    re.IGNORECASE,
)
SEQ_CONNECTOR_RE = re.compile(r"随后|然后|接着|之后|停住后|停顿后|转而|先[^，。；\n]{0,12}再|\bthen\b", re.IGNORECASE)

AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
LEGACY_PATH_RE = re.compile(r"(?:^|[:/])(?:shots_img|cast)(?:/|$)", re.IGNORECASE)


def _classify_media_type(target: str) -> str:
    cleaned = target.strip()
    if cleaned.startswith("unit:"):
        return "image"
    path_part = cleaned[len("file:"):] if cleaned.startswith("file:") else cleaned
    suffix = Path(path_part).suffix.lower()
    if suffix in AUDIO_EXTS or "/audio/" in f"/{path_part.replace(chr(92), '/')}" or path_part.startswith("assets/audio/"):
        return "audio"
    if suffix in VIDEO_EXTS:
        return "video"
    return "image"


def _parse_ref_spec(spec: str) -> dict[str, Any]:
    try:
        tokens = shlex.split(spec)
    except ValueError:
        tokens = spec.split()

    first_frame: str | None = None
    last_frame: str | None = None
    refs: list[dict[str, str | None]] = []

    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.startswith("--first-frame="):
            first_frame = tok.split("=", 1)[1].strip()
        elif tok.startswith("first-frame="):
            first_frame = tok.split("=", 1)[1].strip()
        elif tok == "--first-frame" and idx + 1 < len(tokens):
            idx += 1
            first_frame = tokens[idx].strip()
        elif tok.startswith("--last-frame="):
            last_frame = tok.split("=", 1)[1].strip()
        elif tok.startswith("last-frame="):
            last_frame = tok.split("=", 1)[1].strip()
        elif tok == "--last-frame" and idx + 1 < len(tokens):
            idx += 1
            last_frame = tokens[idx].strip()
        elif tok in {"--ref", "-ref"} and idx + 1 < len(tokens):
            idx += 1
            raw_ref = tokens[idx].strip()
            alias, target = _split_alias_target(raw_ref)
            refs.append({"alias": alias, "target": target, "media_type": _classify_media_type(target)})
        elif tok.startswith("--ref=") or tok.startswith("ref="):
            raw_ref = tok.split("=", 1)[1].strip()
            alias, target = _split_alias_target(raw_ref)
            refs.append({"alias": alias, "target": target, "media_type": _classify_media_type(target)})
        idx += 1

    return {
        "raw": spec,
        "first_frame": first_frame,
        "last_frame": last_frame,
        "has_first_frame": bool(first_frame),
        "has_last_frame": bool(last_frame),
        "has_ref": bool(refs),
        "refs": refs,
    }


def _split_alias_target(raw_ref: str) -> tuple[str | None, str]:
    if "=" in raw_ref:
        left, right = raw_ref.split("=", 1)
        if left and not left.startswith(("file:", "unit:", "node:")):
            return left.strip(), right.strip()
    return None, raw_ref.strip()


def _estimate_dialogue_bounds(lines: list[str]) -> tuple[float, float, int]:
    """Return conservative (min_sec, max_sec, total_chars) for Chinese spoken dialogue lines."""
    total_min = 0.0
    total_max = 0.0
    total_chars = 0
    for idx, text in enumerate(lines):
        chars = len(CJK_CHAR_RE.findall(text))
        if chars == 0:
            continue
        total_chars += chars
        # Spoken Mandarin cadence: ~3.5-4.5 chars/s + brief punctuation pause.
        pauses = text.count("，") + text.count("、") + text.count("。") + text.count("！") + text.count("？")
        line_min = max(0.7, chars / 4.6 + max(0, pauses - 1) * 0.15)
        line_max = max(1.0, chars / 3.4 + max(0, pauses - 1) * 0.22)
        total_min += line_min
        total_max += line_max
        if idx > 0:
            total_min += 0.25
            total_max += 0.40
    return round(total_min, 2), round(total_max, 2), total_chars


def _extract_dialogues_and_strip(body_no_tail: str) -> tuple[list[str], str]:
    cleaned_for_dlg = SIGNAGE_QUOTE_RE.sub("", body_no_tail)
    dialogues: list[str] = []
    for m in QUOTED_DIALOGUE_RE.finditer(cleaned_for_dlg):
        val = m.group(1).strip()
        if val and CJK_CHAR_RE.search(val):
            dialogues.append(val)
    for m in BRACED_DIALOGUE_RE.finditer(cleaned_for_dlg):
        val = m.group(1).strip()
        if val and CJK_CHAR_RE.search(val):
            dialogues.append(val)
    stripped = QUOTED_DIALOGUE_RE.sub("", body_no_tail)
    stripped = BRACED_DIALOGUE_RE.sub("", stripped)
    return dialogues, stripped


def parse_video_document(text: str) -> dict[str, Any]:
    """Parse shots/E01.md into structured table metadata, ref bindings, and per-segment prompts."""
    table_meta: dict[str, dict[str, Any]] = {}
    for match in TABLE_ROW_RE.finditer(text):
        seg_id = match.group(1).strip()
        if seg_id.lower() in {"段", "seg", "---"}:
            continue
        table_meta[seg_id] = {
            "id": seg_id,
            "duration_sec": float(match.group(2)),
            "function": match.group(3).strip(),
            "camera_move": match.group(4).strip(),
            "characters": match.group(5).strip(),
            "scene": match.group(6).strip(),
            "dialogue": match.group(7).strip(),
        }

    ref_bindings: dict[str, dict[str, Any]] = {}
    for block in REF_COMMENT_RE.findall(text):
        for raw in block.splitlines():
            m = REF_LINE_RE.match(raw)
            if not m:
                continue
            seg_id, spec = m.group(1).strip(), m.group(2).strip()
            ref_bindings[seg_id] = _parse_ref_spec(spec)

    sections: list[dict[str, Any]] = []
    matches = list(SECTION_HEAD_RE.finditer(text))
    for i, match in enumerate(matches):
        seg_id = match.group(1).strip()
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        style_match = STYLE_LINE_RE.search(body)
        tail_match = TAIL_LINE_RE.search(body)
        tail_text = tail_match.group(1).strip() if tail_match else ""
        if tail_match:
            body_no_tail = (body[: tail_match.start(1)] + body[tail_match.end(1) :]).strip()
        else:
            body_no_tail = body
        dialogues, body_no_dialogue = _extract_dialogues_and_strip(body_no_tail)
        shot_durs = [float(d) for d in SHOT_DUR_RE.findall(body_no_tail)]
        timestamps = [(float(m.group(1)), float(m.group(2))) for m in TIMESTAMP_RANGE_RE.finditer(body_no_dialogue)]
        total_dur: float | None = round(sum(shot_durs), 2) if shot_durs else None
        if total_dur is None and timestamps:
            total_dur = round(max(end_t for _, end_t in timestamps), 2)
        sections.append(
            {
                "id": seg_id,
                "body": body,
                "body_no_tail": body_no_tail,
                "body_no_dialogue": body_no_dialogue,
                "style": style_match.group(1).strip() if style_match else "",
                "tail": tail_text,
                "shot_durations": shot_durs,
                "timestamps": timestamps,
                "total_duration": total_dur,
                "dialogues": dialogues,
                "table": table_meta.get(seg_id),
                "binding": ref_bindings.get(seg_id),
            }
        )

    return {
        "table": table_meta,
        "bindings": ref_bindings,
        "segments": sections,
    }


def _detect_video_model(text: str, explicit_model: str | None, manifest: dict[str, Any] | None) -> str:
    if explicit_model:
        return explicit_model
    header = text[:400].lower()
    if "seedance 2.0" in header or "seedance2.0" in header or "2.0 fast" in header:
        return "seedance-2.0"
    if "seedance 2.5" in header or "seedance_2.5" in header:
        return "seedance-2.5"
    if manifest and manifest.get("project", {}).get("default_video_model"):
        return str(manifest["project"]["default_video_model"])
    return "seedance-2.5"


def _infer_act_from_path(path: Path, manifest: dict[str, Any] | None) -> str | None:
    match = re.fullmatch(r"(?:e|ep|act)0*(\d+)", path.stem, re.IGNORECASE)
    if not match:
        return None
    inferred = f"{int(match.group(1)):02d}"
    if manifest:
        known_acts = {
            normalize_act_id(u.get("act"))
            for u in (manifest.get("units") or {}).values()
            if u.get("layer") == "shot"
        }
        if inferred in known_acts:
            return inferred
    return None


def resolve_binding_target(
    target: str,
    project_root: Path | None,
    manifest: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """Resolve a Stage-4 binding target strictly against manifest.json & assets/generated/ (or assets/audio/).

    Returns (unit, rel_file, error_code):
      - error_code None => valid and approved on disk
      - 'legacy-path' => uses deprecated shots_img/, cast/, or node: convention
      - 'not-approved' | 'dirty' | 'lint' => manifest unit exists but is not approved/clean/lint-passed
      - 'missing' | 'file-missing' => unknown unit or missing file on disk
    """
    cleaned = str(target or "").strip()
    if not cleaned:
        return None, None, "missing"
    if cleaned.startswith("node:") or LEGACY_PATH_RE.search(cleaned):
        return None, None, "legacy-path"

    if cleaned.startswith("unit:"):
        uid = cleaned[len("unit:") :].strip()
        if manifest is None:
            return None, None, None
        return resolve_approved_unit_file(manifest, uid, project_root)

    if cleaned.startswith("file:"):
        rel = cleaned[len("file:") :].strip().replace("\\", "/")
        if LEGACY_PATH_RE.search(rel):
            return None, None, "legacy-path"
        if project_root is not None:
            base = project_root.resolve()
            path_obj = (base / rel).resolve()
            if (path_obj != base and base not in path_obj.parents) or not path_obj.is_file():
                return None, None, "file-missing"
        media_type = _classify_media_type(cleaned)
        if manifest is not None and media_type == "image":
            unit = find_unit_by_approved_file(manifest, rel)
            if unit is None:
                return None, rel, "not-approved"
            if unit.get("review_status") != "approved" or unit.get("dirty"):
                return unit, rel, "dirty" if unit.get("dirty") else "not-approved"
            if unit.get("lint_status") != "PASS":
                return unit, rel, "lint"
            return unit, rel, None
        return None, rel, None

    # Bare unit ID (preferred shorthand, e.g. ACT01-S01-START) or bare relative file path.
    if manifest is not None:
        if cleaned in (manifest.get("units") or {}):
            return resolve_approved_unit_file(manifest, cleaned, project_root)
        if "/" not in cleaned and "\\" not in cleaned:
            return None, None, "missing"

    if project_root is not None:
        base = project_root.resolve()
        path_obj = (base / cleaned).resolve()
        if (path_obj != base and base not in path_obj.parents) or not path_obj.is_file():
            return None, None, "file-missing"
        if manifest is not None and _classify_media_type(cleaned) == "image":
            unit = find_unit_by_approved_file(manifest, cleaned)
            if unit is None:
                return None, cleaned, "not-approved"
            if unit.get("review_status") != "approved" or unit.get("dirty"):
                return unit, cleaned, "dirty" if unit.get("dirty") else "not-approved"
            if unit.get("lint_status") != "PASS":
                return unit, cleaned, "lint"
            return unit, cleaned, None
        return None, cleaned, None
    return None, cleaned, None


def _check_frame_binding(
    label: str,
    code_prefix: str,
    target: str,
    sid: str,
    project_root: Path | None,
    manifest: dict[str, Any] | None,
    findings: list[Finding],
) -> dict[str, Any] | None:
    unit, _, err = resolve_binding_target(target, project_root, manifest)
    if err == "legacy-path":
        findings.append(
            Finding(
                "P0",
                "VID-LEGACY-PATH",
                f"{label} 使用了已废弃的旧路径（shots_img/、cast/ 或 node:）：{target}，请改用 manifest.json 的 unit:<UNIT_ID> 或 assets/generated/ 定稿路径",
                sid,
            )
        )
    elif err in {"not-approved", "dirty", "lint"}:
        findings.append(
            Finding(
                "P0",
                f"{code_prefix}-NOT-APPROVED",
                f"{label} 对应静态关键帧未通过审核/未通过 lint 或已标脏（{err}）：{target}",
                sid,
            )
        )
    elif err in {"missing", "file-missing"}:
        findings.append(
            Finding(
                "P0",
                f"{code_prefix}-MISSING",
                f"{label} 参考文件未在 manifest.json 或本地项目找到：{target}",
                sid,
            )
        )
    return unit


def lint_video_text(
    text: str,
    model_id: str | None = None,
    project_root: Path | None = None,
    manifest: dict[str, Any] | None = None,
    registry_root: Path | None = None,
    act: str | None = None,
) -> dict[str, Any]:
    """Run deterministic P0/P1 mechanical gates on a Stage-4 shots/E01.md video script."""
    parsed = parse_video_document(text)
    segments = parsed["segments"]
    findings: list[Finding] = []
    chosen_model = _detect_video_model(text, model_id, manifest)
    models = load_models(registry_root or REGISTRY_ROOT)
    card = models.get(chosen_model)

    if not card or card.get("category") != "video" or card.get("status") != "active":
        findings.append(Finding("P0", "VID-MODEL", f"视频模型 {chosen_model} 未在注册表激活或非视频模型"))
        return {"model": chosen_model, "act": normalize_act_id(act), "segment_count": len(segments), "segments": [], **summary(findings)}

    validate_model_patterns(card, chosen_model)

    norm_act = normalize_act_id(act) if act is not None else None
    if manifest is not None:
        if not manifest.get("project", {}).get("script_locked"):
            findings.append(Finding("P0", "VID-SCRIPT-LOCK", "剧本尚未锁本（script_locked == false），严禁进入阶段 4 视频门禁"))
        ready, blockers = phase4_status(manifest, project_root=project_root, act=norm_act)
        if not ready:
            scope_lbl = f"幕/集 {norm_act}" if norm_act else "全片"
            findings.append(
                Finding(
                    "P0",
                    "VID-PHASE4-LOCKED",
                    f"阶段 4 门禁未解锁（{scope_lbl}），阻塞项：{', '.join(blockers)}",
                )
            )

    if not segments:
        findings.append(Finding("P0", "VID-EMPTY", "未在文档中解析到任何 `## SXX` 视频分镜段"))
        return {"model": chosen_model, "act": norm_act, "segment_count": 0, "segments": [], **summary(findings)}

    caps = card.get("capabilities") or {}
    advisory = card.get("advisory") or {}
    dur_min = float(caps.get("duration_min", 4))
    dur_max = float(caps.get("duration_max", 15))
    max_chars = int(caps.get("max_prompt_chars", 5000))
    supports_timestamps = caps.get("supports_timestamps")
    long_dlg_warn = int(advisory.get("long_dialogue_warn_chars", 0) or 0)
    glow_eye_guard = bool(advisory.get("glow_eye_guard", False))

    is_flash = chosen_model == "seedance-2.5" and "seedance_2.5_flash" in text[:400].lower()
    max_refs = 20 if is_flash else int(caps.get("max_refs", 0) or 0)
    max_refs_by_type = (
        {"image": 10, "video": 5, "audio": 5}
        if is_flash
        else {str(k): int(v) for k, v in (caps.get("max_refs_by_type") or {}).items()}
    )

    style_layers = (manifest or {}).get("project", {}).get("style_layers") or {}
    locked_style = str(
        style_layers.get("base_imaging_zh")
        or (manifest or {}).get("project", {}).get("fixed_style_sentence")
        or ""
    ).strip()
    baseline_style = locked_style
    segment_stats: list[dict[str, Any]] = []

    for seg in segments:
        sid = seg["id"]
        body = seg["body"]
        body_no_tail = seg["body_no_tail"]
        body_no_dialogue = seg["body_no_dialogue"]
        timestamps = seg["timestamps"]
        binding = seg["binding"]
        table = seg["table"]
        dialogues = seg["dialogues"]
        has_dialogue = bool(dialogues)
        is_edit_task = bool(EDIT_INTENT_RE.search(body_no_dialogue))

        # 1. Style consistency (anchored to Gate-2 Layer-1 base_imaging_zh or fixed_style_sentence; allows Layer-2 mood suffix)
        style = seg["style"]
        if not style:
            findings.append(Finding("P0", "VID-STYLE-MISSING", "缺少「基础视觉风格：」固定风格句", sid))
        elif not baseline_style:
            baseline_style = style
        elif style != baseline_style and not style.startswith(baseline_style):
            src_lbl = "闸 2 锁定的第 1 层底层成像锁" if locked_style else "首段固定视觉风格句"
            findings.append(Finding("P0", "VID-STYLE-DRIFT", f"固定视觉风格句与{src_lbl}不一致，严禁同义改写", sid))

        # 2. First-frame / last-frame vs --ref / {{alias}} exclusivity & approval checks
        aliases = BRACE_TOKEN_RE.findall(body)
        resolved_ref_units: list[dict[str, Any]] = []
        if binding:
            has_fl = binding["has_first_frame"] or binding["has_last_frame"]
            if has_fl and binding["has_ref"]:
                findings.append(Finding("P0", "VID-FIRST-FRAME-REF-CONFLICT", "首尾帧直驱模式（first-frame / last-frame）严禁与 --ref 混用", sid))
            if has_fl and aliases:
                findings.append(
                    Finding(
                        "P0",
                        "VID-FIRST-FRAME-ALIAS",
                        f"首尾帧直驱模式正文残留 {{{{别名}}}}（{', '.join(aliases)}），须改为纯文本角色名",
                        sid,
                    )
                )
            if binding["first_frame"]:
                ff_unit = _check_frame_binding(
                    "首帧", "VID-FIRST-FRAME", binding["first_frame"], sid, project_root, manifest, findings
                )
                if (
                    ff_unit
                    and manifest is not None
                    and not binding["has_last_frame"]
                    and not binding["has_ref"]
                    and ff_unit.get("shot_id")
                ):
                    has_approved_end = any(
                        u.get("shot_id") == ff_unit.get("shot_id")
                        and str(u.get("keyframe_slot") or "").lower() == "end"
                        and u.get("review_status") == "approved"
                        for u in (manifest.get("units") or {}).values()
                    )
                    if has_approved_end:
                        findings.append(
                            Finding(
                                "P1",
                                "VID-END-SLOT-UNUSED",
                                f"镜头 {ff_unit.get('shot_id')} 在静态阶段已过审 end 尾帧槽，建议通过 last-frame=unit:... 消费尾帧",
                                sid,
                            )
                        )
            if binding["last_frame"]:
                _check_frame_binding(
                    "尾帧", "VID-LAST-FRAME", binding["last_frame"], sid, project_root, manifest, findings
                )
            if binding["has_ref"]:
                ref_items = binding.get("refs") or []
                if max_refs and len(ref_items) > max_refs:
                    findings.append(
                        Finding(
                            "P0",
                            "VID-MAX-REFS",
                            f"--ref 参考总数 {len(ref_items)} 超出 {chosen_model} 上限 {max_refs}",
                            sid,
                        )
                    )
                by_type: dict[str, int] = {}
                declared_aliases: set[str] = set()
                for item in ref_items:
                    mtype = str(item.get("media_type") or "image")
                    by_type[mtype] = by_type.get(mtype, 0) + 1
                    if item.get("alias"):
                        declared_aliases.add(str(item["alias"]))
                    ru = _check_frame_binding(
                        f"--ref ({item.get('alias') or item.get('target')})",
                        "VID-REF",
                        str(item.get("target") or ""),
                        sid,
                        project_root,
                        manifest,
                        findings,
                    )
                    if ru is not None:
                        resolved_ref_units.append(ru)
                if manifest is not None and resolved_ref_units:
                    has_empty_space = any(
                        u.get("layer") == "entity" and u.get("entity_group") == "spaces"
                        for u in resolved_ref_units
                    )
                    has_actor = any(
                        u.get("layer") == "entity" and u.get("entity_group") == "actors"
                        for u in resolved_ref_units
                    )
                    has_staged_shot = any(u.get("layer") == "shot" for u in resolved_ref_units)
                    if has_empty_space and has_actor and not has_staged_shot:
                        findings.append(
                            Finding(
                                "P0",
                                "VID-M2V-EMPTY-SPACE-PLATE",
                                "m2v 多参考含人物戏严禁直接挂载空景空间底板（未落人）与人物定妆卡；须遵循 OBS-011 先生成带人物物理站位的 `layer: shot` 组合首帧再挂单人定妆照，防止穿模与空间反转",
                                sid,
                            )
                        )
                for mtype, cnt in by_type.items():
                    cap = max_refs_by_type.get(mtype)
                    if cap and cnt > cap:
                        findings.append(
                            Finding(
                                "P0",
                                "VID-MAX-REFS",
                                f"--ref 中 {mtype} 数量 {cnt} 超出 {chosen_model} 分类上限 {cap}",
                                sid,
                            )
                        )
                if declared_aliases and aliases:
                    undeclared = sorted({a for a in aliases if a not in declared_aliases})
                    if undeclared:
                        findings.append(
                            Finding(
                                "P0",
                                "VID-UNDECLARED-ALIAS",
                                f"正文使用了未在 --ref 声明的 {{{{别名}}}}：{', '.join(undeclared)}",
                                sid,
                            )
                        )

        # 3. Duration consistency & model bounds
        shot_total = seg["total_duration"]
        table_dur = table["duration_sec"] if table else None
        # Seedance 2.0 multi-shot prompts use 镜头1/镜头2 without inline timestamps; fall back to table duration.
        if shot_total is None and supports_timestamps is False and table_dur is not None and SHOT_INDEX_RE.search(body_no_tail):
            shot_total = table_dur
        # Edit prompts reference an inner edit window (e.g. 4s-6s) rather than full clip length.
        if is_edit_task and not seg["shot_durations"] and len(timestamps) == 1 and table_dur is not None and table_dur >= timestamps[0][1]:
            shot_total = table_dur

        if shot_total is None:
            findings.append(Finding("P0", "VID-NO-DURATION", "正文缺少「分镜1：X秒」或连续时间戳明确时长标注", sid))
        else:
            if table_dur is not None and abs(table_dur - shot_total) > 0.05:
                findings.append(
                    Finding(
                        "P0",
                        "VID-DURATION-MISMATCH",
                        f"总表时长（{table_dur:g}s）与正文分镜合计（{shot_total:g}s）不一致",
                        sid,
                    )
                )
            if shot_total < dur_min or shot_total > dur_max:
                findings.append(
                    Finding(
                        "P0",
                        "VID-DURATION-RANGE",
                        f"片段时长 {shot_total:g}s 超出 {chosen_model} 允许范围 [{dur_min:g}s, {dur_max:g}s]",
                        sid,
                    )
                )

        # 4. Prompt length cap
        if len(body) > max_chars:
            findings.append(Finding("P0", "VID-PROMPT-LENGTH", f"提示词字数 {len(body)} 超出模型上限 {max_chars}", sid))

        # 5. Dialogue vs Silent tail + lip-sync / silent lock
        tail = seg["tail"]
        if not tail:
            findings.append(
                Finding(
                    "P0",
                    "VID-TAIL-MISSING",
                    "缺少标准结尾声明（声音只有...；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。）",
                    sid,
                )
            )
        elif has_dialogue:
            if "角色台词" not in tail:
                findings.append(Finding("P0", "VID-DIALOGUE-TAIL", "本段含角色台词，但结尾声轨声明漏写「角色台词、」", sid))
            if not LIPSYNC_RE.search(body_no_dialogue):
                findings.append(
                    Finding(
                        "P0",
                        "VID-LIPSYNC-MISSING",
                        "出镜对白段缺少明确口型动作句式（如「嘴唇随每个字清晰地一开一合」/「口型清晰同步」）或画外说明",
                        sid,
                    )
                )
        else:
            if "角色台词" in tail:
                findings.append(Finding("P0", "VID-SILENT-TAIL", "无台词静默段结尾严禁保留「角色台词、」，防模型自加人声", sid))
            if not SILENT_LOCK_RE.search(body_no_tail):
                findings.append(
                    Finding(
                        "P0",
                        "VID-SILENT-LOCK-MISSING",
                        "无台词段缺少明确静默锁（如「画面中所有出镜角色全程不说话」或「画面中无人出场」）",
                        sid,
                    )
                )

        # 6. Model hard_forbidden_patterns & soft_warning_patterns
        # Scan non-TODO rules against body_no_dialogue so spoken dialogue lines never trigger false positives.
        for rule in card.get("hard_forbidden_patterns", []):
            pattern = str(rule.get("pattern", ""))
            rule_id = str(rule.get("rule_id", "VID-HARD"))
            haystack = body_no_tail if rule_id == "VID-TODO" else body_no_dialogue
            try:
                matched = re.search(pattern, haystack, re.IGNORECASE)
            except re.error as exc:
                raise RegistryError(f"Invalid regex in model '{chosen_model}' rule '{rule_id}': {exc}") from exc
            if matched:
                findings.append(Finding("P0", rule_id, str(rule.get("message", "视频硬规违规")), sid))
        for rule in card.get("soft_warning_patterns", []):
            pattern = str(rule.get("pattern", ""))
            rule_id = str(rule.get("rule_id", "VID-SOFT"))
            try:
                matched = re.search(pattern, body_no_dialogue, re.IGNORECASE)
            except re.error as exc:
                raise RegistryError(f"Invalid regex in model '{chosen_model}' rule '{rule_id}': {exc}") from exc
            if matched:
                findings.append(Finding("P1", rule_id, str(rule.get("message", "视频提示词建议")), sid))

        # 6b. Official Seedance 2.0/2.5 model-specific structural guards
        if timestamps:
            if supports_timestamps is False:
                findings.append(
                    Finding(
                        "P0",
                        "VID-20-TIMESTAMP",
                        f"{chosen_model} 不支持精确时间戳（如 0s-3s），请改用镜头序号（镜头1/镜头2）让模型自然控节奏",
                        sid,
                    )
                )
            elif supports_timestamps is True:
                gap_reported = False
                for t_start, t_end in timestamps:
                    if t_end <= t_start:
                        findings.append(
                            Finding(
                                "P0",
                                "VID-25-TIMELINE-GAP",
                                f"时间戳区间 {t_start:g}s-{t_end:g}s 无效，结束时间须大于起始时间",
                                sid,
                            )
                        )
                        gap_reported = True
                        break
                if not gap_reported and not is_edit_task and timestamps[0][0] > 0.5:
                    findings.append(
                        Finding(
                            "P0",
                            "VID-25-TIMELINE-GAP",
                            f"首拍时间戳从 {timestamps[0][0]:g}s 起算而非 0s，Seedance 2.5 要求从 0s 开始的连续无空档时间轴",
                            sid,
                        )
                    )
                    gap_reported = True
                if not gap_reported and len(timestamps) >= 2:
                    for (prev_s, prev_e), (cur_s, cur_e) in zip(timestamps, timestamps[1:]):
                        if abs(cur_s - prev_e) > 0.5:
                            findings.append(
                                Finding(
                                    "P0",
                                    "VID-25-TIMELINE-GAP",
                                    f"时间轴存在断档或重叠：{prev_s:g}s-{prev_e:g}s 与 {cur_s:g}s-{cur_e:g}s 不连续，Seedance 2.5 要求连续无空档时间轴",
                                    sid,
                                )
                            )
                            break

        if is_edit_task and EDIT_MISREF_RE.search(body_no_dialogue):
            findings.append(
                Finding(
                    "P1",
                    "VID-EDIT-MISREF",
                    "视频编辑/延长任务误写了「参考视频」，官方要求直接点名「视频1」以免被误分类为普通全模态参考",
                    sid,
                )
            )

        if glow_eye_guard and GLOW_EYE_TRIGGER_RE.search(body_no_dialogue) and not GLOW_EYE_GUARD_RE.search(body_no_dialogue):
            findings.append(
                Finding(
                    "P1",
                    "VID-GLOW-EYE-CUE",
                    "强情绪词易诱发 Seedance 2.5 瞳孔异常发光，建议换用中性强度词或补写「正常人眼，眼睛不发光」",
                    sid,
                )
            )

        clauses = [c.strip() for c in SHOT_CLAUSE_SPLIT_RE.split(body_no_dialogue) if c and c.strip()]
        if not clauses:
            clauses = [body_no_dialogue]
        for clause in clauses:
            cleaned_clause = ACTIVE_CAM_NEGATED_RE.sub(" ", clause)
            if (
                LOCKED_CAM_RE.search(cleaned_clause)
                and ACTIVE_CAM_MOVE_RE.search(cleaned_clause)
                and not SEQ_CONNECTOR_RE.search(cleaned_clause)
            ):
                findings.append(
                    Finding(
                        "P1",
                        "VID-CAMERA-MOTION-CONFLICT",
                        "同一分镜子句同时写了“固定机位/静止”与“推拉/摇移/环绕”等主动运镜且缺少先后衔接词，易使视频模型运动矛盾；请拆分先后或保留一种机位意图",
                        sid,
                    )
                )
                break

        # 7. Dialogue pacing & model long-dialogue advisory
        dmin, dmax, dchars = _estimate_dialogue_bounds(dialogues)
        if has_dialogue and shot_total is not None:
            if dmax + 0.45 > shot_total:
                findings.append(
                    Finding(
                        "P1",
                        "VID-DIALOGUE-PACE",
                        f"台词共 {dchars} 字（预计 {dmin:.1f}–{dmax:.1f}s），与 {shot_total:g}s 时长偏紧，建议加 1s 防截尾",
                        sid,
                    )
                )
            if long_dlg_warn and any(len(CJK_CHAR_RE.findall(line)) > long_dlg_warn for line in dialogues):
                findings.append(
                    Finding(
                        "P1",
                        "VID-MODEL-LONG-DIALOGUE",
                        f"{chosen_model} 单句超过 {long_dlg_warn} 字对白易显僵硬或咬字偏轻，正式成片建议优先评估 Seedance 2.5",
                        sid,
                    )
                )

        if len(SHOT_INDEX_RE.findall(body_no_tail)) >= 2 and not timestamps and len(seg["shot_durations"]) < 2:
            findings.append(
                Finding(
                    "P1",
                    "VID-MULTISHOT-NO-SPLIT-DUR",
                    "多镜头段未分别标明每镜秒数（如 `镜头1：6秒`、`镜头2：5秒`），模型易自行挤占节奏导致某镜一晃而过或硬切",
                    sid,
                )
            )

        if has_dialogue and manifest is not None:
            actors_bucket = (manifest.get("entities") or {}).get("actors") or {}
            # G5-06: identify actual speaking actors in this segment rather than scanning unrelated actors.
            tbl_dlg = str((table or {}).get("dialogue") or "")
            matched_speakers: list[tuple[str, dict[str, Any]]] = []
            for aid, ent in actors_bucket.items():
                if not isinstance(ent, dict):
                    continue
                aname = str(ent.get("name") or "").strip()
                if not aname:
                    continue
                speaks_in_table = bool(re.search(rf"(?:^|[；;/\n])\s*{re.escape(aname)}\s*[:：]", tbl_dlg))
                speaks_in_body = bool(re.search(rf"{re.escape(aname)}[^\n。；]{{0,24}}(?:说|道|喊|问|低声|轻声|沉声|脱口|[\"“{{])", body_no_tail))
                if speaks_in_table or speaks_in_body:
                    matched_speakers.append((aid, ent))

            mounted_audio_targets: list[str] = []
            if binding and binding.get("has_ref"):
                for item in binding.get("refs") or []:
                    if item.get("media_type") == "audio":
                        mounted_audio_targets.append(str(item.get("target") or "").replace("\\", "/"))

            if matched_speakers:
                for aid, ent in matched_speakers:
                    aname = str(ent.get("name") or aid)
                    vp = ent.get("voice_profile") if isinstance(ent.get("voice_profile"), dict) else {}
                    tone = str(ent.get("tone_notes") or vp.get("tone_notes") or "").strip()
                    if tone:
                        tone_parts = [p.strip() for p in re.split(r"[；;、，,\s]+", tone) if len(p.strip()) >= 2]
                        has_tone_match = bool(VOICE_TONE_HINT_RE.search(body_no_dialogue)) or any(p in body_no_dialogue for p in tone_parts)
                        if not has_tone_match:
                            findings.append(
                                Finding(
                                    "P1",
                                    "VID-VOICE-TONE-MISSING",
                                    f"本段说话人 {aname}（{aid}）已定义声线锚（{tone}），但提示词未描写音色/声线质感，易触发声纹随机漂移",
                                    sid,
                                )
                            )
                    ref_audio = str(ent.get("ref_audio_path") or vp.get("ref_audio_path") or "").strip().replace("\\", "/")
                    if ref_audio:
                        audio_mounted = any(
                            ref_audio in tgt or Path(ref_audio).name == Path(tgt.removeprefix("file:")).name
                            for tgt in mounted_audio_targets
                        )
                        if not audio_mounted:
                            is_m2v = bool(binding and binding.get("has_ref"))
                            lvl = "P0" if is_m2v else "P1"
                            findings.append(
                                Finding(
                                    lvl,
                                    "VID-SPEAKER-DRY-AUDIO-MISSING",
                                    f"本段说话人 {aname}（{aid}）已建有参考干声 `{ref_audio}`，{'m2v 模式必须在 `--ref` 挂载该干声' if is_m2v else '首尾帧模式无法挂载干声，请特别确认文字声线锚写实充分或评估改走 m2v 挂载干声'}",
                                    sid,
                                )
                            )
            else:
                has_any_tone = any(
                    isinstance(ent, dict)
                    and bool(str(ent.get("tone_notes") or ((ent.get("voice_profile") or {}).get("tone_notes") if isinstance(ent.get("voice_profile"), dict) else "") or "").strip())
                    for ent in actors_bucket.values()
                )
                if has_any_tone and not VOICE_TONE_HINT_RE.search(body_no_dialogue):
                    findings.append(
                        Finding(
                            "P1",
                            "VID-VOICE-TONE-MISSING",
                            "剧本/实体已定义角色 tone_notes 声线锚，但本段对白未描述音色/声线质感（如低哑女声/偏薄年轻男声/软糯童声），易触发声纹随机漂移",
                            sid,
                        )
                    )

        if has_dialogue:
            actor_ref_cnt = sum(
                1 for u in resolved_ref_units if u.get("layer") == "entity" and u.get("entity_group") == "actors"
            )
            char_names = [
                c.strip()
                for c in re.split(r"[、,，/]+", str((table or {}).get("characters") or ""))
                if c.strip() and c.strip() != "无人"
            ]
            if (actor_ref_cnt >= 2 or len(char_names) >= 2) and not NONSPEAKER_LOCK_RE.search(body_no_tail):
                findings.append(
                    Finding(
                        "P1",
                        "VID-NONSPEAKER-LOCK-MISSING",
                        "多人同场对白段缺少未发言角色闭嘴锁（如「未开口角色保持嘴唇全程轻闭」），易引发多人口型串音乱动",
                        sid,
                    )
                )

        segment_stats.append(
            {
                "id": sid,
                "duration_sec": shot_total or table_dur or 0.0,
                "dialogue_count": len(dialogues),
                "dialogue_chars": dchars,
                "dialogue_est_sec": [dmin, dmax] if has_dialogue else [0.0, 0.0],
                "first_frame": binding["first_frame"] if binding else None,
                "last_frame": binding["last_frame"] if binding else None,
            }
        )

    findings.extend(observation_preflight_findings({chosen_model}, include_generic=False))
    return {
        "model": chosen_model,
        "act": norm_act,
        "segment_count": len(segments),
        "total_duration_sec": round(sum(s["duration_sec"] for s in segment_stats), 2),
        "segments": segment_stats,
        **summary(findings),
    }


def lint_video_file(
    path: Path,
    model_id: str | None = None,
    project_root: Path | None = None,
    manifest: dict[str, Any] | None = None,
    registry_root: Path | None = None,
    act: str | None = None,
) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Cannot read video script {path}: {exc}") from exc
    resolved_act = act if act is not None else _infer_act_from_path(path, manifest)
    result = lint_video_text(
        text,
        model_id=model_id,
        project_root=project_root,
        manifest=manifest,
        registry_root=registry_root,
        act=resolved_act,
    )
    result["file"] = (
        path.relative_to(project_root).as_posix()
        if project_root and project_root in path.resolve().parents
        else str(path)
    )
    return result


def scaffold_video_script(
    slug: str,
    act: str = "01",
    *,
    model_id: str | None = None,
    output_path: Path | None = None,
    overwrite: bool = False,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Auto-generate Stage-4 shots/E{act}.md skeleton from Stage-1 units, pack_group, frames & speaker anchors (G5-06)."""
    data = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    norm_act = normalize_act_id(act) or "01"
    proj = data.get("project") or {}
    chosen_model = str(model_id or proj.get("default_video_model") or "seedance-2.5").strip()
    models = load_models(registry_root or REGISTRY_ROOT)
    card = models.get(chosen_model) or {}
    caps = card.get("capabilities") or {}
    dur_min = int(caps.get("duration_min", 4) or 4)
    dur_max = int(caps.get("duration_max", 30 if "2.5" in chosen_model else 15) or 15)
    supports_ts = bool(caps.get("supports_timestamps", True))

    style_layers = proj.get("style_layers") if isinstance(proj.get("style_layers"), dict) else {}
    base_style = str(style_layers.get("base_imaging_zh") or proj.get("fixed_style_sentence") or "真人实拍写实电影质感").strip()
    actors_bucket = (data.get("entities") or {}).get("actors") or {}
    units_map = data.get("units") or {}

    act_shots: list[tuple[str, dict[str, Any]]] = []
    for uid, u in units_map.items():
        if u.get("layer") != "shot":
            continue
        if u.get("trial_status") in {"archived", "promoted"}:
            continue
        if (normalize_act_id(u.get("act")) or "01") != norm_act:
            continue
        act_shots.append((uid, u))
    if not act_shots:
        raise ManifestError(f"第 {norm_act} 幕尚无任何分镜单元，无法生成 Stage 4 视频骨架")
    act_shots.sort(key=_shot_sort_key)

    # Group by Stage-1 pack_group (preserving chronological order); ungrouped shots stand alone per shot_id.
    grouped: list[tuple[str, list[tuple[str, dict[str, Any]]]]] = []
    group_index: dict[str, int] = {}
    for uid, u in act_shots:
        pg = str(u.get("pack_group") or "").strip()
        raw_sid = str(u.get("shot_id") or uid).strip()
        key = pg or f"SHOT::{raw_sid}"
        if key not in group_index:
            group_index[key] = len(grouped)
            grouped.append((key, []))
        grouped[group_index[key]][1].append((uid, u))

    table_rows: list[str] = []
    ref_lines: list[str] = []
    sections: list[str] = []
    generated_segments: list[dict[str, Any]] = []

    for seg_idx, (gkey, items) in enumerate(grouped, start=1):
        seg_id = gkey if not gkey.startswith("SHOT::") else f"S{seg_idx:02d}"
        by_shot: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for uid, u in items:
            by_shot.setdefault(str(u.get("shot_id") or uid), []).append((uid, u))
        shot_groups = list(by_shot.values())
        is_packed = len(shot_groups) >= 2

        start_units = [uid for uid, u in items if str(u.get("keyframe_slot") or "start").lower() == "start"]
        end_units = [uid for uid, u in items if str(u.get("keyframe_slot") or "").lower() == "end"]
        first_uid = start_units[0] if start_units else items[0][0]
        last_uid = end_units[-1] if (end_units and not is_packed) else None

        # Collect speaker anchors & dry audios for shots in this segment
        speaker_names: list[str] = []
        speaker_notes: list[str] = []
        speaker_audios: list[tuple[str, str]] = []
        dialogues_raw: list[str] = []
        shot_durs: list[int] = []
        moves: list[str] = []
        mouth_flags: list[str] = []

        for grp in shot_groups:
            main_u = grp[0][1]
            raw_d = float(main_u.get("est_duration_sec") or 4.0)
            shot_durs.append(max(2, int(round(raw_d))))
            mv = str(main_u.get("planned_camera_move") or "固定").strip()
            if mv not in moves:
                moves.append(mv)
            spk_id = str(main_u.get("speaker_id") or "").strip()
            dlg = str(main_u.get("dialogue_excerpt") or "").strip()
            mv_vis = main_u.get("mouth_visible")
            if dlg and dlg not in {"无", "none", "None", "-"}:
                ent = actors_bucket.get(spk_id) if spk_id else None
                sname = str((ent or {}).get("name") or spk_id or "角色").strip()
                if sname not in speaker_names:
                    speaker_names.append(sname)
                if isinstance(ent, dict):
                    vp = ent.get("voice_profile") if isinstance(ent.get("voice_profile"), dict) else {}
                    tone = str(ent.get("tone_notes") or vp.get("tone_notes") or "").strip()
                    if tone and f"{sname}:{tone}" not in speaker_notes:
                        speaker_notes.append(f"{sname}({tone})")
                    ra = str(ent.get("ref_audio_path") or vp.get("ref_audio_path") or "").strip().replace("\\", "/")
                    if ra and (sname, ra) not in speaker_audios:
                        speaker_audios.append((sname, ra))
                is_offscreen = mv_vis is False
                mouth_flags.append("画外音" if is_offscreen else "出镜开口")
                dialogues_raw.append(f'{sname}："{dlg}"' if "：" not in dlg and ":" not in dlg else dlg)

        total_dur = max(dur_min, min(dur_max, sum(shot_durs) if shot_durs else dur_min))
        has_dlg = bool(dialogues_raw)
        use_m2v = is_packed or bool(speaker_audios)

        if use_m2v:
            ref_parts = [f"--ref 首帧=unit:{first_uid}"]
            for s_idx, (sname, ra) in enumerate(speaker_audios, start=1):
                ref_parts.append(f"--ref 音{s_idx}_{sname}=file:{ra}")
            ref_lines.append(f"{seg_id}: {' '.join(ref_parts)}")
        else:
            fl_parts = [f"first-frame=unit:{first_uid}"]
            if last_uid:
                fl_parts.append(f"last-frame=unit:{last_uid}")
            ref_lines.append(f"{seg_id}: {' '.join(fl_parts)}")

        chars_cell = "、".join(speaker_names) if speaker_names else "无人"
        dlg_cell = " / ".join(dialogues_raw) if dialogues_raw else "无"
        func_cell = "连拍装箱" if is_packed else ("对白" if has_dlg else "空镜")
        table_rows.append(f"| {seg_id} | {total_dur}s | {func_cell} | {'→'.join(moves)} | {chars_cell} | 主场景 | {dlg_cell} |")

        body_lines = [
            f"## {seg_id}",
            "",
            f"基础视觉风格：{base_style}",
            "",
            "画面具体需要展示的内容：",
        ]
        if use_m2v:
            body_lines.append("以{{首帧}}为组合首帧基准。")

        # Build per-shot beat clauses
        elapsed = 0
        scaled_durs = list(shot_durs)
        if scaled_durs and sum(scaled_durs) != total_dur:
            scaled_durs[-1] = max(1, total_dur - sum(scaled_durs[:-1]))
        dlg_cursor = 0
        for s_idx, grp in enumerate(shot_groups, start=1):
            main_u = grp[0][1]
            d_i = scaled_durs[s_idx - 1] if s_idx - 1 < len(scaled_durs) else total_dur
            prefix = (
                f"镜头{s_idx}｜{elapsed}s-{elapsed + d_i}s："
                if (supports_ts and len(shot_groups) >= 2)
                else f"分镜{s_idx}：{d_i}秒："
            )
            elapsed += d_i
            move_desc = str(main_u.get("planned_camera_move") or "固定机位").strip()
            dlg = str(main_u.get("dialogue_excerpt") or "").strip()
            if dlg and dlg not in {"无", "none", "None", "-"}:
                spk_id = str(main_u.get("speaker_id") or "").strip()
                ent = actors_bucket.get(spk_id) if spk_id else None
                sname = str((ent or {}).get("name") or spk_id or "角色").strip()
                vp = (ent or {}).get("voice_profile") if isinstance((ent or {}).get("voice_profile"), dict) else {}
                tone = str((ent or {}).get("tone_notes") or vp.get("tone_notes") or "").strip()
                tone_cue = f"以{tone}音色" if tone else ""
                if main_u.get("mouth_visible") is False:
                    line_txt = f"{prefix}{move_desc}，画面保留动作与停顿，{sname}画外音{tone_cue}说：\"{dlg}\"。"
                else:
                    line_txt = f"{prefix}{move_desc}，{sname}{tone_cue}开口说：\"{dlg}\"，说完嘴唇自然闭合。"
                dlg_cursor += 1
            else:
                if speaker_names:
                    line_txt = f"{prefix}{move_desc}，画面中角色保持沉默停顿，嘴唇轻闭不说话。"
                else:
                    line_txt = f"{prefix}{move_desc}，画面中无人出场，全程静默无任何台词。"
            body_lines.append(line_txt)

        if has_dlg:
            if len(speaker_names) >= 2:
                body_lines.append("未发言角色保持嘴唇全程轻闭。")
            tail = "声音只有角色台词、环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。"
        else:
            tail = "声音只有环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。"
        body_lines.append(tail)
        sections.append("\n".join(body_lines))
        generated_segments.append(
            {
                "id": seg_id,
                "duration_sec": total_dur,
                "mode": "m2v" if use_m2v else "first_last_frame",
                "first_frame": first_uid,
                "last_frame": last_uid,
                "speakers": speaker_names,
                "dry_audios": [ra for _, ra in speaker_audios],
            }
        )

    title = str(proj.get("title") or slug)
    header = [
        f"# 《{title}》E{norm_act} 视频分镜（自动骨架 · {chosen_model}）",
        "",
        "| 段 | 时长 | 功能·档位 | 主运镜 | 出场人物 | 场景 | 台词 |",
        "|---|---|---|---|---|---|---|",
        *table_rows,
        "",
        "<!-- 生成参考（由 Stage 1 装箱与闸 2 声线底座自动流转生成，可按需微调文案与时间分配）",
        *ref_lines,
        "-->",
        "",
        *sections,
        "",
    ]
    md_text = "\n".join(header)
    target_path = output_path or sandbox_path(root, f"shots/E{norm_act}.md")
    if target_path.exists() and not overwrite:
        raise ManifestError(f"{target_path} 已存在；如需覆盖重生成骨架请传 overwrite=True（或 --overwrite）")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(md_text, encoding="utf-8")
    rel_out = target_path.relative_to(root).as_posix() if root in target_path.resolve().parents else str(target_path)
    return {
        "slug": slug,
        "act": norm_act,
        "model": chosen_model,
        "file": rel_out,
        "segment_count": len(generated_segments),
        "segments": generated_segments,
    }
