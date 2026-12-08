"""Shared use cases for CLI and HTTP writers."""
from copy import deepcopy
from pathlib import Path
from typing import Any

from .adaptation_config import (
    apply_direction_to_selections, clean_adaptation_text, disable_replica, get_replica,
    save_linkage_review, save_replica_config,
)
from .storage import MANIFEST_LOCK, ManifestError, project_dir
from .parser import parse_document
from .project_state import build_project_macros, load_manifest, save_manifest, sync_units
from .breakdown import load_breakdown
from .workshop import (
    lock_project_script, read_workshop_script, read_workshop_state, save_manual_script, save_workshop_state,
)
from .workshop.staleness import requires_blueprint_gate
from .linter import light_cross_shot_scan, lint_manifest, summary
from .video_linter import lint_video_file


def _sync_workshop_brief_from_replica(
    state: dict[str, Any],
    breakdown: dict[str, Any],
    replica: dict[str, Any],
    *,
    target_step: int,
) -> None:
    """Project authoritative adaptation config into workshop brief fields without losing structured data."""
    profile = replica.get("profile", "faithful")
    brief = state["brief"]
    brief["reference_file"] = replica.get("source_file", "")
    brief["direction_id"] = replica.get("selected_direction_id", "")
    if profile == "reskin":
        brief["mode"] = "adaptation"
        blueprint = breakdown.get("adaptation_blueprint") or {}
        directions = blueprint.get("directions") or []
        chosen_dir = next((d for d in directions if isinstance(d, dict) and d.get("id") == brief["direction_id"]), None)
        if chosen_dir:
            brief["premise"] = clean_adaptation_text(chosen_dir.get("one_line_new_story") or chosen_dir.get("premise") or brief.get("premise"), 2000)
        elif replica.get("note") and not brief.get("premise"):
            brief["premise"] = clean_adaptation_text(replica.get("note"), 2000)
        brief["keep_items"] = list(
            replica.get("retained_functions")
            or (chosen_dir.get("inherited_mechanisms") if chosen_dir else [])
            or blueprint.get("keep_skeleton")
            or brief.get("keep_items")
            or []
        )[:12]
        ov = replica.get("overrides") or {}
        brief["swap_items"] = {
            "theme": clean_adaptation_text(ov.get("style_override") or brief.get("swap_items", {}).get("theme"), 400),
            "characters": clean_adaptation_text(ov.get("actor_swap") or (chosen_dir.get("core_characters_relations") if chosen_dir else ""), 400),
            "space": clean_adaptation_text(ov.get("space_swap") or (chosen_dir.get("target_space") if chosen_dir else ""), 400),
            "prop": clean_adaptation_text(ov.get("prop_swap") or (chosen_dir.get("core_prop") if chosen_dir else ""), 400),
            "hook_idea": clean_adaptation_text((chosen_dir.get("hook_idea") if chosen_dir else "") or brief.get("swap_items", {}).get("hook_idea"), 400),
        }
    else:
        brief["mode"] = "original"
    state["step"] = target_step


