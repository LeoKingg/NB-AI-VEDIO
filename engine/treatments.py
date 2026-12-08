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
        style_sentence = str(raw.get("style_sentence") or (arch.get("style_template_zh") if arch else "")).strip()
        camera_plan = str(raw.get("camera_plan_summary") or (arch.get("lens_arc") if arch else "")).strip()
        sample_uid = str(raw.get("sample_unit_id") or f"TREAT-{pid}-SAMPLE").strip()
        validate_unit_id(sample_uid)

        if not title or not feeling_summary or not style_sentence:
            raise ManifestError(f"视听提案 {pid} 缺少标题、大白话感觉描述或固定风格句")

        normalized.append(
            {
                "id": pid,
                "archetype_id": arch_id or "custom",
                "title": title,
                "feeling_summary": feeling_summary,
                "style_sentence": style_sentence,
                "style_sentence_en": str(raw.get("style_sentence_en") or (arch.get("style_template_en") if arch else "")).strip(),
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
        default_img_model = str(data.get("project", {}).get("default_image_model") or "nano-banana-2.1")
        default_ratio = "16:9"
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
    promote_to_hero: bool = True,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Record creator blind-pick or mix preference and lock the project style/music palette."""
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
        treatments["selected_id"] = sid
        treatments["mix_note"] = str(mix_note or "").strip()
        treatments["confirmed_at"] = now
        data["treatments"] = treatments

        proj = data.setdefault("project", {})
        proj["fixed_style_sentence"] = str(chosen.get("style_sentence") or "").strip()
        proj["director_palette"] = {
            "proposal_id": sid,
            "archetype_id": chosen.get("archetype_id"),
            "title": chosen.get("title"),
            "camera_plan_summary": chosen.get("camera_plan_summary"),
            "hero_quota_ratio": chosen.get("hero_quota_ratio", 0.25),
            "mix_note": treatments["mix_note"],
        }
        if chosen.get("jianying_music"):
            proj["jianying_music"] = dict(chosen["jianying_music"])

        # Promote sample unit approval metadata to HERO-LOOKDEV if sample already has an image and HERO-LOOKDEV is empty.
        sample_unit = data.get("units", {}).get(str(chosen.get("sample_unit_id") or ""))
        if promote_to_hero and sample_unit and sample_unit.get("versions"):
            latest_ver = sample_unit["versions"][-1]["version"]
            if sample_unit.get("review_status") != "approved":
                sample_unit["review_status"] = "approved"
                sample_unit["approved_version"] = latest_ver
                sample_unit["dirty"] = False
            hero = data.get("units", {}).get("HERO-LOOKDEV")
            if hero is None:
                data["units"]["HERO-LOOKDEV"] = {
                    **sample_unit,
                    "id": "HERO-LOOKDEV",
                    "layer": "hero",
                    "title": f"HERO 定调图（源自 {sid}）",
                    "versions": [dict(v) for v in sample_unit["versions"]],
                    "approved_version": latest_ver,
                    "review_status": "approved",
                    "lint_status": "PASS",
                    "dirty": False,
                }
            elif not hero.get("versions"):
                hero["versions"] = [dict(v) for v in sample_unit["versions"]]
                hero["approved_version"] = latest_ver
                hero["review_status"] = "approved"
                hero["lint_status"] = "PASS"
                hero["dirty"] = False

        save_manifest(slug, data, projects_root)
        return {
            "status": "selected",
            "treatments": treatments,
            "project": proj,
        }
