"""Reference Replica 1.0: pure-text 1:1 shot-for-shot replication (faithful & reskin) with Darkroom comparison."""
from __future__ import annotations

import json
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

from .codex_analysis import generate_text, read_chat_model
from .manifest import (
    MANIFEST_LOCK,
    ManifestError,
    atomic_write_json,
    extract_fixed_style_sentence,
    load_manifest,
    project_dir,
    sandbox_path,
    save_manifest,
    utcnow,
)
from .reference_analysis import WORKERS, _bound_thread, _codex_cli, _model_slot, _try_lock
from .reference_breakdown import load_breakdown
from .registry import load_platforms
from .script_workshop import (
    TEMPLATE_PATH,
    _digest,
    _read_guide,
    _read_script,
    _read_state,
    _record_version,
    _save_state,
    _unfence,
    _write_script,
    save_script_draft_direct,
    validate_script_pack,
)


SCHEMA_VERSION = "1.0"
REPLICA_FILE = "reference_replica.json"
PROFILES = ("faithful", "reskin")
DIALOGUE_POLICIES = ("keep", "rewrite_same_beat", "silent")

_AMBIENT_LIGHT_RE = re.compile(
    r"(?:夜景|雨夜|路灯|霓虹|台灯|吊灯|暖钨丝灯|冷青暗部|暗部[^，。；]*|窗外[^，。；]*|顶灯|逆光|夕阳|黄昏|灯光[^，。；]*)"
)


def _clean_text(value: Any, limit: int = 500) -> str:
    return str(value or "").strip()[:limit]


def _map_camera_move_token(raw: str) -> str:
    text = (raw or "").lower()
    if any(k in text for k in ("移焦", "rack", "变焦")):
        return "rack-focus"
    if any(k in text for k in ("环绕", "arc", "绕")):
        return "arc"
    if any(k in text for k in ("升降", "crane", "俯冲", "拉升")):
        return "crane"
    if any(k in text for k in ("手持", "handheld", "晃")):
        return "handheld"
    if any(k in text for k in ("跟拍", "follow", "追踪", "跟镜")):
        return "follow"
    if any(k in text for k in ("横移", "侧移", "track", "平移")):
        return "track"
    if any(k in text for k in ("摇", "pan", "tilt", "扫")):
        return "pan"
    if any(k in text for k in ("拉", "后撤", "dolly-out", "拉远")):
        return "dolly-out"
    if any(k in text for k in ("推", "前推", "dolly-in", "逼近")):
        return "dolly-in"
    return "locked"


def _seedance_duration(raw_sec: float) -> int:
    val = round(float(raw_sec or 4.0))
    return max(4, min(15, val))


def _derive_style_sentences(breakdown: dict[str, Any], profile: str, overrides: dict[str, str]) -> tuple[str, str]:
    dna = breakdown.get("visual_dna_and_subtraction") or {}
    style_override = overrides.get("style_override", "").strip()
    if profile == "reskin" and style_override:
        fixed = style_override.rstrip("。.") + "。"
        stripped = _AMBIENT_LIGHT_RE.sub("", style_override).strip("，、；。 ")
        asset = (stripped if len(stripped) >= 6 else "写实细腻材质，中性均匀平光自然色彩") + "，纯中性灰底展示。"
        return fixed, asset

    lighting = _clean_text(dna.get("lighting_and_color"), 120).rstrip("。.")
    texture = _clean_text(dna.get("composition_and_texture"), 120).rstrip("。.")
    parts = [p for p in ("真人实拍写实电影照片质感", texture, lighting) if p]
    fixed = "，".join(parts) + "。"
    clean_tex = _AMBIENT_LIGHT_RE.sub("", texture).strip("，、；。 ")
    asset_parts = [p for p in ("真人实拍写实照片质感", clean_tex or "35mm 彩色负片细颗粒", "低饱和自然肤色") if p]
    asset = "，".join(asset_parts) + "。"
    return fixed, asset


