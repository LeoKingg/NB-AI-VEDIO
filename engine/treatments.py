"""Show, Don't Ask director treatment proposals and selection engine."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .project_state import load_manifest, save_manifest
from .registry import RegistryError, load_treatment_archetypes
from .storage import MANIFEST_LOCK, ManifestError, utcnow, validate_unit_id


def _normalize_jianying_music(raw: Any, archetype: dict[str, Any] | None) -> dict[str, Any]:
    base = dict((archetype or {}).get("jianying_music") or {})
    if isinstance(raw, dict):
        if isinstance(raw.get("search_keywords_cn"), list):
            base["search_keywords_cn"] = [str(x).strip() for x in raw["search_keywords_cn"] if str(x).strip()]
        for key in ("mood_cn", "instruments_cn", "spotting_rule_cn"):
            if raw.get(key):
                base[key] = str(raw[key]).strip()
    return base


def save_treatment_proposals(
    slug: str,
    proposals_raw: list[dict[str, Any]] | dict[str, Any],
    *,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Validate and persist 2-3 contrasting director visual/audio treatment proposals."""
    items = proposals_raw.get("proposals") if isinstance(proposals_raw, dict) else proposals_raw
    if not isinstance(items, list) or not (2 <= len(items) <= 4):
        raise ManifestError("请提供 2–4 套不同导演视听提案用于盲选（proposals 数组）")

    archetypes = load_treatment_archetypes(registry_root)
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for idx, raw in enumerate(items, 1):
        if not isinstance(raw, dict):
            raise ManifestError(f"第 {idx} 套视听提案格式无效")
        pid = str(raw.get("id") or f"T{idx}").strip()
        if not pid or pid in seen_ids:
            raise ManifestError(f"视听提案 ID 重复或为空：{pid!r}")
        seen_ids.add(pid)

        arch_id = str(raw.get("archetype_id") or "").strip()
        arch = archetypes.get(arch_id) if arch_id else None
        if arch_id and arch is None:
            raise RegistryError(f"Unknown treatment archetype_id: {arch_id}")

        title = str(raw.get("title") or (arch.get("label_cn") if arch else "")).strip()
        feeling_summary = str(raw.get("feeling_summary") or (arch.get("feeling_pitch") if arch else "")).strip()
        style_sentence = str(
            raw.get("style_sentence")
            or raw.get("base_imaging_zh")
            or (arch.get("base_imaging_zh") if arch else "")
            or (arch.get("style_template_zh") if arch else "")
        ).strip()
        style_sentence_en = str(
            raw.get("style_sentence_en")
            or raw.get("base_imaging_en")
            or (arch.get("base_imaging_en") if arch else "")
            or (arch.get("style_template_en") if arch else "")
        ).strip()
        scene_mood_zh = str(raw.get("scene_mood_zh") or (arch.get("scene_mood_zh") if arch else "")).strip()
        scene_mood_en = str(raw.get("scene_mood_en") or (arch.get("scene_mood_en") if arch else "")).strip()
        camp = str(raw.get("camp") or (arch.get("camp") if arch else "realistic")).strip()
        grey_card_light_rule_cn = str(
            raw.get("grey_card_light_rule_cn") or (arch.get("grey_card_light_rule_cn") if arch else "")
        ).strip()
        camera_plan = str(raw.get("camera_plan_summary") or (arch.get("lens_arc") if arch else "")).strip()
        sample_uid = str(raw.get("sample_unit_id") or f"TREAT-{pid}-SAMPLE").strip()
        validate_unit_id(sample_uid)

        if not title or not feeling_summary or not style_sentence:
            raise ManifestError(f"视听提案 {pid} 缺少标题、大白话感觉描述或底层成像风格句")

        normalized.append(
            {
                "id": pid,
                "archetype_id": arch_id or "custom",
                "camp": camp,
                "title": title,
                "feeling_summary": feeling_summary,
                "style_sentence": style_sentence,
                "style_sentence_en": style_sentence_en,
                "base_imaging_zh": style_sentence,
                "base_imaging_en": style_sentence_en,
                "scene_mood_zh": scene_mood_zh,
                "scene_mood_en": scene_mood_en,
                "grey_card_light_rule_cn": grey_card_light_rule_cn,
                "camera_plan_summary": camera_plan,
                "hero_quota_ratio": float(raw.get("hero_quota_ratio") or (arch.get("hero_quota_ratio") if arch else 0.25)),
                "sample_unit_id": sample_uid,
                "jianying_music": _normalize_jianying_music(raw.get("jianying_music"), arch),
            }
        )

    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        prev = data.get("treatments") or {}
        selected = prev.get("selected_id")
        if selected not in seen_ids:
            selected = None
        data["treatments"] = {
            "proposals": normalized,
            "selected_id": selected,
            "mix_note": str(prev.get("mix_note") or ""),
            "confirmed_at": prev.get("confirmed_at") if selected else None,
        }
        # Ensure each proposal's sample unit exists in manifest as a hero-layer preview slot if absent.
        proj_cfg = data.get("project") or {}
        default_img_model = str(proj_cfg.get("default_image_model") or "nano-banana-2.1")
        platform_id = str(proj_cfg.get("platform") or "").lower()
        default_ratio = "9:16" if "9x16" in platform_id else ("21:9" if "239x1" in platform_id else "16:9")
        for prop in normalized:
            suid = prop["sample_unit_id"]
            if suid not in data["units"]:
                data["units"][suid] = {
                    "id": suid,
                    "layer": "hero",
                    "kind": "image",
                    "act": "00",
                    "title": f"样片方案 {prop['id']}｜{prop['title']}",
                    "model": default_img_model,
                    "aspect_ratio": default_ratio,
                    "refs": [],
                    "depends_on": [],
                    "aux_inputs": [],
                    "prompt": prop["style_sentence_en"] or prop["style_sentence"],
                    "prompt_cn": prop["style_sentence"],
                    "versions": [],
                    "approved_version": None,
                    "review_status": "pending",
                    "review_note": "",
                    "fallback_route": None,
                    "lint_status": "UNRUN",
                    "dirty": False,
                }
        save_manifest(slug, data, projects_root)
        return data["treatments"]


