"""Reference Replica 2.0: AI-authored, director-grade pure-text film replication (no mechanical template stitching)."""
from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path
from typing import Any

from .codex_analysis import generate_text, read_chat_model
from .manifest import (
    MANIFEST_LOCK,
    ManifestError,
    atomic_write_json,
    load_manifest,
    project_dir,
    sandbox_path,
    utcnow,
)
from .reference_analysis import WORKERS, _bound_thread, _codex_cli, _model_slot, _try_lock
from .reference_breakdown import load_breakdown
from .registry import load_platforms
from .script_workshop import (
    PLAYBOOK_PATH,
    TEMPLATE_PATH,
    VISUAL_BIBLE_PATH,
    _digest,
    _read_guide,
    _read_script,
    _read_state,
    _record_version,
    _save_state,
    _unfence,
    validate_script_pack,
)


SCHEMA_VERSION = "2.0"
REPLICA_FILE = "reference_replica.json"
PROFILES = ("faithful", "reskin")
DIALOGUE_POLICIES = ("keep", "rewrite_same_beat", "silent")


def _clean_text(value: Any, limit: int = 1200) -> str:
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


def _build_reference_shots(breakdown: dict[str, Any]) -> list[dict[str, Any]]:
    shots = breakdown.get("shots") or []
    mapped: list[dict[str, Any]] = []
    for idx, shot in enumerate(shots, start=1):
        if not isinstance(shot, dict):
            continue
        ref_sid = str(shot.get("shot_id") or f"S{idx:02d}").strip()
        start = round(float(shot.get("start_sec") or 0.0), 2)
        end = round(float(shot.get("end_sec") or start), 2)
        dur = round(float(shot.get("duration_sec") or max(0.0, end - start)), 2)
        mapped.append({
            "order": idx,
            "ref_shot_id": ref_sid,
            "start_sec": start,
            "end_sec": end,
            "duration_sec": dur,
            "frame_file": _clean_text(shot.get("frame_file"), 260),
            "shot_size": _clean_text(shot.get("shot_size"), 60) or "中景",
            "camera_angle_move": _clean_text(shot.get("camera_angle_move"), 120) or "固定机位",
            "planned_camera_move": _map_camera_move_token(str(shot.get("camera_angle_move") or "")),
            "visual_action": _clean_text(shot.get("visual_action"), 400),
            "dialogue_or_caption": _clean_text(shot.get("dialogue_or_caption"), 300),
            "narrative_role": _clean_text(shot.get("narrative_role"), 200),
        })
    return mapped


def _sanitize_breakdown_for_prompt(breakdown: dict[str, Any]) -> dict[str, Any]:
    """Return text-only breakdown intelligence for LLM authoring (ZERO reference image paths)."""
    clean_shots = [
        {
            "shot_id": s.get("shot_id"),
            "start_sec": s.get("start_sec"),
            "end_sec": s.get("end_sec"),
            "duration_sec": s.get("duration_sec"),
            "shot_size": s.get("shot_size"),
            "camera_angle_move": s.get("camera_angle_move"),
            "visual_action": s.get("visual_action"),
            "dialogue_or_caption": s.get("dialogue_or_caption"),
            "narrative_role": s.get("narrative_role"),
        }
        for s in (breakdown.get("shots") or [])
        if isinstance(s, dict)
    ]
    return {
        "core_diagnosis": breakdown.get("core_diagnosis") or {},
        "beats": breakdown.get("beats") or [],
        "visual_dna_and_subtraction": breakdown.get("visual_dna_and_subtraction") or {},
        "shots": clean_shots,
    }