def _normalize_overrides(raw: dict[str, Any] | None) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    policy = str(src.get("dialogue_policy") or "keep").strip()
    if policy not in DIALOGUE_POLICIES:
        policy = "keep"
    return {
        "style_override": _clean_text(src.get("style_override"), 300),
        "actor_swap": _clean_text(src.get("actor_swap"), 400),
        "space_swap": _clean_text(src.get("space_swap"), 300),
        "prop_swap": _clean_text(src.get("prop_swap"), 300),
        "dialogue_policy": policy,
    }


def _build_shot_map(breakdown: dict[str, Any], act: str = "01") -> list[dict[str, Any]]:
    shots = breakdown.get("shots") or []
    mapped: list[dict[str, Any]] = []
    for idx, shot in enumerate(shots, start=1):
        if not isinstance(shot, dict):
            continue
        ref_sid = str(shot.get("shot_id") or f"S{idx:02d}").strip()
        target_sid = f"ACT{act}-{ref_sid}"
        start = round(float(shot.get("start_sec") or 0.0), 2)
        end = round(float(shot.get("end_sec") or start), 2)
        dur = round(float(shot.get("duration_sec") or max(0.0, end - start)), 2)
        clip_dur = _seedance_duration(dur)
        trim_note = (
            f"原片 {start:.2f}s–{end:.2f}s（实际 {dur:.2f}s < 4s，视频按 {clip_dur}s 生成后在剪映精确裁至 {dur:.2f}s）"
            if dur < 4.0
            else f"原片 {start:.2f}s–{end:.2f}s（对齐 {dur:.2f}s，视频生成 {clip_dur}s）"
        )
        mapped.append({
            "order": idx,
            "ref_shot_id": ref_sid,
            "target_shot_id": target_sid,
            "start_sec": start,
            "end_sec": end,
            "duration_sec": dur,
            "recommended_video_sec": clip_dur,
            "trim_note": trim_note,
            "frame_file": _clean_text(shot.get("frame_file"), 260),
            "shot_size": _clean_text(shot.get("shot_size"), 60) or "中景",
            "camera_angle_move": _clean_text(shot.get("camera_angle_move"), 120) or "固定机位",
            "planned_camera_move": _map_camera_move_token(str(shot.get("camera_angle_move") or "")),
            "visual_action": _clean_text(shot.get("visual_action"), 400),
            "dialogue_or_caption": _clean_text(shot.get("dialogue_or_caption"), 300),
            "narrative_role": _clean_text(shot.get("narrative_role"), 200),
        })
    return mapped


def _esc_cell(text: Any) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ").strip() or "—"


