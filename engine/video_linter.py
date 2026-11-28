from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .linter import BRACE_TOKEN_RE, Finding, summary
from .registry import REGISTRY_ROOT, load_models


SECTION_HEAD_RE = re.compile(r"^##\s+([A-Za-z0-9_.-]+)\s*$", re.MULTILINE)
TABLE_ROW_RE = re.compile(r"^\|\s*([A-Za-z0-9_.-]+)\s*\|\s*(\d+(?:\.\d+)?)s\s*\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|", re.MULTILINE)
REF_COMMENT_RE = re.compile(r"<!--(.*?)-->", re.DOTALL)
REF_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*:\s*(.+?)\s*$")
STYLE_LINE_RE = re.compile(r"^基础视觉风格：\s*(.+?)\s*$", re.MULTILINE)
SHOT_DUR_RE = re.compile(r"分镜\s*\d+\s*[:：]\s*(\d+(?:\.\d+)?)\s*秒")
TAIL_LINE_RE = re.compile(r"^声音只有.+不要生成\s*BGM.*$", re.MULTILINE)
QUOTED_DIALOGUE_RE = re.compile(r'["“]([^"”]{2,})["”]')
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff0-9A-Za-z]")
SILENT_LOCK_RE = re.compile(r"(?:全程不说话|无任何台词|无人出场|保持嘴唇[^，。；]*闭|嘴唇全程轻闭|嘴唇闭合)")
LIPSYNC_RE = re.compile(r"(?:嘴唇|一开一合|口型|画外|V\.O\.)")
TIMESTAMP_RANGE_RE = re.compile(r"(?:\[)?(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*[-–—~到至]\s*(\d+(?:\.\d+)?)\s*(?:s|秒)(?:\])?", re.IGNORECASE)
EDIT_INTENT_RE = re.compile(r"(?:局部修改|编辑视频|修改视频|替换[^，。；\n]{0,12}视频|向后延长|向前延长|续写[^，。；\n]{0,8}视频|延长[^，。；\n]{0,8}视频)")
EDIT_MISREF_RE = re.compile(r"参考\s*@?(?:视频|Video)\s*\d*", re.IGNORECASE)
GLOW_EYE_TRIGGER_RE = re.compile(r"(?:狂热膜拜|狂热|极度惊骇|双眼放光|眼神炽热|fanatical|extremely shocked)", re.IGNORECASE)
GLOW_EYE_GUARD_RE = re.compile(r"(?:眼睛不发光|双目不发光|正常人眼|normal human eyes|no glowing eyes|eyes do not glow)", re.IGNORECASE)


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
            has_first = "first-frame=" in spec
            has_last = "last-frame=" in spec
            has_ref = bool(re.search(r"(?:^|\s)--?ref\b|(?:^|\s)ref=", spec))
            first_match = re.search(r"first-frame=(\S+)", spec)
            ref_bindings[seg_id] = {
                "raw": spec,
                "first_frame": first_match.group(1) if first_match else None,
                "has_first_frame": has_first,
                "has_last_frame": has_last,
                "has_ref": has_ref,
            }

    sections: list[dict[str, Any]] = []
    matches = list(SECTION_HEAD_RE.finditer(text))
    for i, match in enumerate(matches):
        seg_id = match.group(1).strip()
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        style_match = STYLE_LINE_RE.search(body)
        tail_match = TAIL_LINE_RE.search(body)
        body_no_tail = TAIL_LINE_RE.sub("", body).strip()
        body_no_dialogue = QUOTED_DIALOGUE_RE.sub("", body_no_tail)
        shot_durs = [float(d) for d in SHOT_DUR_RE.findall(body_no_tail)]
        timestamps = [(float(m.group(1)), float(m.group(2))) for m in TIMESTAMP_RANGE_RE.finditer(body_no_dialogue)]
        dialogues = [d.strip() for d in QUOTED_DIALOGUE_RE.findall(body_no_tail) if d.strip()]
        total_dur: float | None = round(sum(shot_durs), 2) if shot_durs else None
        if total_dur is None and timestamps:
            total_dur = round(max(end for _, end in timestamps), 2)
        sections.append(
            {
                "id": seg_id,
                "body": body,
                "body_no_tail": body_no_tail,
                "body_no_dialogue": body_no_dialogue,
                "style": style_match.group(1).strip() if style_match else "",
                "tail": tail_match.group(0).strip() if tail_match else "",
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


def _check_first_frame_exists(first_frame: str, project_root: Path | None, manifest: dict[str, Any] | None) -> bool:
    if not project_root:
        return True
    if first_frame.startswith("file:"):
        rel = first_frame[len("file:"):].strip()
        base = project_root.resolve()
        target = (base / rel).resolve()
        return (target == base or base in target.parents) and target.is_file()
    if first_frame.startswith("node:"):
        key = first_frame[len("node:"):].strip()
        stem = key.split("/")[-1]
        for candidate in (
            project_root / "shots_img" / f"{stem}.png",
            project_root / "shots_img" / f"{stem}.jpg",
            project_root / "cast" / f"{stem}.png",
        ):
            if candidate.is_file():
                return True
        if manifest:
            # Match unit IDs like ACT01-S01W from E01.S01W
            short = stem.split(".")[-1]
            for uid, unit in (manifest.get("units") or {}).items():
                if uid == stem or uid.endswith(f"-{short}") or uid == short:
                    approved = unit.get("approved_version")
                    rec = next((v for v in unit.get("versions") or [] if v.get("version") == approved), None)
                    if rec and rec.get("file") and (project_root / str(rec["file"])).is_file():
                        return True
        return False
    return True


def lint_video_text(
    text: str,
    model_id: str | None = None,
    project_root: Path | None = None,
    manifest: dict[str, Any] | None = None,
    registry_root: Path | None = None,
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
        return {"model": chosen_model, "segment_count": len(segments), "segments": [], **summary(findings)}

    if not segments:
        findings.append(Finding("P0", "VID-EMPTY", "未在文档中解析到任何 `## SXX` 视频分镜段"))
        return {"model": chosen_model, "segment_count": 0, "segments": [], **summary(findings)}

    caps = card.get("capabilities") or {}
    advisory = card.get("advisory") or {}
    dur_min = float(caps.get("duration_min", 4))
    dur_max = float(caps.get("duration_max", 15))
    max_chars = int(caps.get("max_prompt_chars", 5000))
    supports_timestamps = caps.get("supports_timestamps")
    long_dlg_warn = int(advisory.get("long_dialogue_warn_chars", 0) or 0)
    glow_eye_guard = bool(advisory.get("glow_eye_guard", False))

    baseline_style = ""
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

        # 1. Style consistency
        style = seg["style"]
        if not style:
            findings.append(Finding("P0", "VID-STYLE-MISSING", "缺少「基础视觉风格：」固定风格句", sid))
        elif not baseline_style:
            baseline_style = style
        elif style != baseline_style:
            findings.append(Finding("P0", "VID-STYLE-DRIFT", "固定视觉风格句与首段不一致，严禁同义改写", sid))

        # 2. First-frame vs --ref / {{alias}} exclusivity
        aliases = BRACE_TOKEN_RE.findall(body)
        if binding and binding["has_first_frame"]:
            if binding["has_ref"]:
                findings.append(Finding("P0", "VID-FIRST-FRAME-REF-CONFLICT", "首帧直驱模式（first-frame）严禁与 --ref 混用", sid))
            if aliases:
                findings.append(
                    Finding(
                        "P0",
                        "VID-FIRST-FRAME-ALIAS",
                        f"首帧直驱模式正文残留 {{{{别名}}}}（{', '.join(aliases)}），须改为纯文本角色名",
                        sid,
                    )
                )
            if binding["first_frame"] and not _check_first_frame_exists(binding["first_frame"], project_root, manifest):
                findings.append(
                    Finding(
                        "P0",
                        "VID-FIRST-FRAME-MISSING",
                        f"首帧参考文件未在本地项目找到或未过审：{binding['first_frame']}",
                        sid,
                    )
                )

        # 3. Duration consistency & model bounds
        shot_total = seg["total_duration"]
        table_dur = table["duration_sec"] if table else None
        if shot_total is None:
            findings.append(Finding("P0", "VID-NO-DURATION", "正文缺少「分镜1：X秒」明确时长标注", sid))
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
            findings.append(Finding("P0", "VID-TAIL-MISSING", "缺少标准结尾声明（声音只有...；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。）", sid))
        elif has_dialogue:
            if "角色台词" not in tail:
                findings.append(Finding("P0", "VID-DIALOGUE-TAIL", "本段含角色台词，但结尾声轨声明漏写「角色台词、」", sid))
            if not LIPSYNC_RE.search(body_no_tail):
                findings.append(Finding("P0", "VID-LIPSYNC-MISSING", "出镜对白段缺少明确口型句式（如「嘴唇随每个字清晰地一开一合」）或画外说明", sid))
        else:
            if "角色台词" in tail:
                findings.append(Finding("P0", "VID-SILENT-TAIL", "无台词静默段结尾严禁保留「角色台词、」，防模型自加人声", sid))
            if not SILENT_LOCK_RE.search(body_no_tail):
                findings.append(Finding("P0", "VID-SILENT-LOCK-MISSING", "无台词段缺少明确静默锁（如「画面中所有出镜角色全程不说话」或「画面中无人出场」）", sid))

        # 6. Model hard_forbidden_patterns & soft_warning_patterns (scanned on body_no_tail to avoid matching the ending disclaimer)
        for rule in card.get("hard_forbidden_patterns", []):
            try:
                matched = re.search(str(rule.get("pattern", "")), body_no_tail, re.IGNORECASE)
            except re.error:
                matched = None
            if matched:
                findings.append(
                    Finding("P0", str(rule.get("rule_id", "VID-HARD")), str(rule.get("message", "视频硬规违规")), sid)
                )
        for rule in card.get("soft_warning_patterns", []):
            try:
                matched = re.search(str(rule.get("pattern", "")), body_no_tail, re.IGNORECASE)
            except re.error:
                matched = None
            if matched:
                findings.append(
                    Finding("P1", str(rule.get("rule_id", "VID-SOFT")), str(rule.get("message", "视频提示词建议")), sid)
                )

        # 6b. Official Seedance 2.0/2.5 model-specific structural guards (CAND-004)
        if timestamps:
            if supports_timestamps is False:
                findings.append(
                    Finding(
                        "P1",
                        "VID-20-TIMESTAMP",
                        f"{chosen_model} 不响应精确时间戳（如 0s-3s），请改用镜头序号（镜头1/镜头2）让模型自然控节奏",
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

        if EDIT_INTENT_RE.search(body_no_dialogue) and EDIT_MISREF_RE.search(body_no_dialogue):
            findings.append(
                Finding(
                    "P1",
                    "VID-EDIT-MISREF",
                    "视频编辑/延长任务误写了「参考视频」，官方要求直接点名「视频1」以免被误分类为普通全模态参考",
                    sid,
                )
            )

        if glow_eye_guard and GLOW_EYE_TRIGGER_RE.search(body_no_tail) and not GLOW_EYE_GUARD_RE.search(body_no_tail):
            findings.append(
                Finding(
                    "P1",
                    "VID-GLOW-EYE-CUE",
                    "强情绪词易诱发 Seedance 2.5 瞳孔异常发光，建议换用中性强度词或补写「正常人眼，眼睛不发光」",
                    sid,
                )
            )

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

        segment_stats.append(
            {
                "id": sid,
                "duration_sec": shot_total or table_dur or 0.0,
                "dialogue_count": len(dialogues),
                "dialogue_chars": dchars,
                "dialogue_est_sec": [dmin, dmax] if has_dialogue else [0.0, 0.0],
                "first_frame": binding["first_frame"] if binding else None,
            }
        )

    return {
        "model": chosen_model,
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
) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Cannot read video script {path}: {exc}") from exc
    result = lint_video_text(text, model_id=model_id, project_root=project_root, manifest=manifest, registry_root=registry_root)
    result["file"] = path.relative_to(project_root).as_posix() if project_root and project_root in path.resolve().parents else str(path)
    return result