def select_treatment(
    slug: str,
    selected_id: str,
    *,
    mix_note: str = "",
    promote_to_hero: bool = False,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Record creator blind-pick or mix preference and lock the project style/music palette (never auto-forges HERO)."""
    del promote_to_hero  # Disabled in Batch 1 (G2-01): blind treatment choice must never auto-approve HERO-LOOKDEV.
    sid = str(selected_id or "").strip()
    if not sid:
        raise ManifestError("请选择一套导演视听样片方案")

    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        treatments = data.get("treatments") or {}
        proposals = treatments.get("proposals") or []
        chosen = next((p for p in proposals if p.get("id") == sid), None)
        if chosen is None:
            raise ManifestError(f"未找到视听提案：{sid}")

        now = utcnow()
        clean_mix = str(mix_note or "").strip()
        treatments["selected_id"] = sid
        treatments["mix_note"] = clean_mix
        treatments["needs_mix_sample"] = bool(clean_mix)
        treatments["confirmed_at"] = now
        data["treatments"] = treatments

        proj = data.setdefault("project", {})
        style_zh = str(chosen.get("style_sentence") or "").strip()
        style_en = str(chosen.get("style_sentence_en") or "").strip()
        proj["fixed_style_sentence"] = style_zh
        existing_layers = proj.get("style_layers") if isinstance(proj.get("style_layers"), dict) else {}
        proj["style_layers"] = {
            "base_imaging_zh": style_zh,
            "base_imaging_en": style_en,
            "scene_moods": dict(existing_layers.get("scene_moods") or {}),
        }
        proj["director_palette"] = {
            "proposal_id": sid,
            "archetype_id": chosen.get("archetype_id"),
            "title": chosen.get("title"),
            "camera_plan_summary": chosen.get("camera_plan_summary"),
            "hero_quota_ratio": chosen.get("hero_quota_ratio", 0.25),
            "mix_note": clean_mix,
        }
        if chosen.get("jianying_music"):
            proj["jianying_music"] = dict(chosen["jianying_music"])

        save_manifest(slug, data, projects_root)
        return {
            "status": "selected",
            "treatments": treatments,
            "project": proj,
        }


def request_treatment_rematch(
    slug: str,
    mix_note: str,
    *,
    base_id: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Record a creator blend/mix request and open a round-2 blended treatment confirmation loop (G2-01)."""
    clean_mix = str(mix_note or "").strip()
    if not clean_mix:
        raise ManifestError("请先填写混搭意见（例如：保留 T1 的冷峻构图，叠加 T2 的暖调肤色）")
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        treatments = data.setdefault("treatments", {})
        proposals = treatments.get("proposals") or []
        if not proposals:
            raise ManifestError("当前尚无可供混搭的视听提案")
        clean_base = str(base_id or treatments.get("selected_id") or proposals[0].get("id") or "T1").strip()
        round_num = int(treatments.get("round") or 1) + 1
        now = utcnow()
        treatments["mix_note"] = clean_mix
        treatments["rematch_requested"] = True
        treatments["rematch_base_id"] = clean_base
        treatments["needs_mix_sample"] = True
        treatments["round"] = round_num
        treatments["rematch_requested_at"] = now
        title = str((data.get("project") or {}).get("title") or slug)
        handoff_prompt = (
            f"请协助《{title}》生成第 {round_num} 轮混搭视听样片（基准方案 {clean_base}）：\n"
            f"创作者混搭意见：{clean_mix}\n"
            f"要求：沿用剧目画幅与本片核心故事场景，融合上述意见生成 1 组混搭样片并入账到 TREAT-MIX-SAMPLE（或更新提案后让我在暗房二次盲选确认）。"
        )
        treatments["rematch_handoff_prompt"] = handoff_prompt
        save_manifest(slug, data, projects_root)
        return {
            "status": "rematch_requested",
            "round": round_num,
            "mix_note": clean_mix,
            "rematch_base_id": clean_base,
            "handoff_prompt": handoff_prompt,
            "treatments": treatments,
        }