def compile_replica_script(
    project: dict[str, Any],
    platform: dict[str, Any],
    breakdown: dict[str, Any],
    replica: dict[str, Any],
) -> str:
    """Deterministically compile a P0-compliant 1:1 replication 01_script_pack.md from Breakdown 2.0."""
    profile = replica["profile"]
    overrides = replica["overrides"]
    shot_map = replica["shot_map"]
    core = breakdown.get("core_diagnosis") or {}
    beats = breakdown.get("beats") or []
    dna = breakdown.get("visual_dna_and_subtraction") or {}
    stats = dna.get("editing_stats") or {}

    fixed_style, asset_style = _derive_style_sentences(breakdown, profile, overrides)
    profile_cn = "1:1 高保真复刻" if profile == "faithful" else "换壳同镜 1:1 复刻"
    total_sec = stats.get("duration_sec") or round(sum(s["duration_sec"] for s in shot_map), 1) or 45

    actor_swap = overrides.get("actor_swap") or "按原片主体人物气质与年龄段 1:1 洁净重建（无原片水印与一次性特效妆）"
    space_swap = overrides.get("space_swap") or "按原片核心场景折角、门窗关系与物理光源 1:1 洁净重建独立单空间"
    prop_swap = overrides.get("prop_swap") or "原片关键连戏道具（按首尾状态变化拆 S0/S1）"

    dialogue_policy = overrides.get("dialogue_policy", "keep")
    policy_label = {
        "keep": "保留原片台词/字幕节奏与含义",
        "rewrite_same_beat": "保持原片秒位与情绪节拍，按新外壳改写口语台词",
        "silent": "取消对白，纯靠动作、眼神与实景音效复刻节奏",
    }[dialogue_policy]

    # Build clean actor rows (split by 、/,/+/; when user supplies multiple swapped roles).
    raw_actors = [p.strip() for p in re.split(r"[、,，+/；;\n]+", overrides.get("actor_swap", "")) if p.strip()]
    if not raw_actors:
        actor_cnt = max(1, min(3, int(dna.get("original_actor_count") or 1)))
        raw_actors = [f"核心角色{i}" for i in range(1, actor_cnt + 1)]
    actor_rows = [
        f"| `ACT-{idx:02d}` | {_esc_cell(name[:24])} | {_esc_cell(name if profile == 'reskin' else actor_swap)} | 贴合原片节奏与情绪停顿 | |"
        for idx, name in enumerate(raw_actors[:3], start=1)
    ]

    lines = [
        f"# 《{project.get('title') or '未命名'}》原片复刻拍摄定稿剧本包（`01_script_pack.md`）",
        "",
        f"> 复刻契约：`{profile_cn}` · 对标原片：`{replica['source_file']}` · 纯文本复刻护栏（严禁将原片帧直接输入生图/视频模型，仅在暗房做并排视觉对照）。",
        "",
        "## 1. 定调卡",
        f"- **一句话故事核（Logline）**：{core.get('one_liner') or '按对标原片逐镜结构 1:1 复刻。'}",
        f"- **目标平台与画幅**：`{project.get('platform') or 'douyin-9x16'}`（{platform.get('aspect_ratio') or '9:16'}）",
        f"- **单集预计时长与情绪基调**：约 {total_sec} 秒 / {core.get('emotion_arc') or '延续原片情绪推进弧'}",
        f"- **复刻档位与台词策略**：{profile_cn} · {policy_label}",
        f"- **全片固定风格句（逐字复用，严禁同义改写）**：`{fixed_style}`",
        f"- **纯灰底资产风格句（不含环境光/夜景词，仅供角色与道具灰底卡）**：`{asset_style}`",
        f"- **参考情绪板与反 AI 糖水味约束**：光影遵循「{dna.get('lighting_and_color') or '实景自然物理光源'}」，质感遵循「{dna.get('composition_and_texture') or '胶片实拍颗粒、生活化自然肌理'}」，严禁出现原片字幕或水印。",
        "",
        "## 2. 人物、声线、独立单空间与核心道具预备单",
        "### 人物与声线锚（基准角色卡只锁洁净中性骨相与常态，不焊死单集雨湿/伤痕/换装）",
        "| 实体 ID | 角色名 | 常态基准气质与生活化服化（色相避让） | 固定声线锚点（音色/语速/停顿） | 参考干声路径 |",
        "| :--- | :--- | :--- | :--- | :--- |",
        *actor_rows,
        "",
        "### 独立单空间拓扑（仅导演层自洽，不直接抄进提示词）",
        f"- **空间 ID (`SPC-01`)**：{space_swap}。保持原片 180° 视线主轴与前景/中景/后景纵深层次，先过 16:9 3/4 全清晰母板。",
        "",
        "### 核心连戏道具与状态轴",
        "| 道具 ID | 名称 | 状态 `S0`（起始态） | 状态 `S1`（变化态） |",
        "| :--- | :--- | :--- | :--- |",
        f"| `PRP-01` | {_esc_cell(prop_swap[:40])} | 开场起始物理状态 | 反转/收束变化态 |",
        "",
        "## 3. 分段拍摄剧本（1:1 逐镜复刻锁表）",
        f"> 本章按原片真实切镜（共 {len(shot_map)} 镜）严格锁定镜头顺序、景别、运镜与时间节拍；下游分镜（`shots`）与动态编导（`video`）须 1:1 对应 `ACT01-S01..S{len(shot_map):02d}`。",
        "",
        "### 第 01 幕：原片 1:1 复刻全幕",
        f"- **黄金 3 秒钩子（视觉 + 听觉）**：{core.get('hook_3s') or (shot_map[0]['visual_action'] if shot_map else '按原片首镜节奏起势')}",
    ]

    for idx, beat in enumerate(beats, start=1):
        shot_span = "、".join(beat.get("shot_ids") or [])
        lines.append(
            f"- **节拍 {idx}（{beat.get('phase') or '推进'}｜{beat.get('time_range') or shot_span}）**："
            f"{beat.get('function') or ''}（节奏：{beat.get('pacing_note') or '严格按原片切点'}）"
        )
    if core.get("ending_hook"):
        lines.append(f"- **结尾收束**：{core['ending_hook']}")

    lines.extend([
        "",
        "#### 逐镜复刻指令清单（动作化 + 运镜 + 台词）",
    ])
    for item in shot_map:
        dlg = item["dialogue_or_caption"]
        if dialogue_policy == "silent":
            dlg = "无台词（纯动作与实景音效）"
        elif dialogue_policy == "rewrite_same_beat" and dlg and not dlg.startswith("[画面无"):
            dlg = f"按原节拍改写：{dlg}"
        lines.append(
            f"- **`{item['target_shot_id']}`（原片 {item['ref_shot_id']}｜{item['start_sec']:.2f}s–{item['end_sec']:.2f}s，{item['duration_sec']:.2f}s）**："
            f"【{item['shot_size']} / {item['camera_angle_move']} (`{item['planned_camera_move']}`)】"
            f"{item['visual_action'] or '按原片构图执行'}｜台词/字幕：{dlg}｜作用：{item['narrative_role'] or '承接节奏'}"
        )

    lines.extend([
        "",
        "## 4. 原片复刻映射锁表（下游分镜与剪辑裁切基准）",
        "| 原片镜号 | 本片目标镜号 | 原片秒位与时长 | 景别与运镜锁 | 画面构图与动作复刻要点 | 台词/声景策略 | 视频生成与裁切基准 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ])
    for item in shot_map:
        action_note = item["visual_action"]
        if profile == "reskin" and (overrides.get("actor_swap") or overrides.get("space_swap")):
            action_note = f"[同构图换壳] {action_note}"
        lines.append(
            f"| `{item['ref_shot_id']}` | `{item['target_shot_id']}` | "
            f"`{item['start_sec']:.2f}s–{item['end_sec']:.2f}s` ({item['duration_sec']:.2f}s) | "
            f"{_esc_cell(item['shot_size'])} / {_esc_cell(item['camera_angle_move'])} (`{item['planned_camera_move']}`) | "
            f"{_esc_cell(action_note)} | {_esc_cell(item['dialogue_or_caption'])} | "
            f"{_esc_cell(item['trim_note'])} |"
        )

    lines.extend([
        "",
        "## 6. 锁本确认",
        "- [ ] 创作者已核对 1:1 逐镜复刻表、两句风格句及换壳设定（如有），确认锁本进入阶段 0 底座定调与纯文本复刻制作。",
        "",
    ])
    return "\n".join(lines)


def build_agent_replica_handoff(slug: str, project_title: str, replica: dict[str, Any]) -> str:
    profile_cn = "1:1 高保真复刻" if replica.get("profile") == "faithful" else "换壳同镜 1:1 复刻"
    overrides = replica.get("overrides") or {}
    lines = [
        f"请帮剧目《{project_title}》（{slug}）基于已锁定的【{profile_cn}】契约（`reference_replica.json`，共 {len(replica.get('shot_map') or [])} 镜）精修复刻剧本与后续制作：",
        f"1. 请先运行 `python3 studio.py replica-status {slug}` 读取 1:1 镜头映射锁表（`S01..Snn` 的时长、景别、运镜、构图与动作）；",
        "2. 严格遵守【纯文本复刻护栏】：绝不将原片真实帧喂给生图或视频模型，仅把构图、站位、景别、光影与运镜精准转写为提示词，用本剧洁净底座保持一致性；",
    ]
    if replica.get("profile") == "reskin":
        ov_parts = [f"{k}={v}" for k, v in overrides.items() if v]
        if ov_parts:
            lines.append("3. 严格落实以下换壳覆写：" + "；".join(ov_parts) + "；")
    lines.append(
        "4. 精修完善角色外貌基准、独立单空间拓扑与动作化台词后，后台运行 `python3 studio.py save-script-draft` 提交候选稿（须保留完整逐镜 1:1 映射与两句风格句），暗房将自动刷新供比对锁本。"
    )
    return "\n".join(lines)


def get_replica(slug: str, projects_root: Path | None = None) -> dict[str, Any] | None:
    root = project_dir(slug, projects_root)
    path = sandbox_path(root, REPLICA_FILE)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    manifest = load_manifest(slug, projects_root)
    data["handoff_prompt"] = build_agent_replica_handoff(slug, manifest["project"].get("title", slug), data)
    return data


def replica_prompt_context(root: Path) -> dict[str, Any] | None:
    """Return a sanitized, pure-text-only replica contract for downstream LLM authoring (ZERO image paths)."""
    path = sandbox_path(root, REPLICA_FILE)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("enabled"):
        return None
    # Explicitly omit frame_file and source_file binary paths to guarantee pure-text replication!
    clean_shots = [
        {
            "order": item.get("order"),
            "ref_shot_id": item.get("ref_shot_id"),
            "target_shot_id": item.get("target_shot_id"),
            "start_sec": item.get("start_sec"),
            "end_sec": item.get("end_sec"),
            "duration_sec": item.get("duration_sec"),
            "recommended_video_sec": item.get("recommended_video_sec"),
            "trim_note": item.get("trim_note"),
            "shot_size": item.get("shot_size"),
            "camera_angle_move": item.get("camera_angle_move"),
            "planned_camera_move": item.get("planned_camera_move"),
            "visual_action": item.get("visual_action"),
            "dialogue_or_caption": item.get("dialogue_or_caption"),
            "narrative_role": item.get("narrative_role"),
        }
        for item in (data.get("shot_map") or [])
        if isinstance(item, dict)
    ]
    return {
        "enabled": True,
        "pure_text_only": True,
        "profile": data.get("profile", "faithful"),
        "overrides": data.get("overrides") or {},
        "shot_count": len(clean_shots),
        "shot_map": clean_shots,
    }


def cleanup_replica_for_source(root: Path, relative_video: str) -> None:
    path = sandbox_path(root, REPLICA_FILE)
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict) and data.get("source_file") == relative_video:
        path.unlink(missing_ok=True)


def create_replica(
    slug: str,
    reference_file: str,
    *,
    profile: str = "faithful",
    overrides: dict[str, Any] | None = None,
    accept: bool = True,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Create/update reference_replica.json and deterministically compile a P0-valid 1:1 replica screenplay."""
    if profile not in PROFILES:
        raise ManifestError("复刻档位仅支持 faithful（高保真复刻）或 reskin（换壳同镜复刻）。")
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        if manifest["project"].get("script_locked"):
            raise ManifestError("剧本已锁本；如需新建复刻剧目请返回大厅新建，或先在锁本前切换复刻模式。")
        breakdown, _ = load_breakdown(root, reference_file)
        if breakdown is None:
            raise ManifestError("请先完成这部原片的 2.0 结构化拉片拆解，再启动原片复刻。")
        shot_map = _build_shot_map(breakdown, act="01")
        if not shot_map:
            raise ManifestError("当前拆解报告缺少逐镜拉片表（shots），请先补齐或重新拆解。")
        norm_overrides = _normalize_overrides(overrides)
        replica = {
            "schema_version": SCHEMA_VERSION,
            "enabled": True,
            "pure_text_only": True,
            "source_file": reference_file,
            "profile": profile,
            "overrides": norm_overrides,
            "shot_map": shot_map,
            "updated_at": utcnow(),
        }
        platform = load_platforms(registry_root).get(manifest["project"].get("platform"), {})
        compiled_script = compile_replica_script(manifest["project"], platform, breakdown, replica)
        atomic_write_json(sandbox_path(root, REPLICA_FILE), replica)

    summary = f"原片复刻一键直出（{'高保真' if profile == 'faithful' else '换壳同镜'} · {len(shot_map)}镜）"
    workshop = save_script_draft_direct(
        slug,
        compiled_script,
        summary=summary,
        scope="full",
        accept=accept,
        projects_root=projects_root,
    )
    return {
        "status": "ready",
        "replica": get_replica(slug, projects_root),
        "workshop": workshop,
        "message": f"已按原片 {len(shot_map)} 镜生成 1:1 复刻剧本（纯文本复刻护栏已启用），请审阅或直接锁本。",
    }


def _polish_worker(root: Path, slug: str, job: dict[str, Any], cli: Path, prompt: str, lease, base_script: str) -> None:
    with lease:
        try:
            with _model_slot(root.parent), tempfile.TemporaryDirectory(prefix="darkroom-replica-") as tmp:
                model = read_chat_model(cli, job["thread"])
                raw = generate_text(cli, model, prompt, Path(tmp)).strip()
            cleaned = _unfence(raw)
            if not cleaned:
                raise ManifestError("模型未返回精修复刻剧本正文，请重试。")
            candidate = cleaned + "\n"
            qa = validate_script_pack(candidate, mode="original", target_act="01")
            if not qa["ok"]:
                raise ManifestError("精修复刻剧本未通过 P0 必检：" + "；".join(i["message"] for i in qa["p0"]))
            job.update(
                status="ready",
                message=f"AI 已精修 1:1 复刻剧本（{model}），请查看逐行差异并采纳。",
                content=candidate,
                model=model,
                scope="full",
            )
            result = (candidate, qa)
        except Exception as exc:
            msg = str(exc) if isinstance(exc, ManifestError) else "复刻剧本 AI 精修未完成，请重试。"
            job.update(status="failed", message=msg)
            result = None

        with MANIFEST_LOCK:
            if not root.is_dir():
                return
            manifest = load_manifest(slug, root.parent)
            script_text = _read_script(root)
            state = _read_state(root, manifest, script_text)
            if (state.get("active_job") or {}).get("job_id") != job["job_id"]:
                return
            if _bound_thread(root.parent) != job["thread"]:
                job.update(status="failed", message="绑定的聊天已变更，请重新提交。")
                job.pop("content", None)
            elif result is not None:
                cand_text, qa = result
                state["step"] = 3
                _record_version(root, state, cand_text, source=f"replica-ai:{job.get('model', '')}", scope="full", summary="原片复刻 AI 精修", qa=qa)
            state["active_job"] = job
            _save_state(root, state)


def replica_action(payload: dict[str, Any], projects_root: Path | None = None, registry_root: Path | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ManifestError("原片复刻请求无效。")
    slug = payload.get("project")
    action = payload.get("action")
    if not isinstance(slug, str) or not slug.strip():
        raise ManifestError("请选择剧目。")
    root = project_dir(slug, projects_root)

    if action == "create":
        return create_replica(
            slug,
            str(payload.get("reference") or "").strip(),
            profile=str(payload.get("profile") or "faithful").strip(),
            overrides=payload.get("overrides") if isinstance(payload.get("overrides"), dict) else {},
            accept=bool(payload.get("accept", True)),
            projects_root=projects_root,
            registry_root=registry_root,
        )

    if action == "disable":
        with MANIFEST_LOCK:
            load_manifest(slug, projects_root)
            path = sandbox_path(root, REPLICA_FILE)
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                data["enabled"] = False
                data["updated_at"] = utcnow()
                atomic_write_json(path, data)
        return {"status": "disabled", "replica": get_replica(slug, projects_root), "message": "已关闭原片复刻锁定，恢复常规自由创作。"}

    if action == "polish":
        with MANIFEST_LOCK:
            manifest = load_manifest(slug, projects_root)
            if manifest["project"].get("script_locked"):
                raise ManifestError("剧本已锁本，不可覆盖修改。")
            replica = get_replica(slug, projects_root)
            if not replica or not replica.get("enabled"):
                raise ManifestError("请先生成原片复刻契约。")
            current = _read_script(root)
            state = _read_state(root, manifest, current)
            thread, cli = _bound_thread(root.parent), _codex_cli()
            if not thread or not cli:
                return {
                    "status": "handoff",
                    "needs_agent_handoff": True,
                    "replica": replica,
                    "handoff_prompt": replica["handoff_prompt"],
                    "message": "当前未绑定本机 Codex，已准备好接力指令，可一键复制给反重力或当前对话 Agent 精修。",
                }
            lease_dir = sandbox_path(root.parent, ".script-workshop-locks")
            lease_dir.mkdir(exist_ok=True)
            lease = _try_lock(sandbox_path(lease_dir, root.name + ".lock"), create=True)
            if lease is None:
                return {"status": "running", "replica": replica, "message": "剧本工坊正在运行任务，请稍候。"}
            try:
                template = _read_guide(TEMPLATE_PATH)
                feedback = _clean_text(payload.get("feedback"), 2000)
                ctx = replica_prompt_context(root)
                prompt = (
                    "你是 AI 剧情短片总编剧。现在对【原片 1:1 复刻剧本】做电影级细节精修。\n"
                    "铁律：\n"
                    "1. 严格保留 `reference_replica.shot_map` 中每一镜（`ACT01-S01..Snn`）的顺序、秒位时长、景别与机位运镜，不可合并删镜或打乱节奏；\n"
                    "2. 严格遵守纯文本复刻护栏：用精准 2D 画面构图、人物朝向、动作与物理光影描写还原镜头，绝不引用原片画面或写入字幕/水印元词；\n"
                    "3. 保留完整全 6 章结构及确切的「全片固定风格句：」「纯灰底资产风格句：」，重点把第 2 章洁净人物外貌/声线、单空间拓扑、道具 S0/S1 与第 3 章表演动作写得更具电影感；\n"
                    "4. 只输出纯 Markdown 原文，不包裹代码围栏。\n"
                    + template
                    + "\n输入资料：\n"
                    + json.dumps({
                        "片名": manifest["project"].get("title", ""),
                        "复刻契约": ctx,
                        "当前复刻初稿": current,
                        "创作者精修要求": feedback,
                    }, ensure_ascii=False)
                )
                job = {
                    "job_id": str(uuid.uuid4()),
                    "kind": "script",
                    "status": "running",
                    "message": "正在用绑定模型精修 1:1 复刻剧本…",
                    "thread": thread,
                    "base_digest": _digest(current),
                    "scope": "full",
                }
                state["active_job"] = job
                state["step"] = 3
                _save_state(root, state)
                WORKERS.submit(_polish_worker, root, slug, job.copy(), cli, prompt, lease, current)
                lease = None
                return {"status": "running", "replica": replica, "job_id": job["job_id"], "message": job["message"]}
            finally:
                if lease is not None:
                    lease.close()

    raise ManifestError("不支持的原片复刻操作。")