def build_replica_author_prompt(
    project: dict[str, Any],
    platform: dict[str, Any],
    breakdown: dict[str, Any],
    replica: dict[str, Any],
    current_script: str = "",
) -> str:
    """Build a director-grade screenplay prompt that digests the reference organically instead of stitching rows."""
    template = _read_guide(TEMPLATE_PATH)
    playbook = _read_guide(PLAYBOOK_PATH)
    bible = _read_guide(VISUAL_BIBLE_PATH)

    profile = replica.get("profile", "faithful")
    overrides = replica.get("overrides") or {}
    note = replica.get("note") or ""
    profile_rule = (
        "【原味高保真复刻】吃透原片的人物气质、核心关系、场景空间、光影质感、招牌镜头、情绪递进与台词节奏，写出一部真正有血有肉、可实拍的中文复刻剧本。"
        if profile == "faithful"
        else "【换壳复刻】保留原片最抓人的核心场面、镜头语言、视觉反差与情绪转折节奏，按创作者指定的画风、人物、空间或道具外壳有机重写，让新设定与原片节拍严丝合缝。"
    )
    dialogue_rules = DIALOGUE_RULES[overrides.get("dialogue_policy", "keep")]

    payload = {
        "片名": project.get("title", ""),
        "目标平台": platform.get("name", project.get("platform", "")),
        "画幅": platform.get("aspect_ratio", ""),
        "复刻档位": profile,
        "创作者复刻与微调说明": note,
        "换壳覆写配置": overrides,
        "原片拆解完整情报（纯文本）": _sanitize_breakdown_for_prompt(breakdown),
        "已有剧本草稿（如在精修）": current_script if current_script.strip() else "",
    }
    return (
        "你是院线级 AI 短片总编剧兼复刻导演。请真正吃透下面原片拆解情报，撰写一部有血有肉、电影感饱满的拍摄定稿剧本（`01_script_pack.md`）。\n"
        + profile_rule + "\n"
        + "核心写作铁律（严禁机械填表/生硬照抄碎切点）：\n"
        + "1. **绝不机械照搬 30 个碎切流水账**：不要写「核心角色1」「起始物理状态」这类占位空话！请依据原片视觉细节把每个角色写活（具体年龄、穿着质地、克制微动作、生活化声线锚），把独立单空间写出真实折角/门窗/实用光源/纵深，把核心道具写出真实的物理变化轴（S0 → S1）；\n"
        + "2. **懂 AI 制片规律地复刻节奏**：不要把原片 1 秒闪切或误检碎切生硬摊成几十个孤立镜头；按场次与情绪节拍把零碎正反打/反应切**有机归并为精干、连贯、适合 Seedance 多镜头连拍与首尾帧驱动的拍摄段落**，同时精准保留原片的黄金 3 秒双钩、招牌构图画面与关键反转秒位；\n"
        + f"3. **台词与表演**：{dialogue_rules}\n"
        + "4. **纯文本复刻护栏**：绝不依赖或提及引用原片画面/视频帧，不写原片水印、字幕区或 UI 元词，全靠本剧洁净人物/空间底座与精准视觉描写实现神形兼备；\n"
        + "5. **严格遵循下方全 6 章拍摄剧本模板**：必须含确切的「全片固定风格句：」与「纯灰底资产风格句：」（灰底句严禁出现夜景/环境光词）、人物 `ACT-` 表、空间 `SPC-` 拓扑、道具 `PRP-` 表、动作化分段拍摄剧本，以及第 4 章《原片复刻对照简表》（清晰对照每个核心节拍继承的原片时间区间/招牌镜头与本片拍摄归并策略）；\n"
        + "6. 只输出纯 Markdown 原文，不包裹代码围栏，不生成生图/视频提示词，不声明已锁本。\n\n"
        + template + "\n" + playbook + "\n" + bible + "\n"
        + "输入资料：\n" + json.dumps(payload, ensure_ascii=False)
    )


DIALOGUE_RULES = {
    "keep": "保留原片台词的原意与停顿。有逐字稿时可参照原话，缺少逐字稿时依据画面动作与可读字幕写自然的对白。",
    "rewrite_same_beat": "保持原片情绪转折的时机，按新人物和场景重写对白，保留 ≥30% 视觉潜台词。",
    "silent": "全片无人物对白，用动作、眼神、道具变化与实景音效传达情绪。",
}


