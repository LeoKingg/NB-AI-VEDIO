"""Compact, role-scoped stage brief generator (<4k tokens) to replace loading 259 KB of rules per session."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .linter import active_observations_for_models
from .project_state import build_project_macros, load_manifest, normalize_act_id, phase4_by_act
from .registry import load_models
from .storage import ManifestError, project_dir

VALID_ROLES = {"director", "motion", "gatekeeper"}


def build_stage_brief(
    slug: str,
    role: str = "director",
    *,
    act: str | None = None,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Assemble a concise, self-contained role brief from manifest SSOT and active registry/OBS entries."""
    clean_role = str(role or "director").strip().lower()
    if clean_role not in VALID_ROLES:
        raise ManifestError(f"Unsupported brief role: {role!r} (expected director, motion, or gatekeeper)")

    manifest = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    proj = manifest.get("project") or {}
    models = load_models(registry_root)
    img_model = str(proj.get("default_image_model") or "nano-banana-3")
    vid_model = str(proj.get("default_video_model") or "seedance-2.5")
    used_models = {img_model} if clean_role == "director" else ({vid_model} if clean_role == "motion" else {img_model, vid_model})
    active_obs = active_observations_for_models(used_models, include_generic=True)

    norm_act = normalize_act_id(act) if act else None
    units = manifest.get("units") or {}
    scoped_units = [
        u for u in units.values()
        if norm_act is None or normalize_act_id(u.get("act")) == norm_act or u.get("layer") in {"entity", "hero"}
    ]
    approved_cnt = sum(1 for u in scoped_units if u.get("review_status") == "approved" and not u.get("dirty"))
    pending_ids = [u["id"] for u in scoped_units if u.get("review_status") != "approved" or u.get("dirty")]

    treatments = manifest.get("treatments") or {}
    palette = proj.get("director_palette") or {}
    music = proj.get("jianying_music") or {}
    style_layers = proj.get("style_layers") if isinstance(proj.get("style_layers"), dict) else {}
    base_zh = str(style_layers.get("base_imaging_zh") or proj.get("fixed_style_sentence") or "").strip()
    base_en = str(style_layers.get("base_imaging_en") or "").strip()
    scene_moods = style_layers.get("scene_moods") if isinstance(style_layers.get("scene_moods"), dict) else {}
    project_macros = build_project_macros(manifest)

    remote_index: dict[str, dict[str, Any]] = {}
    for uid, u in units.items():
        vers = u.get("versions") or []
        approved_ver = u.get("approved_version")
        target_rec = next((v for v in vers if v.get("version") == approved_ver), vers[-1] if vers else None)
        if target_rec and isinstance(target_rec.get("remote"), dict) and target_rec["remote"]:
            remote_index[uid] = {"version": target_rec.get("version"), **target_rec["remote"]}

    lines: list[str] = [
        f"# 阶段简报｜《{proj.get('title', slug)}》（`{slug}`）｜角色：`{clean_role}`" + (f"｜幕：`{norm_act}`" if norm_act else ""),
        "",
        "## 1. 锁定规格与美学基线",
        f"- **画幅 / 模型 / 双轨**：`{proj.get('platform')}` · 生图 `{img_model}` · 视频 `{vid_model}` · 预算轨 `{proj.get('budget_track', 'free_preview')}` · 体裁轨 `{proj.get('genre_track', 'boutique_short')}` · 风格模式 `{proj.get('style_mode', 'realistic')}` · 锁本 `{'YES' if proj.get('script_locked') else 'NO'}`",
        f"- **第 1 层底层成像锁（中文）**：`{base_zh or '(未锁本)'}`",
    ]
    if base_en:
        lines.append(f"- **第 1 层底层成像锁（英文）**：`{base_en}`")
    if scene_moods:
        mood_str = "；".join(f"{k}: {v}" for k, v in list(scene_moods.items())[:4])
        lines.append(f"- **第 2 层场次氛围词**：{mood_str}")
    if project_macros:
        lines.append(f"- **项目级共享宏（跨文件自动注入）**：`{', '.join(sorted(project_macros.keys()))}`")
    if palette:
        lines.append(
            f"- **已选视听提案**：`{palette.get('proposal_id')}`（{palette.get('title', '')}）｜镜头弧线：{palette.get('camera_plan_summary', '')}｜高潮配额：`{int(float(palette.get('hero_quota_ratio', 0.25)) * 100)}%`"
        )
        if palette.get("mix_note"):
            lines.append(f"- **创作者混搭批注**：{palette['mix_note']}")
    elif treatments.get("proposals"):
        lines.append(f"- **视听提案**：已有 {len(treatments['proposals'])} 套待盲选")

    if music:
        kws = "、".join(music.get("search_keywords_cn") or [])
        lines.append(f"- **剪映会员配乐锚**：关键词 `{kws}`｜{music.get('spotting_rule_cn', '')}")

    lines.extend(["", "## 2. 活跃模型红线 & L1 观察命中"])
    for mid in sorted(used_models):
        card = models.get(mid)
        if not card:
            continue
        caps = card.get("capabilities") or {}
        lines.append(
            f"- **`{mid}`**：languages={caps.get('languages')} max_refs={caps.get('max_refs')} dur=[{caps.get('duration_min', '-')},{caps.get('duration_max', '-')}]"
        )
    if active_obs:
        for obs in active_obs[:8]:
            sol = str(obs.get("solution") or "").strip()
            if len(sol) > 140:
                sol = sol[:137].rstrip() + "..."
            sol_part = f" ｜ 候选解法：{sol}" if sol else ""
            lines.append(f"- `{obs['id']}` ({obs['status']}): {obs['title']}{sol_part}")
    else:
        lines.append("- （无命中活跃 OBS）")

    entities = manifest.get("entities") or {}
    lines.extend(["", "## 3. 实体底座与声线索引"])
    for group in ("actors", "spaces", "props"):
        bucket = entities.get(group) or {}
        if not bucket:
            continue
        summary_items = []
        for eid, ent in list(bucket.items())[:12]:
            extra = ent.get("ref_audio_path") or ent.get("master_asset") or ent.get("anchor_asset") or ""
            parts: list[str] = []
            if extra:
                parts.append(str(extra))
            if group == "actors":
                vp = ent.get("voice_profile") if isinstance(ent.get("voice_profile"), dict) else {}
                tone = str(ent.get("tone_notes") or vp.get("tone_notes") or "").strip()
                if tone:
                    if len(tone) > 48:
                        tone = tone[:45].rstrip() + "..."
                    parts.append(f"声线:{tone}")
            tier = str(ent.get("tier") or "A").upper()
            tier_tag = f"[{tier}级]" if tier == "A" else "[B级免底座]"
            detail = "｜".join(parts)
            summary_items.append(f"{eid}{tier_tag}({ent.get('name', '')}{':' + detail if detail else ''})")
        lines.append(f"- **{group}**：" + "；".join(summary_items))

    by_act = phase4_by_act(manifest, project_root=root)
    lines.extend([
        "",
        "## 4. 进度与云端复用 ID",
        f"- **静态单元**：已定稿 `{approved_cnt}/{len(scoped_units)}`｜待处理：`{', '.join(pending_ids[:15]) or '无'}`",
        f"- **各幕 Stage 4 解锁**：`{by_act}`",
        f"- **已缓存云端 ID 单元数**：`{len(remote_index)}`（Runner 将按 sha256/unit 自动复用，无需手抄）",
    ])
    role_guardrails = {
        "director": "先核对上述活跃 OBS 与仓库已过审先例，严禁临场自创未经验证工艺；`nano-banana-3` 默认 `high` 档思考，跨景重拍必用 Mode 1 重构动词，原位编辑必在末尾附 Keep Clause（`Change nothing else.`），涂鸦改图必用双图法并写 `Remove all drawn marks`。",
        "motion": "`m2v` 多人物戏严禁挂载空景空间底板直出，必须遵循 `OBS-011` 挂「带人物物理站位的 `layer: shot` 组合首帧 + 单人定妆照」，并逐镜标明秒数、`tone_notes` 声线与未发言闭嘴锁。",
        "gatekeeper": "盲审必核空景底板误用、`tone_notes`、未发言闭嘴锁、多态道具防污染与仓库过审先例一致度。",
    }
    lines.extend(["", "## 5. 本工位前置硬护栏", f"- {role_guardrails[clean_role]}"])
    brief_md = "\n".join(lines)
    return {
        "slug": slug,
        "role": clean_role,
        "act": norm_act,
        "char_count": len(brief_md),
        "brief_md": brief_md,
        "active_observations": active_obs,
        "remote_index": remote_index,
        "phase4_by_act": by_act,
        "project_macros": project_macros,
    }