def replica_action(payload: dict[str, Any], projects_root: Path | None = None, registry_root: Path | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ManifestError("原片复刻/改编请求无效。")
    slug = payload.get("project")
    action = payload.get("action")
    if not isinstance(slug, str) or not slug.strip():
        raise ManifestError("请选择剧目。")
    root = project_dir(slug, projects_root)

    if action == "disable":
        with MANIFEST_LOCK:
            manifest = load_manifest(slug, projects_root)
            disable_replica(root)
            state = read_workshop_state(root, manifest, read_workshop_script(root))
            if (state.get("pending_draft") or {}).get("source") == "replica":
                state["pending_draft"] = None
                save_workshop_state(root, state)
        return {"status": "disabled", "replica": get_replica(slug, projects_root), "message": "已退出原片复刻/改编模式，恢复自由共创。"}

    if action == "save_linkage_review":
        review_payload = payload.get("review") if isinstance(payload.get("review"), dict) else payload
        return save_linkage_review(slug, review_payload, projects_root=projects_root)

    if action == "apply_direction":
        with MANIFEST_LOCK:
            existing = get_replica(slug, projects_root) or {}
            ref_file = str(payload.get("reference") or existing.get("source_file") or "").strip()
            direction_id = str(payload.get("direction_id") or "").strip()
            breakdown, _ = load_breakdown(root, ref_file)
            if breakdown is None:
                raise ManifestError("请先完成原片结构化拆解。")
            applied = apply_direction_to_selections(
                breakdown,
                direction_id,
                payload.get("decision_selections") if isinstance(payload.get("decision_selections"), dict) else existing.get("decision_selections"),
                overwrite_custom=bool(payload.get("overwrite_custom", False)),
            )
            return {
                "status": "applied",
                "direction": applied["direction"],
                "decision_selections": applied["decision_selections"],
                "preserved_custom_ids": applied["preserved_custom_ids"],
            }

    if action in {"save_config", "confirm"}:
        with MANIFEST_LOCK:
            existing = get_replica(slug, projects_root) or {}
            ref_file = str(payload.get("reference") or existing.get("source_file") or "").strip()
            profile = str(payload.get("profile") or existing.get("profile") or "faithful").strip()
            note = str(payload["note"]) if "note" in payload else str(existing.get("note") or "")
            overrides = payload.get("overrides") if isinstance(payload.get("overrides"), dict) else existing.get("overrides")
            sel_dir = str(payload["selected_direction_id"]) if "selected_direction_id" in payload else str(existing.get("selected_direction_id") or "")
            selections = payload["decision_selections"] if "decision_selections" in payload else existing.get("decision_selections")
            retained = payload["retained_functions"] if "retained_functions" in payload else existing.get("retained_functions")
            dropped = payload["dropped_functions"] if "dropped_functions" in payload else existing.get("dropped_functions")
            linkages = payload["linkage_adjustments"] if "linkage_adjustments" in payload else existing.get("linkage_adjustments")
            want_confirm = True if action == "confirm" else bool(payload.get("confirm", False))
            manifest, breakdown, replica = save_replica_config(
                slug,
                ref_file,
                profile=profile,
                note=note,
                overrides=overrides,
                selected_direction_id=sel_dir,
                decision_selections=selections,
                retained_functions=retained,
                dropped_functions=dropped,
                linkage_adjustments=linkages,
                confirm=want_confirm,
                projects_root=projects_root,
            )
            if want_confirm and profile == "reskin":
                current = read_workshop_script(root)
                state = read_workshop_state(root, manifest, current)
                needs_bp = requires_blueprint_gate(root, state, bool((manifest.get("project") or {}).get("script_locked")), manifest=manifest)
                next_step = 2 if needs_bp else 3
                _sync_workshop_brief_from_replica(state, breakdown, replica, target_step=next_step)
                save_workshop_state(root, state)
            else:
                next_step = None
            return {
                "status": "confirmed" if replica.get("creator_confirmed") else "configured",
                "replica": replica,
                "next_step": next_step,
                "handoff_prompt": replica["handoff_prompt"],
                "message": (
                    "改编配置已确认并进入 Step 2 故事蓝图，请先审核蓝图再生成剧本。"
                    if next_step == 2
                    else (
                        "单集短片改编配置已确认，按体裁规则跳过独立故事蓝图，直进 Step 3 完整剧本。"
                        if next_step == 3
                        else ("复刻配置已确认。" if replica.get("creator_confirmed") else "配置已保存（待确认）。")
                    )
                ),
            }

    if action in {"generate", "create", "polish"}:
        with MANIFEST_LOCK:
            existing = get_replica(slug, projects_root) or {}
            ref_file = str(payload.get("reference") or existing.get("source_file") or "").strip()
            profile = str(payload.get("profile") or existing.get("profile") or "faithful").strip()
            note = str(payload["note"]) if "note" in payload else str(payload.get("feedback") or existing.get("note") or "")
            overrides = payload.get("overrides") if isinstance(payload.get("overrides"), dict) else existing.get("overrides")
            sel_dir = str(payload["selected_direction_id"]) if "selected_direction_id" in payload else str(existing.get("selected_direction_id") or "")
            selections = payload["decision_selections"] if "decision_selections" in payload else existing.get("decision_selections")
            retained = payload["retained_functions"] if "retained_functions" in payload else existing.get("retained_functions")
            dropped = payload["dropped_functions"] if "dropped_functions" in payload else existing.get("dropped_functions")
            linkages = payload["linkage_adjustments"] if "linkage_adjustments" in payload else existing.get("linkage_adjustments")

            # For reskin/adaptation, require explicit confirmation (either passed now via confirm=True or already confirmed on current config).
            explicit_confirm = bool(payload.get("confirm", False))
            if profile == "reskin" and not explicit_confirm and not existing.get("is_confirmed_current"):
                raise ManifestError("换设定与原创二创必须先由创作者显式确认改编配置，再进入 Step 2 故事蓝图。")

            manifest, breakdown, replica = save_replica_config(
                slug,
                ref_file,
                profile=profile,
                note=note,
                overrides=overrides,
                selected_direction_id=sel_dir,
                decision_selections=selections,
                retained_functions=retained,
                dropped_functions=dropped,
                linkage_adjustments=linkages,
                confirm=explicit_confirm or bool(existing.get("is_confirmed_current")) or (profile == "faithful"),
                projects_root=projects_root,
            )
            current = read_workshop_script(root)
            state = read_workshop_state(root, manifest, current)
            # Route split (G1-S2):
            # - faithful: fast-track directly to Step 3 screenplay
            # - reskin / adaptation on serial_drama or multi-act: MUST route to Step 2 story blueprint
            # - reskin / adaptation on 1-ep boutique_short: skips independent blueprint directly to Step 3
            if profile == "faithful":
                target_step = 3
            else:
                _sync_workshop_brief_from_replica(state, breakdown, replica, target_step=2)
                needs_bp = requires_blueprint_gate(root, state, bool((manifest.get("project") or {}).get("script_locked")), manifest=manifest)
                target_step = 2 if needs_bp else 3
            _sync_workshop_brief_from_replica(state, breakdown, replica, target_step=target_step)
            save_workshop_state(root, state)
            return {
                "status": "handoff",
                "needs_agent_handoff": True,
                "next_step": target_step,
                "replica": replica,
                "handoff_prompt": replica["handoff_prompt"],
                "message": (
                    "改编配置已确认并切入 Step 2 故事蓝图。请先由 AI 助手起草并经你确认故事蓝图后，再生成完整剧本。"
                    if target_step == 2
                    else (
                        "单集短片改编配置已确认，跳过独立故事蓝图直进 Step 3 完整剧本。复制指令给对话 AI 即可成稿。"
                        if profile == "reskin"
                        else "原味复刻要求已保存。复制指令贴给当前对话里的 AI 助手，剧本写好后会自动同步。"
                    )
                ),
            }

    raise ManifestError("不支持的原片复刻/改编操作。")


def run_and_persist_lint(slug, *, mode="ready", file=None, unit_id=None, layer=None, light=False, act=None, projects_root=None, registry_root=None):
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        if light:
            return light_cross_shot_scan(data, act=act)
        # Plan mode is strictly memory-read-only: never mutates manifest.json or syncs units onto disk.
        persist = mode == "ready"
        if file:
            units, arcs, entities = parse_document(Path(file), extra_macros=build_project_macros(data))
            if persist and data["project"].get("script_locked"):
                data = sync_units(slug, units, arcs, entities=entities, projects_root=projects_root)
            else:
                persist = False
                preview = deepcopy(data)
                for ent in entities:
                    group = ent.get("group")
                    if group in preview["entities"]:
                        preview["entities"][group][ent["id"]] = ent
                for unit in units:
                    merged = dict(preview["units"].get(unit["id"]) or {})
                    merged.update(unit)
                    if not merged.get("model"):
                        merged["model"] = preview["project"].get("default_image_model")
                    preview["units"][unit["id"]] = merged
                data = preview

        selected_ids: set[str] | None = None
        if unit_id:
            selected_ids = {unit_id}
        elif layer:
            selected_ids = {uid for uid, u in data.get("units", {}).items() if u.get("layer") == layer}

        findings = lint_manifest(
            data,
            project_root=project_dir(slug, projects_root), registry_root=registry_root,
            mode=mode,
            unit_ids=selected_ids,
        )
        result = summary(findings)
        if persist:
            has_global_p0 = any(finding.level == "P0" and not finding.unit_id for finding in findings)
            p0_by_unit = {finding.unit_id for finding in findings if finding.level == "P0" and finding.unit_id}
            target_ids = selected_ids if selected_ids is not None else set(data.get("units", {}).keys())
            for uid_key in target_ids:
                if uid_key in data.get("units", {}):
                    data["units"][uid_key]["lint_status"] = "FAIL" if (has_global_p0 or uid_key in p0_by_unit) else "PASS"

            # G4-07: single-unit lint MUST NOT overwrite project/act-level last_lint as PASS if other units failed.
            all_units = data.get("units") or {}
            failed_units = sorted(u_k for u_k, u_v in all_units.items() if u_v.get("lint_status") == "FAIL")
            unlinted_units = sorted(u_k for u_k, u_v in all_units.items() if u_v.get("lint_status") not in {"PASS", "FAIL"})
            effective_status = "FAIL" if (result["status"] == "FAIL" or failed_units) else "PASS"
            data["last_lint"] = {
                "mode": mode,
                **result,
                "status": effective_status,
                "scoped_unit": unit_id,
                "failed_units": failed_units,
                "unlinted_units": unlinted_units,
            }
            save_manifest(slug, data, projects_root)
        return result

def run_and_persist_video_lint(slug, target, *, model_id=None, act=None, projects_root=None, registry_root=None):
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        result = lint_video_file(target, model_id=model_id, project_root=project_dir(slug, projects_root),
                                 manifest=data, registry_root=registry_root, act=act)
        data["last_video_lint"] = result
        data.setdefault("video_lint_by_file", {})[result.get("file", str(target))] = result
        save_manifest(slug, data, projects_root)
        return result
