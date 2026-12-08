from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any
from ..storage import MANIFEST_LOCK, ManifestError, project_dir, sandbox_path, utcnow
from ..project_state import (
    extract_fixed_style_sentence,
    load_manifest,
    normalize_act_id,
    save_manifest,
)
from ..storage import write_script
from ..reference_breakdown import breakdown_report_version, load_breakdown
from .constants import MAX_TEXT
from .presentation import present_workshop
from .records import (
    draft_write_lock,
    latest_saved_draft,
    normalize_brief,
    normalize_outline,
    read_workshop_script,
    read_workshop_state,
    reader_snapshot,
    reader_sources,
    record_version,
    save_workshop_state,
)
from .staleness import (
    active_replica_context,
    build_entry_a_context,
    compute_staleness,
    diff_texts,
    text_digest,
    has_meaningful_body,
    is_outline_confirmed_current,
    next_act_id,
    outline_version,
    requires_blueprint_gate,
)
from .validation import (
    lock_project_script,
    normalize_semantic_review,
    validate_script_pack,
)


def _unfence(text: str) -> str:
    raw = (text or "").strip()
    m = re.fullmatch(r"```(?:markdown|md)?\s*\n(.*)\n```", raw, re.S | re.I)
    return m.group(1).strip() if m else raw


def _attach_outline_lineage(root: Path, state: dict[str, Any], normalized: dict[str, Any]) -> None:
    staleness = compute_staleness(root, state, "", False)
    normalized["lineage"] = {
        "report_version": staleness["current_report_version"],
        "config_version": staleness["current_config_version"],
    }
    new_ver = normalized["outline_version"]
    prev_conf = state.get("outline_confirmation") or {}
    if not (
        prev_conf.get("confirmed")
        and prev_conf.get("confirmed_outline_version") == new_ver
        and prev_conf.get("source_report_version") == staleness["current_report_version"]
        and prev_conf.get("source_config_version") == staleness["current_config_version"]
    ):
        state["outline_confirmation"] = {
            "confirmed": False,
            "confirmed_at": "",
            "confirmed_outline_version": "",
            "source_report_version": staleness["current_report_version"],
            "source_config_version": staleness["current_config_version"],
        }


def save_outline_direct(slug: str, raw_outline: dict[str, Any], *, projects_root: Path | None = None) -> dict[str, Any]:
    """Save or update Step 2 structured outline (from Darkroom UI or Antigravity/Agent CLI)."""
    root = project_dir(slug, projects_root)
    normalized = normalize_outline(raw_outline)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        script_text = read_workshop_script(root)
        state = read_workshop_state(root, manifest, script_text)
        _attach_outline_lineage(root, state, normalized)
        state["outline"] = normalized
        if state["step"] < 2:
            state["step"] = 2
        save_workshop_state(root, state)
        return present_workshop(root, slug, manifest, state, script_text)


def confirm_outline_direct(slug: str, *, projects_root: Path | None = None) -> dict[str, Any]:
    """Explicit creator confirmation of Step 2 Story Blueprint (required before Step 3 in Entry A adaptation)."""
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        locked = bool(manifest["project"].get("script_locked"))
        script_text = read_workshop_script(root)
        state = read_workshop_state(root, manifest, script_text)
        outline = state.get("outline")
        if not isinstance(outline, dict):
            raise ManifestError("尚未保存故事蓝图，无法确认。")
        rep = active_replica_context(root)
        if rep and rep.get("enabled") and rep.get("profile") == "reskin":
            if not rep.get("is_confirmed_current"):
                raise ManifestError("请先在改编决策面板确认最新的改编配置，再确认故事蓝图。")
            if rep.get("is_report_stale"):
                raise ManifestError("原片拆解报告已更新，请先核对并重新确认改编配置，再确认故事蓝图。")
            mech_conflicts = ((rep.get("linkage_check") or {}).get("mechanical") or {}).get("conflicts") or []
            if mech_conflicts:
                raise ManifestError("改编配置存在未解决的硬性联动冲突，请先修正后再确认蓝图。")

        staleness = compute_staleness(root, state, script_text, locked)
        ol_ver = outline_version(outline)
        outline["outline_version"] = ol_ver
        outline["lineage"] = {
            "report_version": staleness["current_report_version"],
            "config_version": staleness["current_config_version"],
        }
        state["outline"] = outline
        state["outline_confirmation"] = {
            "confirmed": True,
            "confirmed_at": utcnow(),
            "confirmed_outline_version": ol_ver,
            "source_report_version": staleness["current_report_version"],
            "source_config_version": staleness["current_config_version"],
        }
        state["step"] = 2
        save_workshop_state(root, state)
        return present_workshop(root, slug, manifest, state, script_text)