def build_agent_replica_handoff(slug: str, project_title: str, replica: dict[str, Any]) -> str:
    profile_cn = "原味高保真复刻" if replica.get("profile") == "faithful" else "换壳复刻"
    overrides = replica.get("overrides") or {}
    note = (replica.get("note") or "").strip()
    lines = [
        f"请帮剧目《{project_title}》（{slug}）以【{profile_cn}】模式，吃透对标原片拆解后撰写一部有血有肉的复刻剧本（绝不机械拼模板或生硬照抄碎切点）：",
        f"1. 请先后台运行 `python3 studio.py replica-status {slug}` 读取复刻要求与原片拆解文件路径（`{replica.get('source_file', '')}`）；",
        "2. 完整阅读 `reference/breakdown/` 下的拉片报告与逐镜细节，写出真实饱满的人物（具体外貌衣着与声线锚）、独立单空间拓扑、道具 `S0/S1` 与充满潜台词的动作化分段剧本；",
        "3. 将原片零碎快切按场次和情绪节拍**有机归并**为适合 AI 出图与 Seedance 连拍的精干可拍结构（保留原片招牌构图、黄金 3 秒钩子与情绪节奏），在第 4 章列出《原片复刻对照简表》；",
        "4. 严格遵守【纯文本复刻护栏】：绝不把原片真实帧喂给生图或视频模型，仅在暗房做并排视觉对照；",
    ]
    if note:
        lines.append(f"5. 创作者本轮复刻微调要求：{note}")
    ov_parts = [f"{k}={v}" for k, v in overrides.items() if v and k != "dialogue_policy"]
    if ov_parts:
        lines.append(f"   换壳设定：{'；'.join(ov_parts)}")
    lines.append("   新剧本的对白要求：" + DIALOGUE_RULES.get(overrides.get("dialogue_policy"), DIALOGUE_RULES["keep"]))
    lines.append(
        "6. 按 `skills/visual-storyboard-director/references/script-pack-template.md` 全 6 章写完后，后台执行 `python3 studio.py save-script-draft "
        f"{slug} --file <剧本MD>` 跑完 P0 体检并推送到暗房 Step 3 供我审阅锁本。"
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
    """Return a sanitized, pure-text-only replica benchmark for downstream LLM authoring (ZERO image paths)."""
    path = sandbox_path(root, REPLICA_FILE)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("enabled"):
        return None
    clean_shots = [
        {
            "order": item.get("order"),
            "ref_shot_id": item.get("ref_shot_id"),
            "start_sec": item.get("start_sec"),
            "end_sec": item.get("end_sec"),
            "duration_sec": item.get("duration_sec"),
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
        "organic_grouping": True,
        "profile": data.get("profile", "faithful"),
        "note": data.get("note", ""),
        "overrides": data.get("overrides") or {},
        "reference_shot_count": len(clean_shots),
        "reference_shots": clean_shots,
    }


def disable_replica(root: Path) -> None:
    """Called under MANIFEST_LOCK together with the workshop route change."""
    path = sandbox_path(root, REPLICA_FILE)
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("enabled"):
            data.update(enabled=False, updated_at=utcnow())
            atomic_write_json(path, data)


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


def _save_replica_config(
    slug: str,
    reference_file: str,
    *,
    profile: str = "faithful",
    note: str = "",
    overrides: dict[str, Any] | None = None,
    projects_root: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    if profile not in PROFILES:
        raise ManifestError("复刻档位仅支持 faithful（原味高保真复刻）或 reskin（换壳复刻）。")
    root = project_dir(slug, projects_root)
    manifest = load_manifest(slug, projects_root)
    if manifest["project"].get("script_locked"):
        raise ManifestError("剧本已锁本；如需新建复刻剧目请返回大厅新建，或先在锁本前切换复刻模式。")
    breakdown, _ = load_breakdown(root, reference_file)
    if breakdown is None:
        raise ManifestError("请先完成这部原片的 2.0 结构化拉片拆解，再启动原片复刻。")
    shot_map = _build_reference_shots(breakdown)
    if not shot_map:
        raise ManifestError("当前拆解报告缺少逐镜拉片表（shots），请先补齐或重新拆解。")
    replica = {
        "schema_version": SCHEMA_VERSION,
        "enabled": True,
        "pure_text_only": True,
        "organic_grouping": True,
        "source_file": reference_file,
        "profile": profile,
        "note": _clean_text(note, 1500),
        "overrides": _normalize_overrides(overrides),
        "shot_map": shot_map,
        "updated_at": utcnow(),
    }
    atomic_write_json(sandbox_path(root, REPLICA_FILE), replica)
    replica["handoff_prompt"] = build_agent_replica_handoff(slug, manifest["project"].get("title", slug), replica)
    return manifest, breakdown, replica


def create_replica(
    slug: str,
    reference_file: str,
    *,
    profile: str = "faithful",
    note: str = "",
    overrides: dict[str, Any] | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Persist the director's replica intent & reference shot index without dumping robotic template text."""
    with MANIFEST_LOCK:
        _, breakdown, replica = _save_replica_config(
            slug,
            reference_file,
            profile=profile,
            note=note,
            overrides=overrides,
            projects_root=projects_root,
        )
    return {
        "status": "configured",
        "replica": replica,
        "breakdown_summary": {
            "one_liner": (breakdown.get("core_diagnosis") or {}).get("one_liner", ""),
            "beat_count": len(breakdown.get("beats") or []),
            "shot_count": len(replica["shot_map"]),
        },
        "handoff_prompt": replica["handoff_prompt"],
        "message": "复刻要求已保存，可以交给 AI 助手起草剧本。",
    }


def _author_worker(
    root: Path,
    slug: str,
    job: dict[str, Any],
    cli: Path,
    prompt: str,
    lease,
    profile: str,
) -> None:
    with lease:
        try:
            with _model_slot(root.parent), tempfile.TemporaryDirectory(prefix="darkroom-replica-") as tmp:
                model = read_chat_model(cli, job["thread"])
                raw = generate_text(cli, model, prompt, Path(tmp)).strip()
            cleaned = _unfence(raw)
            if not cleaned:
                raise ManifestError("模型未返回复刻剧本正文，请重试。")
            candidate = cleaned + "\n"
            qa = validate_script_pack(candidate, mode="adaptation", target_act="01")
            if not qa["ok"]:
                raise ManifestError("复刻剧本未通过 P0 必检：" + "；".join(i["message"] for i in qa["p0"]))
            label = "原味复刻" if profile == "faithful" else "换壳复刻"
            job.update(
                status="ready",
                message=f"AI 已吃透原片写出{label}剧本（{model}），已通过 P0 必检，请在 Step 3 审阅差异并采纳。",
                content=candidate,
                model=model,
                scope="full",
            )
            result = (candidate, qa, label)
        except Exception as exc:
            msg = str(exc) if isinstance(exc, ManifestError) else "AI 撰写复刻剧本未完成，请重试。"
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
                cand_text, qa, label = result
                state["step"] = 3
                _record_version(
                    root,
                    state,
                    cand_text,
                    source=f"replica-ai:{job.get('model', '')}",
                    scope="full",
                    summary=f"AI {label}剧本",
                    qa=qa,
                )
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

    if action == "disable":
        with MANIFEST_LOCK:
            manifest = load_manifest(slug, projects_root)
            disable_replica(root)
            state = _read_state(root, manifest, _read_script(root))
            if (state.get("active_job") or {}).get("source") == "replica":
                state["active_job"] = None
                _save_state(root, state)
        return {"status": "disabled", "replica": get_replica(slug, projects_root), "message": "已退出原片复刻模式，恢复自由共创。"}

    if action == "save_config":
        return create_replica(
            slug,
            str(payload.get("reference") or "").strip(),
            profile=str(payload.get("profile") or "faithful").strip(),
            note=str(payload.get("note") or ""),
            overrides=payload.get("overrides") if isinstance(payload.get("overrides"), dict) else {},
            projects_root=projects_root,
        )

    if action in {"generate", "create", "polish"}:
        with MANIFEST_LOCK:
            existing = get_replica(slug, projects_root)
            ref_file = str(payload.get("reference") or (existing or {}).get("source_file") or "").strip()
            profile = str(payload.get("profile") or (existing or {}).get("profile") or "faithful").strip()
            note = str(payload.get("note") if "note" in payload else (payload.get("feedback") or (existing or {}).get("note") or ""))
            overrides = payload.get("overrides") if isinstance(payload.get("overrides"), dict) else (existing or {}).get("overrides")
            lease_dir = sandbox_path(root.parent, ".script-workshop-locks")
            lease_dir.mkdir(exist_ok=True)
            lease = _try_lock(sandbox_path(lease_dir, root.name + ".lock"), create=True)
            if lease is None:
                return {"status": "running", "replica": existing, "message": "剧本工坊正在撰写中，请稍候。"}
            try:
                thread, cli = _bound_thread(root.parent), _codex_cli()
                manifest, breakdown, replica = _save_replica_config(
                    slug,
                    ref_file,
                    profile=profile,
                    note=note,
                    overrides=overrides,
                    projects_root=projects_root,
                )
                current = _read_script(root)
                state = _read_state(root, manifest, current)
                state["brief"]["mode"] = "original"
                state["brief"]["reference_file"] = ref_file
                state["step"] = 3

                if not thread or not cli:
                    _save_state(root, state)
                    return {
                        "status": "handoff",
                        "needs_agent_handoff": True,
                        "replica": replica,
                        "handoff_prompt": replica["handoff_prompt"],
                        "message": "复刻要求已保存。复制指令，贴给当前对话里的 AI 助手，剧本写好后会自动同步。",
                    }
                platform = load_platforms(registry_root).get(manifest["project"].get("platform"), {})
                prompt = build_replica_author_prompt(
                    manifest["project"],
                    platform,
                    breakdown,
                    replica,
                    current_script=current if action == "polish" else "",
                )
                job = {
                    "job_id": str(uuid.uuid4()),
                    "kind": "script",
                    "source": "replica",
                    "status": "running",
                    "message": "AI 正在吃透原片画面、人物与节奏，撰写有血有肉的复刻剧本…",
                    "thread": thread,
                    "base_digest": _digest(current),
                    "scope": "full",
                }
                state["active_job"] = job
                _save_state(root, state)
                WORKERS.submit(_author_worker, root, slug, job.copy(), cli, prompt, lease, profile)
                lease = None
                return {"status": "running", "replica": replica, "job_id": job["job_id"], "message": job["message"]}
            finally:
                if lease is not None:
                    lease.close()

    raise ManifestError("不支持的原片复刻操作。")
