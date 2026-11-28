"""Script Workshop 2.0: 3-step progressive co-creation, P0/P1 checks, scoped revision, diffs, and multi-act append."""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

from .codex_analysis import generate_text, read_chat_model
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
from .reference_analysis import WORKERS, _bound_thread, _codex_cli, _model_slot, _try_lock
from .reference_breakdown import list_reference_breakdowns, load_breakdown, parse_json_payload
from .registry import load_platforms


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


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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


def validate_script_pack(
    content: str,
    *,
    mode: str = "original",
    target_act: str = "01",
    locked_prefix: str = "",
) -> dict[str, Any]:
    """Run hard P0 checks and soft P1 production advisories on 01_script_pack.md."""
    text = (content or "").strip()
    p0: list[dict[str, str]] = []
    p1: list[dict[str, str]] = []

    if not _has_meaningful_body(text):
        p0.append({"code": "EMPTY_BODY", "message": "缺少可读的剧本正文内容。"})
        return {"ok": False, "p0": p0, "p1": p1, "stats": {"actors": 0, "spaces": 0, "props": 0}}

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

    if mode == "append_act":
        if locked_prefix.strip() and not text.startswith(locked_prefix.rstrip()):
            p0.append({"code": "LOCKED_PREFIX_MODIFIED", "message": "追加新幕时不可修改已锁定的前幕内容。"})
        added_tail = text[len(locked_prefix.rstrip()):] if locked_prefix.strip() and text.startswith(locked_prefix.rstrip()) else text
        act_norm = normalize_act_id(target_act) or "02"
        if not any(_act_heading_matches(line, act_norm) for line in added_tail.splitlines()):
            p0.append({"code": "MISSING_NEW_ACT", "message": f"追加内容缺少第 {act_norm} 幕标题（如 `### 第 {act_norm} 幕：...`）。"})
        if not re.search(r"(?:跨幕\s*4\s*维交接|交接维度|上一(?:集|幕)末镜)", added_tail):
            p0.append({"code": "MISSING_HANDOFF_4D", "message": "追加第 N≥2 幕必须包含「跨幕 4 维交接卡」（妆容余韵/情绪弧/站坐位/道具状态）。"})

    # Soft P1 advisories (non-blocking)
    if len(actor_ids) > 3:
        p1.append({"code": "TOO_MANY_ACTORS", "message": f"当前出现 {len(actor_ids)} 个角色编码，建议做人物减法收敛至 1–2 主角 + 1 功能对手以降低 AI 跨镜一致性成本。"})
    if len(space_ids) > 2:
        p1.append({"code": "TOO_MANY_SPACES", "message": f"当前出现 {len(space_ids)} 个空间编码，建议收敛为 1–2 个强氛围独立单空间。"})
    if "黄金 3 秒" not in text and "黄金3秒" not in text:
        p1.append({"code": "MISSING_HOOK_3S", "message": "建议显式写明「黄金 3 秒钩子（视觉 + 听觉）」，提升开场抓人速度。"})
    if mode == "adaptation" and not re.search(r"(?:改编对照|留骨架|换血肉|原片节拍)", text):
        p1.append({"code": "MISSING_ADAPTATION_TABLE", "message": "对标改编模式建议补充第 4 章《参考视频改编对照简表》，清晰对照保留骨架与原创替换。"})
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
        key: str(swap_raw.get(key) or "").strip()[:400]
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
        "keep_items": keep_items[:12],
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
        })

    outline = {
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
    return {
        "schema_version": "2.0",
        "step": step,
        "free_reference": str(loaded.get("free_reference") or ""),
        "brief": brief,
        "outline": loaded.get("outline") if isinstance(loaded.get("outline"), dict) else None,
        "versions": loaded.get("versions") if isinstance(loaded.get("versions"), list) else [],
        "active_job": loaded.get("active_job") if isinstance(loaded.get("active_job"), dict) else None,
    }


def _save_state(root: Path, state: dict[str, Any]) -> None:
    sandbox_path(root, WORKSHOP_DIR).mkdir(parents=True, exist_ok=True)
    atomic_write_json(sandbox_path(root, STATE_REL), state)


def _lease(root: Path):
    directory = sandbox_path(root.parent, ".script-workshop-locks")
    directory.mkdir(exist_ok=True)
    return _try_lock(sandbox_path(directory, root.name + ".lock"), create=True)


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


def _build_handoff(slug: str, project: dict[str, Any], state: dict[str, Any], stage: str) -> str:
    brief = state.get("brief") or {}
    mode_label = {"original": "原创", "adaptation": "对标改编", "append_act": f"追加第 {brief.get('target_act', '02')} 幕"}.get(
        brief.get("mode", "original"), "原创"
    )
    if stage == "outline":
        return (
            f"请帮剧目《{project.get('title', slug)}》（{slug}）完成剧本工坊 Step 2【结构化故事蓝图与节拍大纲】（模式：{mode_label}）：\n"
            f"1. 请先运行 `python3 studio.py workshop-status {slug}` 读取已保存的创作简报（含留骨架/换血肉配置与参考拆解路径）；\n"
            f"2. 严格按 `story-craft-playbook.md`（人物/空间减法、黄金 3 秒双钩、≥30% 视觉潜台词）产出蓝图 JSON（logline / fixed_style_sentence / asset_style_sentence / actors / spaces / props / acts / adaptation_table）；\n"
            f"3. 后台执行 `python3 studio.py save-outline {slug} --json-file <蓝图JSON>` 落盘，暗房将自动刷新展示可编辑蓝图卡片。"
        )
    return (
        f"请帮剧目《{project.get('title', slug)}》（{slug}）完成剧本工坊 Step 3【拍摄定稿剧本】（模式：{mode_label}）：\n"
        f"1. 请先运行 `python3 studio.py workshop-status {slug}` 读取已确认的 Step 2 故事蓝图与当前剧本；\n"
        f"2. 严格按 `skills/visual-storyboard-director/references/script-pack-template.md` 全 6 章规格撰写（必须含确切「全片固定风格句：」和「纯灰底资产风格句：」）；\n"
        f"3. 后台执行 `python3 studio.py save-script-draft {slug} --file <剧本MD>` 跑完分级体检并入库候选稿，暗房将自动刷新供我比对采纳。"
    )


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


def _draft_write_lock(root):
    directory = sandbox_path(root.parent, ".script-workshop-locks")
    directory.mkdir(exist_ok=True)
    handle = _try_lock(directory / (root.name + ".draft.lock"), create=True)
    if handle is None:
        raise ManifestError("剧本正在保存，请稍后重试。")
    return handle


def _present_workshop(root: Path, slug: str, manifest: dict[str, Any], state: dict[str, Any], script_text: str) -> dict[str, Any]:
    job = dict(state.get("active_job") or {})
    if job.get("status") == "running":
        lease = _lease(root)
        if lease is not None:
            with lease:
                latest = _read_state(root, manifest, script_text)
                latest_job = latest.get("active_job") or {}
                if latest_job.get("status") != "running":
                    job = latest_job
                    state = latest
                else:
                    job.update(status="failed", message="上次工坊生成任务已中断，可以重新生成。")
                    state["active_job"] = job
                    _save_state(root, state)

    locked = bool(manifest["project"].get("script_locked"))
    brief = state["brief"]
    validation = validate_script_pack(
        script_text,
        mode="adaptation" if brief.get("reference_file") and not locked else "original",
        target_act=brief.get("target_act", "01"),
    ) if _has_meaningful_body(script_text) else {"ok": False, "p0": [], "p1": [], "stats": {"actors": 0, "spaces": 0, "props": 0}}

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
        )
        candidate_diff = diff_texts(script_text, candidate_content, "当前剧本", "新候选稿")

    reader_candidate, saved = _reader_sources(root, state, script_text)
    has_codex = bool(_bound_thread(root.parent) and _codex_cli())
    ref_dir = root / "reference"
    ref_videos = [
        {"name": p.name, "file": f"reference/{p.name}"}
        for p in sorted(ref_dir.iterdir())
        if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}
    ] if ref_dir.is_dir() else []

    return {
        "schema_version": "2.0",
        "step": state["step"],
        "free_reference": state.get("free_reference", ""),
        "script_locked": locked,
        "next_act_id": next_act_id(script_text, manifest),
        "existing_acts": [f"{n:02d}" for n in _parse_act_numbers(script_text, manifest)],
        "execution_mode": "codex" if has_codex else "agent_handoff",
        "brief": brief,
        "outline": state.get("outline"),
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
            "outline": _build_handoff(slug, manifest["project"], state, "outline"),
            "script": _build_handoff(slug, manifest["project"], state, "script"),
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


def _build_outline_prompt(
    project: dict[str, Any],
    platform: dict[str, Any],
    brief: dict[str, Any],
    breakdown: dict[str, Any] | None,
    existing_outline: dict[str, Any] | None,
    existing_script: str,
    existing_entities: dict[str, Any],
    feedback: str,
) -> str:
    playbook = _read_guide(PLAYBOOK_PATH)
    bible = _read_guide(VISUAL_BIBLE_PATH)
    payload = {
        "片名": project.get("title", ""),
        "目标平台": platform.get("name", project.get("platform", "")),
        "画幅": platform.get("aspect_ratio", ""),
        "创作简报": brief,
        "对标拆解蓝图": {
            "core_diagnosis": breakdown.get("core_diagnosis"),
            "beats": breakdown.get("beats"),
            "visual_dna_and_subtraction": breakdown.get("visual_dna_and_subtraction"),
            "adaptation_blueprint": breakdown.get("adaptation_blueprint"),
        } if breakdown else None,
        "已有实体登记": existing_entities,
        "已有故事蓝图": existing_outline,
        "已锁定前幕剧本": existing_script if brief.get("mode") == "append_act" else "",
        "创作者本轮调整意见": feedback,
    }
    schema_hint = (
        "{\n"
        '  "logline": "一句话故事核",\n'
        '  "fixed_style_sentence": "全片固定风格句（逐字复用，不含环境矛盾词）",\n'
        '  "asset_style_sentence": "纯灰底资产风格句（不含环境光/夜景词）",\n'
        '  "mood_and_anti_ai": "物理光源与反AI糖水味质感约束",\n'
        '  "actors": [{"id": "ACT-01", "name": "角色名", "baseline_look": "洁净中性常服与气质", "voice_anchor": "音色/语速/停顿", "ref_audio_path": ""}],\n'
        '  "spaces": [{"id": "SPC-01", "name": "独立单空间名", "topology_and_lights": "折角/门窗/实用光源/180度主轴"}],\n'
        '  "props": [{"id": "PRP-01", "name": "核心道具名", "s0": "起始态", "s1": "变化态"}],\n'
        '  "acts": [{\n'
        '    "act_id": "01", "title": "幕名", "hook_3s": "黄金3秒视觉+听觉双钩",\n'
        '    "beats": [{"beat_id": "B01", "phase": "起势|升温|反转|爆点|收束", "summary": "具象动作与事件", "visual_subtext": "视觉潜台词", "dialogue_hint": "精炼口语方向"}],\n'
        '    "ending": "留白余韵或3秒悬念卡点",\n'
        '    "handoff_4d": null\n'
        "  }],\n"
        '  "adaptation_table": [{"ref_beat": "原片节拍", "kept_skeleton": "保留骨架", "adapted_plot": "原创替换"}]\n'
        "}"
    )
    append_rule = (
        f"当前处于【锁本后滚动追加第 {brief.get('target_act', '02')} 幕】模式：必须沿用已有实体 ID（仅按需增量新增），"
        f"且 `acts` 仅规划第 {brief.get('target_act', '02')} 幕并填齐 `handoff_4d`（appearance/emotion_voice/blocking_gaze/space_prop）。"
        if brief.get("mode") == "append_act"
        else "请狠做人物与空间减法（1-2主角+1对手、1-2独立单空间），若为对标改编请严格落实创作者勾选的「留骨架」与「换血肉」。"
    )
    return (
        "你是 AI 剧情短片总编剧兼制片策划。请先输出【结构化故事蓝图与节拍大纲】JSON（仅输出合法 JSON，不写解释前缀，不调用工具）。\n"
        + playbook + "\n" + bible + "\n"
        + append_rule + "\n"
        + f"输出 JSON 结构：\n{schema_hint}\n"
        + "输入资料：\n" + json.dumps(payload, ensure_ascii=False)
    )


def _build_script_prompt(
    project: dict[str, Any],
    platform: dict[str, Any],
    brief: dict[str, Any],
    outline: dict[str, Any] | None,
    breakdown: dict[str, Any] | None,
    current_script: str,
    scope: str,
    feedback: str,
) -> str:
    template = _read_guide(TEMPLATE_PATH)
    playbook = _read_guide(PLAYBOOK_PATH)
    is_append = brief.get("mode") == "append_act"
    if scope != "full" and not is_append and _has_meaningful_body(current_script):
        span = _extract_section_span(current_script, scope)
        target_slice = "".join(current_script.splitlines(keepends=True)[span[0]:span[1]]) if span else ""
        payload = {
            "片名": project.get("title", ""),
            "修改范围": scope,
            "创作者定向修改意见": feedback,
            "待修改章节原文": target_slice,
            "完整剧本只读上下文": current_script,
            "故事蓝图": outline,
        }
        return (
            "你是 AI 剧情短片编剧。现在执行【局部定向改稿】：只输出修改后的目标章节 Markdown 原文（保留该章节标题层级），"
            "严禁输出其它未指定章节，严禁包裹代码围栏，不生成分镜/生图提示词。\n"
            + json.dumps(payload, ensure_ascii=False)
        )

    if is_append:
        act_id = brief.get("target_act", "02")
        payload = {
            "片名": project.get("title", ""),
            "追加目标幕": act_id,
            "创作简报": brief,
            "新幕故事蓝图": outline,
            "已锁定前幕剧本只读参考": current_script,
            "补充要求": feedback,
        }
        return (
            f"你是 AI 剧情短片编剧。现在执行【锁本后滚动追加第 {act_id} 幕】：\n"
            f"只输出要追加到 `01_script_pack.md` 末尾的新增章节 Markdown（不要重复输出已锁定前幕）：\n"
            f"1. 若有新增人物/空间/道具，先简列增量设定（沿用前幕已有 ID）；\n"
            f"2. 必填「跨幕 4 维交接卡」表格（1.妆容与生理余韵 / 2.情绪与声线弧 / 3.站坐位与视线朝向 / 4.空间与道具状态 S0/S1）；\n"
            f"3. 写齐 `### 第 {act_id} 幕：[幕名]` 的黄金 3 秒钩子、动作化分段节拍、≥30% 视觉潜台词、精炼口语台词与结尾。\n"
            "不包裹代码围栏，不写分镜提示词。\n"
            + json.dumps(payload, ensure_ascii=False)
        )

    payload = {
        "片名": project.get("title", ""),
        "目标平台": platform.get("name", project.get("platform", "")),
        "画幅": platform.get("aspect_ratio", ""),
        "创作简报": brief,
        "已确认的故事蓝图": outline,
        "对标拆解摘要": {
            "core_diagnosis": breakdown.get("core_diagnosis"),
            "beats": breakdown.get("beats"),
        } if breakdown else None,
        "当前已有剧本": current_script if _has_meaningful_body(current_script) else "",
        "创作者补充要求": feedback,
    }
    return (
        "你是 AI 剧情短片总编剧。请严格按照下面《拍摄定稿剧本包模板》全 6 章结构，把已确认的故事蓝图展开为直接可拍的中文 Markdown 剧本。\n"
        "硬性要求：\n"
        "1. 第 1 章必须明确写出「- **全片固定风格句（逐字复用，严禁同义改写）**：`...`」和「- **纯灰底资产风格句（不含环境光/夜景词，仅供角色与道具灰底卡）**：`...`」两句确切中文；\n"
        "2. 第 2 章必须包含 `ACT-` 人物声线表、`SPC-` 独立单空间拓扑与 `PRP-` 核心道具 `S0/S1` 表；\n"
        "3. 第 3 章必须写明黄金 3 秒双钩、动作化节拍、≥30% 视觉潜台词（砍掉复述画面的废话台词）与清晰结尾；\n"
        "4. 若为对标改编模式，必须填齐第 4 章《参考视频改编对照简表》；\n"
        "5. 只输出纯 Markdown 原文，不包裹代码围栏，不写分镜、生图或视频提示词，不声明已锁本。\n"
        + template + "\n" + playbook + "\n输入资料：\n" + json.dumps(payload, ensure_ascii=False)
    )


def _unfence(text: str) -> str:
    raw = (text or "").strip()
    m = re.fullmatch(r"```(?:markdown|md)?\s*\n(.*)\n```", raw, re.S | re.I)
    return m.group(1).strip() if m else raw


def _run_worker(
    root: Path,
    slug: str,
    job: dict[str, Any],
    cli: Path,
    prompt: str,
    lease,
    *,
    scope: str = "full",
    mode: str = "original",
    target_act: str = "01",
    base_script: str = "",
) -> None:
    with lease:
        try:
            with _model_slot(root.parent), tempfile.TemporaryDirectory(prefix="darkroom-workshop-") as tmp:
                model = read_chat_model(cli, job["thread"])
                raw = generate_text(cli, model, prompt, Path(tmp)).strip()
            if job["kind"] == "outline":
                parsed = parse_json_payload(raw)
                if not parsed:
                    raise ManifestError("模型未返回有效的结构化故事蓝图 JSON，请重试。")
                outline = _normalize_outline(parsed)
                job.update(status="ready", message=f"故事蓝图已生成（{model}），请审阅或微调后生成拍摄剧本。", model=model)
                result_outline = outline
                result_script = None
            else:
                cleaned = _unfence(raw)
                if not cleaned or len(cleaned.encode("utf-8")) > MAX_TEXT:
                    raise ManifestError("模型未返回有效剧本正文，请重试。")
                if mode == "append_act":
                    full_candidate = base_script.rstrip() + "\n\n---\n\n" + cleaned + "\n"
                elif scope != "full" and _has_meaningful_body(base_script):
                    full_candidate = _splice_section(base_script, scope, cleaned)
                else:
                    full_candidate = cleaned + "\n"
                qa = validate_script_pack(
                    full_candidate,
                    mode=mode,
                    target_act=target_act,
                    locked_prefix=base_script if mode == "append_act" else "",
                )
                if not qa["ok"]:
                    missing = "；".join(item["message"] for item in qa["p0"])
                    raise ManifestError(f"候选剧本未通过制片必检：{missing}")
                job.update(
                    status="ready",
                    message=f"候选剧本已生成（{model}），已通过 P0 必检，可查看差异并采纳。",
                    content=full_candidate,
                    model=model,
                    scope=scope,
                )
                result_outline = None
                result_script = (full_candidate, qa)
        except Exception as exc:
            message = str(exc) if isinstance(exc, ManifestError) else "这次剧本工坊生成未完成，请重试。"
            job.update(status="failed", message=message)
            result_outline = None
            result_script = None

        with MANIFEST_LOCK:
            if not root.is_dir():
                return
            manifest = load_manifest(slug, root.parent)
            script_text = _read_script(root)
            state = _read_state(root, manifest, script_text)
            if (state.get("active_job") or {}).get("job_id") != job["job_id"]:
                return
            if _bound_thread(root.parent) != job["thread"]:
                job.update(status="failed", message="绑定的聊天已变更，请重新生成。")
                job.pop("content", None)
            else:
                if result_outline is not None:
                    state["outline"] = result_outline
                    state["step"] = 2
                if result_script is not None:
                    cand_text, qa = result_script
                    state["step"] = 3
                    _record_version(
                        root,
                        state,
                        cand_text,
                        source=f"ai:{job.get('model', '')}",
                        scope=scope,
                        summary=f"候选稿（{scope}）",
                        qa=qa,
                    )
            state["active_job"] = job
            _save_state(root, state)


def save_outline_direct(slug: str, raw_outline: dict[str, Any], *, projects_root: Path | None = None) -> dict[str, Any]:
    """Save or update Step 2 structured outline (from Darkroom UI or Antigravity/Agent CLI)."""
    root = project_dir(slug, projects_root)
    normalized = _normalize_outline(raw_outline)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        script_text = _read_script(root)
        state = _read_state(root, manifest, script_text)
        state["outline"] = normalized
        if state["step"] < 2:
            state["step"] = 2
        if (state.get("active_job") or {}).get("kind") == "outline":
            state["active_job"] = {"status": "idle", "message": "故事蓝图已保存。"}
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
    """Validate, snapshot, and publish a script draft (for Antigravity/Agent CLI or manual snapshot)."""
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
            mode=mode,
            target_act=target_act or "02",
            locked_prefix=current if mode == "append_act" else "",
        )
        if not qa["ok"]:
            missing = "；".join(item["message"] for item in qa["p0"])
            raise ManifestError(f"剧本未通过制片必检：{missing}")
        ver = _record_version(root, state, candidate, source="agent", scope=scope, summary=summary, qa=qa)
        state["step"] = 3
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
                if candidate:
                    qa = validate_script_pack(candidate, mode="append_act" if locked else state["brief"]["mode"],
                                              target_act=state["brief"]["target_act"], locked_prefix=script_text if locked else "")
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
            step = int(payload.get("step") or 1)
            state["step"] = max(1, min(3, step))
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, script_text)

        if action == "save_brief":
            state["brief"] = _normalize_brief(payload.get("brief") or {}, script_locked=locked, nxt_act=nxt)
            if payload.get("step"):
                state["step"] = max(1, min(3, int(payload["step"])))
            if payload.get("disable_replica") is True:
                _leave_replica(root, state)
                state["free_reference"] = str(payload.get("reference") or "")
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
            brief["premise"] = str(chosen.get("premise") or chosen.get("title") or brief.get("premise") or "")
            brief["keep_items"] = list(chosen.get("keep") or blueprint.get("keep_skeleton") or [])
            brief["swap_items"] = {
                "theme": " / ".join(chosen.get("swap") or blueprint.get("swap_dimensions") or []),
                "characters": "",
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
            state["outline"] = _normalize_outline(payload.get("outline") or {})
            state["step"] = 2
            _save_state(root, state)
            return _present_workshop(root, slug, manifest, state, script_text)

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
            qa = validate_script_pack(content, mode=state["brief"]["mode"], target_act=state["brief"]["target_act"])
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
                raise ManifestError("当前剧本已被手动修改，请以最新剧本重新生成或手动合并。")
            candidate = str(job.get("content") or "")
            qa = validate_script_pack(
                candidate,
                mode=state["brief"].get("mode", "original"),
                target_act=state["brief"].get("target_act", "01"),
                locked_prefix=script_text if locked and state["brief"].get("mode") == "append_act" else "",
            )
            if not qa["ok"]:
                raise ManifestError("候选稿未通过 P0 必检：" + "；".join(item["message"] for item in qa["p0"]))
            if _has_meaningful_body(script_text):
                _record_version(root, state, script_text, source="backup", summary="采纳前自动备份")
            _write_script(root, candidate)
            _record_version(root, state, candidate, source="accepted", scope=str(job.get("scope") or "full"), summary="已采纳定稿", qa=qa)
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
                state["outline"] = _normalize_outline(payload["outline"])
            brief = state["brief"]
            feedback = str(payload.get("feedback") or "").strip()[:3000]
            scope = str(payload.get("scope") or "full").strip()
            if action == "revise_script" and locked and brief.get("mode") != "append_act":
                raise ManifestError("剧本已锁本，已锁前幕受保护；请使用「追加新幕」模式编写后续分幕。")
            if action == "generate_outline" and not brief.get("premise") and not brief.get("reference_file") and not feedback:
                raise ManifestError("请先填写故事点子/改编前提，或关联已拆解的对标原片。")
            if action == "revise_script" and not feedback:
                raise ManifestError("请先填写具体的局部修改意见。")

            thread, cli = _bound_thread(root.parent), _codex_cli()
            if not thread or not cli:
                _save_state(root, state)
                presented = _present_workshop(root, slug, manifest, state, script_text)
                presented["needs_agent_handoff"] = True
                presented["message"] = "当前未绑定本机 Codex，已保存简报/蓝图；请点击「复制给对话 Agent（反重力等）」即可由当前对话模型接力完成。"
                return presented

            lease = _lease(root)
            if lease is None:
                return _present_workshop(root, slug, manifest, state, script_text)
            try:
                breakdown = None
                if brief.get("reference_file"):
                    breakdown, _ = load_breakdown(root, brief["reference_file"])
                platform = load_platforms().get(manifest["project"].get("platform"), {})
                if action == "generate_outline":
                    prompt = _build_outline_prompt(
                        manifest["project"],
                        platform,
                        brief,
                        breakdown,
                        state.get("outline"),
                        script_text,
                        manifest.get("entities") or {},
                        feedback,
                    )
                    kind = "outline"
                    msg = "正在用绑定模型构思结构化故事蓝图与节拍大纲…"
                else:
                    prompt = _build_script_prompt(
                        manifest["project"],
                        platform,
                        brief,
                        state.get("outline"),
                        breakdown,
                        script_text,
                        scope if action == "revise_script" else "full",
                        feedback,
                    )
                    kind = "script"
                    msg = "正在按制片模板生成完整拍摄剧本…" if action == "generate_script" else f"正在按定向范围（{scope}）精修剧本…"

                job = {
                    "job_id": str(uuid.uuid4()),
                    "kind": kind,
                    "status": "running",
                    "message": msg,
                    "thread": thread,
                    "base_digest": _digest(script_text),
                    "scope": scope if action == "revise_script" else "full",
                }
                state["active_job"] = job
                _save_state(root, state)
                WORKERS.submit(
                    _run_worker,
                    root,
                    slug,
                    job.copy(),
                    cli,
                    prompt,
                    lease,
                    scope=job["scope"],
                    mode=brief.get("mode", "original"),
                    target_act=brief.get("target_act", "01"),
                    base_script=script_text,
                )
                lease = None
                return _present_workshop(root, slug, manifest, state, script_text)
            finally:
                if lease is not None:
                    lease.close()

        raise ManifestError("不支持的剧本工坊操作。")