def save_semantic_review_direct(
    slug: str,
    review_payload: dict[str, Any],
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Save AI's Entry A 9-dimension semantic quality review (advisory, never auto-locks or overrides creator)."""
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK:
        manifest = load_manifest(slug, projects_root)
        locked = bool(manifest["project"].get("script_locked"))
        script_text = read_workshop_script(root)
        state = read_workshop_state(root, manifest, script_text)
        draft = state.get("pending_draft") or {}
        candidate = draft.get("content")
        target_text = candidate or script_text
        if not has_meaningful_body(target_text):
            raise ManifestError("当前尚无可供验收的剧本或候选稿。")
        staleness = compute_staleness(root, state, script_text, locked)
        normalized = normalize_semantic_review(
            review_payload,
            script_digest=text_digest(target_text),
            config_version=staleness["current_config_version"],
            report_version=staleness["current_report_version"],
        )
        state["semantic_review"] = normalized
        save_workshop_state(root, state)
        return present_workshop(root, slug, manifest, state, script_text)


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
    """Validate, snapshot, and publish a script draft (enforces Entry A blueprint gate & pre-lock boundary)."""
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK, draft_write_lock(root):
        manifest = load_manifest(slug, projects_root)
        locked = bool(manifest["project"].get("script_locked"))
        current = read_workshop_script(root)
        state = read_workshop_state(root, manifest, current)
        mode = "append_act" if (locked or append_act) else state["brief"].get("mode", "original")
        target_act = normalize_act_id(append_act) if append_act else state["brief"].get("target_act", "01")
        if locked and mode != "append_act":
            raise ManifestError("剧本已锁本，请以追加新幕模式提交后续分幕。")

        requires_bp = requires_blueprint_gate(root, state, locked, manifest=manifest)
        staleness = compute_staleness(root, state, current, locked)
        entry_a_ctx = build_entry_a_context(root, state, current, locked, manifest=manifest)
        if requires_bp and mode != "append_act":
            if entry_a_ctx and entry_a_ctx.get("has_replica_config") and not entry_a_ctx.get("config_confirmed"):
                raise ManifestError("原创���创必须先由创作者确认改编配置，再生成 Step 3 完整剧本。")
            if entry_a_ctx and entry_a_ctx.get("config_stale"):
                raise ManifestError("原片拆解报告已更新，当前改编配置已过期，请先重新确认配置与蓝图。")
            if not is_outline_confirmed_current(state, staleness):
                raise ManifestError("原创二创必须先完成并确认 Step 2 故事蓝图，严禁绕过蓝图直接生成 Step 3 完整剧本。")

        cleaned = _unfence(content)
        if mode == "append_act":
            if current.strip() and not cleaned.startswith(current.rstrip()):
                candidate = current.rstrip() + "\n\n---\n\n" + cleaned + "\n"
            else:
                candidate = cleaned + "\n"
        else:
            candidate = cleaned + "\n"
        proj_cfg = manifest.get("project") or {}
        qa = validate_script_pack(
            candidate,
            mode="adaptation" if (requires_bp and mode != "append_act") else mode,
            target_act=target_act or "02",
            locked_prefix=current if mode == "append_act" else "",
            entry_a_context=entry_a_ctx if mode != "append_act" else None,
            genre_track=str(proj_cfg.get("genre_track") or "boutique_short"),
            video_model=str(proj_cfg.get("default_video_model") or "seedance-2.5"),
        )
        if not qa["ok"]:
            missing = "；".join(item["message"] for item in qa["p0"])
            raise ManifestError(f"剧本未通过制片必检：{missing}")
        ver = record_version(root, state, candidate, source="agent", scope=scope, summary=summary, qa=qa)
        state["step"] = 3
        state["script_lineage"] = {
            "report_version": staleness["current_report_version"],
            "config_version": staleness["current_config_version"],
            "outline_version": staleness["current_outline_version"],
            "script_digest": text_digest(candidate),
        }
        if accept:
            write_script(root, candidate)
            extracted = extract_fixed_style_sentence(candidate)
            if extracted and (not locked or not manifest["project"].get("fixed_style_sentence")):
                manifest["project"]["fixed_style_sentence"] = extracted
                save_manifest(slug, manifest, projects_root)
            state["pending_draft"] = None
            current = candidate
        else:
            state["pending_draft"] = {
                "draft_id": str(uuid.uuid4()),
                "source": "agent",
                "message": f"新候选稿 {ver['version_id']} 已通过 P0 体检，请在暗房比对差异后采纳。",
                "content": candidate,
                "base_digest": text_digest(current),
                "scope": scope,
                "version_id": ver["version_id"],
            }
        save_workshop_state(root, state)
        return present_workshop(root, slug, manifest, state, current)


def _leave_replica(root: Path, state: dict[str, Any]) -> None:
    from ..adaptation_config import disable_replica

    disable_replica(root)
    if (state.get("pending_draft") or {}).get("source") == "replica":
        state["pending_draft"] = None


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
        script_text = read_workshop_script(root)
        state = read_workshop_state(root, manifest, script_text)
        nxt = next_act_id(script_text, manifest)

        if action == "confirm_reader_version":
            with draft_write_lock(root):
                manifest = load_manifest(slug, projects_root)
                locked = bool(manifest["project"].get("script_locked"))
                script_text = read_workshop_script(root)
                state = read_workshop_state(root, manifest, script_text)
                candidate, _ = reader_sources(root, state, script_text)
                reader = reader_snapshot(state, script_text, locked, candidate)
                chosen = reader["candidate"] or reader["formal"]
                draft = state.get("pending_draft") or {}
                if (not chosen or reader["key"] != payload.get("key") or chosen["digest"] != payload.get("digest")
                        or (locked and not candidate)
                        or (candidate and draft.get("base_digest") and draft["base_digest"] != text_digest(script_text))):
                    return {"changed": True, "message": "剧本状态已更新，请重新查看后定稿。"}
                entry_a_ctx = build_entry_a_context(root, state, script_text, locked, manifest=manifest)
                if not locked and requires_blueprint_gate(root, state, locked, manifest=manifest):
                    staleness = compute_staleness(root, state, script_text, locked)
                    if not is_outline_confirmed_current(state, staleness):
                        return {"blocked": True, "message": "原创二创必须先确认 Step 2 故事蓝图，不能绕过蓝图直接定稿锁本。"}
                if candidate:
                    proj_cfg = manifest.get("project") or {}
                    qa = validate_script_pack(
                        candidate,
                        mode="append_act" if locked else state["brief"]["mode"],
                        target_act=state["brief"]["target_act"],
                        locked_prefix=script_text if locked else "",
                        entry_a_context=entry_a_ctx if not locked else None,
                        genre_track=str(proj_cfg.get("genre_track") or "boutique_short"),
                        video_model=str(proj_cfg.get("default_video_model") or "seedance-2.5"),
                    )
                    if not qa["ok"]:
                        return {"blocked": True, "message": "请先补齐候选稿：" + "；".join(i["message"] for i in qa["p0"])}
                    if locked and not candidate.startswith(script_text.rstrip()):
                        return {"blocked": True, "message": "追加稿改变了已锁正文，请重新核对。"}
                    write_script(root, candidate)
                try:
                    if not locked:
                        lock_project_script(slug, projects_root)
                except Exception:
                    if candidate:
                        write_script(root, script_text)
                    raise
                if candidate:
                    state["pending_draft"] = None
                state["step"] = 3
                save_workshop_state(root, state)
                return {"confirmed": True, "version": chosen["version"]}

        if action == "set_step":
            step = max(1, min(3, int(payload.get("step") or 1)))
            if step == 3 and requires_blueprint_gate(root, state, locked, manifest=manifest):
                staleness = compute_staleness(root, state, script_text, locked)
                if not is_outline_confirmed_current(state, staleness):
                    raise ManifestError("原创二创必须先完成并确认 Step 2 故事蓝图，不可直接跳转进入 Step 3 完整剧本。")
            state["step"] = step
            save_workshop_state(root, state)
            return present_workshop(root, slug, manifest, state, script_text)

        if action == "save_brief":
            state["brief"] = normalize_brief(payload.get("brief") or {}, script_locked=locked, nxt_act=nxt)
            if payload.get("disable_replica") is True:
                _leave_replica(root, state)
                state["free_reference"] = str(payload.get("reference") or "")
            if payload.get("step"):
                target_step = max(1, min(3, int(payload["step"])))
                if target_step == 3 and requires_blueprint_gate(root, state, locked, manifest=manifest):
                    staleness = compute_staleness(root, state, script_text, locked)
                    if not is_outline_confirmed_current(state, staleness):
                        raise ManifestError("原创二创必须先完成并确认 Step 2 故事蓝图，不可直接跳过进入 Step 3。")
                state["step"] = target_step
            save_workshop_state(root, state)
            return present_workshop(root, slug, manifest, state, script_text)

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
            brief["source_report_version"] = breakdown.get("report_version") or breakdown_report_version(breakdown)
            brief["premise"] = str(chosen.get("one_line_new_story") or chosen.get("premise") or chosen.get("title") or brief.get("premise") or "")
            brief["keep_items"] = list(chosen.get("inherited_mechanisms") or chosen.get("keep") or blueprint.get("keep_skeleton") or [])
            brief["swap_items"] = {
                "theme": " / ".join(chosen.get("major_original_changes") or chosen.get("swap") or blueprint.get("swap_dimensions") or []),
                "characters": str(chosen.get("core_characters_relations") or ""),
                "space": str(chosen.get("target_space") or ""),
                "prop": str(chosen.get("core_prop") or ""),
                "hook_idea": str(chosen.get("hook_idea") or ""),
            }
            brief["apply_subtraction"] = True
            state["brief"] = normalize_brief(brief, script_locked=locked, nxt_act=nxt)
            state["step"] = 1
            _leave_replica(root, state)
            state["free_reference"] = ref_file
            save_workshop_state(root, state)
            return present_workshop(root, slug, manifest, state, script_text)

        if action == "save_outline":
            normalized = normalize_outline(payload.get("outline") or {})
            _attach_outline_lineage(root, state, normalized)
            state["outline"] = normalized
            state["step"] = 2
            save_workshop_state(root, state)
            return present_workshop(root, slug, manifest, state, script_text)

        if action == "confirm_outline":
            return confirm_outline_direct(slug, projects_root=projects_root)

        if action == "save_semantic_review":
            review_payload = payload.get("review") if isinstance(payload.get("review"), dict) else payload
            return save_semantic_review_direct(slug, review_payload, projects_root=projects_root)

        if action == "read_version":
            record = next((v for v in state["versions"] if v["version_id"] == payload.get("version_id")), None)
            if not record:
                raise ManifestError("找不到这版剧本。")
            return {"version_id": record["version_id"], "content": sandbox_path(root, record["file"]).read_text(encoding="utf-8-sig")}

        if action == "save_candidate_edit":
            draft = state.get("pending_draft") or {}
            if locked:
                raise ManifestError("剧本已锁定或正在生成，请重新查看当前稿件。")
            if draft:
                same_source = draft.get("draft_id") == (payload.get("draft_id") or payload.get("job_id")) and draft.get("base_digest") == text_digest(script_text)
            else:
                saved = latest_saved_draft(root, state)
                same_source = saved and saved["version_id"] == payload.get("version_id") and not has_meaningful_body(script_text)
            if not same_source:
                raise ManifestError("稿件已有更新，你输入的文字仍在编辑框中，请复制后对照最新版本。")
            content = payload.get("content")
            if not isinstance(content, str) or not content.strip() or len(content.encode("utf-8")) > MAX_TEXT:
                raise ManifestError("请填写剧本，单份修改稿最多 192 KB。")
            entry_a_ctx = build_entry_a_context(root, state, script_text, locked, manifest=manifest)
            proj_cfg = manifest.get("project") or {}
            qa = validate_script_pack(
                content,
                mode=state["brief"]["mode"],
                target_act=state["brief"]["target_act"],
                entry_a_context=entry_a_ctx,
                genre_track=str(proj_cfg.get("genre_track") or "boutique_short"),
                video_model=str(proj_cfg.get("default_video_model") or "seedance-2.5"),
            )
            version = record_version(root, state, content, source="manual-candidate", summary="手动修改的草稿", qa=qa)
            state["pending_draft"] = {"source": draft.get("source") or "manual-candidate", "draft_id": str(uuid.uuid4()),
                                   "content": content, "scope": draft.get("scope") or "full", "base_digest": text_digest(script_text),
                                   "version_id": version["version_id"], "message": "修改稿已保存。"}
            state["step"] = 3
            save_workshop_state(root, state)
            return present_workshop(root, slug, manifest, state, script_text)

        if action == "accept_candidate":
            draft = state.get("pending_draft") or {}
            expected_id = str((payload.get("draft_id") or payload.get("job_id")) or "")
            if not expected_id or draft.get("draft_id") != expected_id:
                raise ManifestError("当前没有可采纳的候选剧本，请刷新后重试。")
            if draft.get("base_digest") and text_digest(script_text) != draft.get("base_digest"):
                raise ManifestError("当前剧本已被手动���改，请以最新剧本重新生成或手动合并。")
            if not locked and requires_blueprint_gate(root, state, locked, manifest=manifest):
                staleness = compute_staleness(root, state, script_text, locked)
                if not is_outline_confirmed_current(state, staleness):
                    raise ManifestError("原创二创必须先确认最新的 Step 2 故事蓝图，才能采纳完整剧本。")
            candidate = str(draft.get("content") or "")
            entry_a_ctx = build_entry_a_context(root, state, script_text, locked, manifest=manifest)
            proj_cfg = manifest.get("project") or {}
            qa = validate_script_pack(
                candidate,
                mode=state["brief"].get("mode", "original"),
                target_act=state["brief"].get("target_act", "01"),
                locked_prefix=script_text if locked and state["brief"].get("mode") == "append_act" else "",
                entry_a_context=entry_a_ctx if not locked else None,
                genre_track=str(proj_cfg.get("genre_track") or "boutique_short"),
                video_model=str(proj_cfg.get("default_video_model") or "seedance-2.5"),
            )
            if not qa["ok"]:
                raise ManifestError("候选稿未通过 P0 必检：" + "；".join(item["message"] for item in qa["p0"]))
            if has_meaningful_body(script_text):
                record_version(root, state, script_text, source="backup", summary="采纳前自动备份")
            write_script(root, candidate)
            record_version(root, state, candidate, source="accepted", scope=str(draft.get("scope") or "full"), summary="已采纳定稿", qa=qa)
            staleness = compute_staleness(root, state, candidate, locked)
            state["script_lineage"] = {
                "report_version": staleness["current_report_version"],
                "config_version": staleness["current_config_version"],
                "outline_version": staleness["current_outline_version"],
                "script_digest": text_digest(candidate),
            }
            extracted = extract_fixed_style_sentence(candidate)
            if extracted and (not locked or not manifest["project"].get("fixed_style_sentence")):
                manifest["project"]["fixed_style_sentence"] = extracted
                save_manifest(slug, manifest, projects_root)
            state["pending_draft"] = None
            state["step"] = 3
            save_workshop_state(root, state)
            return present_workshop(root, slug, manifest, state, candidate)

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
            if has_meaningful_body(script_text):
                record_version(root, state, script_text, source="backup", summary=f"回退到 {vid} 前备份")
            write_script(root, restored)
            restored_qa = validate_script_pack(
                restored,
                mode=state["brief"].get("mode", "original"),
                target_act=state["brief"].get("target_act", "01"),
                entry_a_context=build_entry_a_context(root, state, restored, locked),
            )
            staleness = compute_staleness(root, state, restored, locked)
            state["script_lineage"] = {
                "report_version": staleness["current_report_version"],
                "config_version": staleness["current_config_version"],
                "outline_version": staleness["current_outline_version"],
                "script_digest": text_digest(restored),
            }
            state["last_restored_qa"] = {"ok": restored_qa["ok"], "p0": restored_qa["p0"], "p1": restored_qa["p1"]}
            extracted = extract_fixed_style_sentence(restored)
            if extracted:
                manifest["project"]["fixed_style_sentence"] = extracted
                save_manifest(slug, manifest, projects_root)
            state["pending_draft"] = None
            state["step"] = 3
            save_workshop_state(root, state)
            return present_workshop(root, slug, manifest, state, restored)

        if action == "diff_versions":
            left_id = str(payload.get("left_version") or "").strip()
            right_id = str(payload.get("right_version") or "current").strip()

            def _load_side(token: str) -> tuple[str, str]:
                if token == "current":
                    return "当前剧本", script_text
                if token == "candidate":
                    return "当前候选稿", str((state.get("pending_draft") or {}).get("content") or "")
                rec = next((v for v in (state.get("versions") or []) if v.get("version_id") == token), None)
                if not rec:
                    raise ManifestError(f"找不到版本 {token}。")
                return token, sandbox_path(root, rec["file"]).read_text(encoding="utf-8")

            l_label, l_text = _load_side(left_id)
            r_label, r_text = _load_side(right_id)
            return {"left": l_label, "right": r_label, "diff": diff_texts(l_text, r_text, l_label, r_label)}

        if action in {"generate_outline", "generate_script", "revise_script"}:
            if isinstance(payload.get("brief"), dict):
                state["brief"] = normalize_brief(payload["brief"], script_locked=locked, nxt_act=nxt)
            if isinstance(payload.get("outline"), dict):
                norm_ol = normalize_outline(payload["outline"])
                _attach_outline_lineage(root, state, norm_ol)
                state["outline"] = norm_ol
            brief = state["brief"]
            feedback = str(payload.get("feedback") or "").strip()[:3000]
            if action == "revise_script" and locked and brief.get("mode") != "append_act":
                raise ManifestError("剧本已锁本，已锁前幕受保护；请使用「追加新幕」模式编写后续分幕。")
            if action == "generate_outline" and not brief.get("premise") and not brief.get("reference_file") and not feedback:
                raise ManifestError("请先填写故事点子/改编前提，或关联已拆解的对标原片。")
            if action == "generate_script" and requires_blueprint_gate(root, state, locked, manifest=manifest):
                staleness = compute_staleness(root, state, script_text, locked)
                if not is_outline_confirmed_current(state, staleness):
                    raise ManifestError("原创二创必须先确认 Step 2 故事蓝图，才能进入 Step 3 生成完整剧本。")
            if action == "revise_script" and not feedback:
                raise ManifestError("请先填写具体的局部修改意见。")

            save_workshop_state(root, state)
            presented = present_workshop(root, slug, manifest, state, script_text)
            presented["needs_agent_handoff"] = True
            presented["message"] = "已保存简报/蓝图；请点击「复制给对话 AI 助手」在当前对话中继续完成，落盘后暗房将自动同步。"
            return presented

        raise ManifestError("不支持的剧本工坊操作。")


def save_manual_script(slug: str, content: str, projects_root: Path | None = None) -> None:
    if not content.strip():
        raise ManifestError("剧本内容不能为空")
    with MANIFEST_LOCK:
        root = project_dir(slug, projects_root)
        mdata = load_manifest(slug, projects_root)
        if mdata["project"].get("script_locked"):
            raise ManifestError("剧本已锁本，禁止通过手动保存覆盖整本；请使用「追加新幕」模式编写后续分幕。")
        write_script(root, content)
        extracted_style = extract_fixed_style_sentence(content)
        if extracted_style:
            mdata["project"]["fixed_style_sentence"] = extracted_style
            save_manifest(slug, mdata, projects_root)
        ws_state = read_workshop_state(root, mdata, content)
        ws_state["step"] = 3
        entry_a_ctx = build_entry_a_context(root, ws_state, content, False, manifest=mdata)
        proj_cfg = mdata.get("project") or {}
        qa = validate_script_pack(
            content,
            mode=ws_state["brief"].get("mode", "original"),
            target_act=ws_state["brief"].get("target_act", "01"),
            entry_a_context=entry_a_ctx,
            genre_track=str(proj_cfg.get("genre_track") or "boutique_short"),
            video_model=str(proj_cfg.get("default_video_model") or "seedance-2.5"),
        )
        staleness = compute_staleness(root, ws_state, content, False)
        ws_state["script_lineage"] = {
            "report_version": staleness["current_report_version"],
            "config_version": staleness["current_config_version"],
            "outline_version": staleness["current_outline_version"],
            "script_digest": text_digest(content),
        }
        record_version(root, ws_state, content, source="manual", summary="手动编辑保存", qa=qa)
        save_workshop_state(root, ws_state)
