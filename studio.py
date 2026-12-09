#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from pathlib import Path

from engine.brief import build_stage_brief
from engine.doctor import run_doctor
from engine.ingest import attach_markup, scan_inbox
from engine.manifest import (
    ManifestError,
    archive_trial_act,
    build_project_macros,
    inherit_visual_base,
    init_project,
    load_manifest,
    lock_actor_voice,
    lock_script,
    open_delivery_revision,
    phase4_by_act,
    phase4_status,
    project_dir,
    promote_trial_unit,
    resolve_approved_unit_file,
    save_manifest,
    save_video_qa,
    select_video_clip_version,
    set_review,
    set_unit_qa_tags,
    set_video_blind_audit,
    set_video_review,
    sync_units,
    update_project_config,
    upsert_entity,
)
from engine.parser import ParseError, parse_document
from engine.post_assembly import assemble_episode
from engine.qa_visual import build_qa_sheet, build_video_qa_sheet, inspect_video_clip
from engine.video_linter import scaffold_video_script
from engine.reference_breakdown import save_breakdown
from engine.reference_replica import create_replica, get_replica, save_linkage_review
from engine.registry import RegistryError, freshness_issues
from engine.runners import (
    extract_actor_voice_anchor,
    extract_video_tail_frame,
    run_dreamina_batch,
    run_flow_batch,
    upscale_unit_2k,
)
from engine.script_workshop import confirm_outline_direct, get_workshop, save_outline_direct, save_script_draft_direct, save_semantic_review_direct
from engine.server import make_server
from engine.services import run_and_persist_lint, run_and_persist_video_lint
from engine.storage import sandbox_path
from engine.treatments import save_treatment_proposals, select_treatment


def emit(data, as_json: bool = False) -> None:
    if as_json or isinstance(data, (dict, list)):
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(data)


def command_init(args) -> None:
    data = init_project(
        args.slug,
        args.title,
        args.platform,
        args.image_model,
        video_model=args.video_model,
        budget_track=args.budget_track,
        genre_track=args.genre_track,
        style_mode=args.style_mode,
        inherit_from=args.inherit_from,
    )
    emit({"status": "created", "project": data["project"]})


def command_set_project(args) -> None:
    data = update_project_config(
        args.slug,
        image_model=args.image_model,
        video_model=args.video_model,
        platform=args.platform,
        budget_track=args.budget_track,
        genre_track=args.genre_track,
        style_mode=args.style_mode,
    )
    emit({"status": "updated", "project": data["project"]})


def command_doctor(args) -> None:
    report = run_doctor(args.slug, probe_network=not bool(args.offline))
    emit(report, bool(args.json))


def command_qa_sheet(args) -> None:
    if args.spec:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
        tiles = spec.get("tiles") or []
        out_raw = args.out or spec.get("out_path")
        if not out_raw:
            raise ValueError("qa-sheet --spec requires out_path in JSON or --out")
        title = args.title or str(spec.get("title") or "")
        cols = args.cols if args.cols is not None else int(spec.get("cols") or 2)
        tile_w = args.tile_w if args.tile_w is not None else int(spec.get("tile_w") or 900)
        tile_h = args.tile_h if args.tile_h is not None else int(spec.get("tile_h") or 506)
        grid_overlay = not bool(args.no_grid) and bool(spec.get("grid_overlay", True))
        mode = getattr(args, "mode", None) or str(spec.get("mode") or "auto")
    else:
        if not args.out or not args.images:
            raise ValueError("qa-sheet requires either --spec <json> or both --out and --images")
        labels = list(args.labels or [])
        tiles = []
        mode = getattr(args, "mode", None) or "auto"
        for idx, img_path in enumerate(args.images):
            label = labels[idx] if idx < len(labels) else Path(img_path).name
            if args.base and mode != "side_by_side":
                if not args.overlay_only:
                    tiles.append({"path": img_path, "label": label})
                tiles.append(
                    {
                        "path": img_path,
                        "label": f"{label} (50% Overlay)",
                        "sub": f"vs {Path(args.base).name}",
                        "overlay_base": args.base,
                    }
                )
            else:
                tiles.append({"path": img_path, "label": label})
        out_raw = args.out
        title = args.title or ""
        cols = args.cols if args.cols is not None else 2
        tile_w = args.tile_w if args.tile_w is not None else 900
        tile_h = args.tile_h if args.tile_h is not None else 506
        grid_overlay = not bool(args.no_grid)

    result = build_qa_sheet(
        tiles,
        Path(out_raw),
        title=title,
        cols=cols,
        tile_w=tile_w,
        tile_h=tile_h,
        grid_overlay=grid_overlay,
        mode=mode,
    )
    emit(result, bool(args.json))


def command_lock(args) -> None:
    data = lock_script(args.slug, fixed_style_sentence=args.fixed_style)
    emit(
        {
            "status": "locked",
            "locked_at": data["project"]["script_locked_at"],
            "fixed_style_sentence": data["project"].get("fixed_style_sentence", ""),
        }
    )


def command_entity(args) -> None:
    payload: dict = {"name": args.name}
    if getattr(args, "tier", None):
        payload["tier"] = args.tier
    if args.anchors:
        payload["anchors"] = [item.strip() for item in args.anchors.split(",") if item.strip()]
    if args.tone is not None:
        payload["tone_notes"] = args.tone
    if args.ref_audio is not None:
        payload["ref_audio_path"] = args.ref_audio
    if args.master is not None:
        payload["master_asset"] = args.master
    if args.angle_plates:
        payload["angle_plates"] = [item.strip() for item in args.angle_plates.split(",") if item.strip()]
    if args.anchor_asset is not None:
        payload["anchor_asset"] = args.anchor_asset
    if args.states:
        try:
            parsed_states = json.loads(args.states)
        except json.JSONDecodeError as exc:
            raise ManifestError(f"Invalid --states JSON: {exc}") from exc
        if not isinstance(parsed_states, dict):
            raise ManifestError("--states must be a JSON object")
        payload["states"] = parsed_states
    data = upsert_entity(args.slug, args.group, args.entity_id, payload)
    if getattr(args, "lock_voice", False) and args.group == "actors":
        data = lock_actor_voice(args.slug, args.entity_id)
    emit({"status": "upserted", "group": args.group, "entity_id": args.entity_id, "entity": data["entities"][args.group][args.entity_id]})


def command_sync(args) -> None:
    manifest = load_manifest(args.slug)
    units, arcs, entities = parse_document(Path(args.file), extra_macros=build_project_macros(manifest))
    data = sync_units(
        args.slug,
        units,
        arcs,
        entities=entities,
        prune_missing=bool(getattr(args, "prune", False)),
        force_prune_approved=bool(getattr(args, "force_prune_approved", False)),
    )
    emit(
        {
            "status": "synced",
            "units": len(units),
            "arcs": len(arcs),
            "entities": len(entities),
            "total_units": len(data["units"]),
        }
    )


def command_lint(args) -> None:
    result = run_and_persist_lint(
        args.slug,
        mode=args.mode,
        file=args.file,
        unit_id=args.unit,
        layer=args.layer,
        light=bool(getattr(args, "light", False)),
        act=getattr(args, "act", None),
    )
    emit(result, args.json)
    if result["status"] != "PASS":
        raise SystemExit(1)


def command_ingest(args) -> None:
    emit(scan_inbox(args.slug))


def command_attach_markup(args) -> None:
    relative = attach_markup(args.slug, args.unit_id, Path(args.image_path))
    emit({"status": "attached", "file": relative})


def command_review(args) -> None:
    data = set_review(args.slug, args.unit_id, args.status, args.version, args.note, args.fallback_route)
    emit({"status": "updated", "unit": data["units"][args.unit_id]})


def command_serve(args) -> None:
    server = make_server(args.slug, args.host, args.port, auto_port=bool(args.open))
    host, port = server.server_address
    url = f"http://{host}:{port}/"
    label = args.slug or "多剧目工作台"
    print(f"电影暗房已启动（{label}）：{url}", flush=True)
    print("提示：保持本窗口开启，在浏览器中即可看图、拖图入账与挑片；关闭窗口即停止暗房。", flush=True)
    if args.open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def command_status(args) -> None:
    data = load_manifest(args.slug)
    root = project_dir(args.slug)
    ready, blockers = phase4_status(data, project_root=root, act=args.act)
    by_act = phase4_by_act(data, project_root=root)
    units = list(data.get("units", {}).values())
    counts = {
        "approved": sum(1 for u in units if u.get("review_status") == "approved"),
        "revise": sum(1 for u in units if u.get("review_status") == "revise"),
        "fallback": sum(1 for u in units if u.get("review_status") == "fallback"),
        "pending": sum(1 for u in units if u.get("review_status") == "pending"),
    }
    _, _, hero_err = resolve_approved_unit_file(data, "HERO-LOOKDEV", root)
    payload = {
        "project": data["project"],
        "unit_count": len(units),
        "hero_approved": hero_err is None,
        "review_counts": counts,
        "dirty_units": [u["id"] for u in units if u.get("dirty")],
        "phase4_ready": ready,
        "phase4_blockers": blockers,
        "phase4_by_act": by_act,
    }
    if args.act:
        payload["act"] = args.act
    emit(payload)


def command_freshness(args) -> None:
    issues = freshness_issues()
    emit({"status": "PASS" if not issues else "WARN", "issues": issues})


def command_lint_video(args) -> None:
    root = project_dir(args.slug)
    raw_path = Path(args.file)
    target = raw_path if raw_path.is_absolute() or raw_path.exists() else (root / raw_path)
    result = run_and_persist_video_lint(args.slug, target, model_id=args.model, act=args.act)
    emit(result, args.json)
    if result["status"] != "PASS":
        raise SystemExit(1)


def command_video_review(args) -> None:
    data = set_video_review(
        args.slug,
        args.clip_id,
        args.status,
        note=args.note,
        trim_start=args.trim_start,
        trim_end=args.trim_end,
    )
    emit({"status": "updated", "review": data["video_reviews"][args.clip_id.strip().strip("/")]})


def command_select_video_version(args) -> None:
    rec = select_video_clip_version(args.slug, args.clip_id, args.version)
    emit({"status": "selected", "clip": rec}, True)


def command_upscale_2k(args) -> None:
    emit(
        upscale_unit_2k(
            args.slug,
            args.unit_id,
            version=args.version,
            dry_run=bool(args.dry_run),
            flow_project_id=args.flow_project,
        ),
        bool(args.json),
    )


def command_save_breakdown(args) -> None:
    raw = json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
    emit(
        save_breakdown(
            args.slug,
            args.reference_file,
            raw,
            model=args.model or "agent-handoff",
            focus_note=args.focus or "",
        )
    )


def command_workshop_status(args) -> None:
    emit(get_workshop(args.slug))


def command_save_outline(args) -> None:
    raw = json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
    emit(save_outline_direct(args.slug, raw))

def command_confirm_outline(args) -> None:
    emit(confirm_outline_direct(args.slug))

def command_save_script_review(args) -> None:
    raw = json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
    emit(save_semantic_review_direct(args.slug, raw))

def command_save_linkage_review(args) -> None:
    raw = json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
    emit(save_linkage_review(args.slug, raw))


def command_save_script_draft(args) -> None:
    content = Path(args.file).read_text(encoding="utf-8-sig")
    emit(
        save_script_draft_direct(
            args.slug,
            content,
            summary=args.summary or "Agent 提交剧本草稿",
            scope=args.scope or "full",
            append_act=args.append_act,
            accept=bool(args.accept),
        )
    )


def command_init_replica(args) -> None:
    overrides = {
        "style_override": args.style or "",
        "actor_swap": args.actors or "",
        "space_swap": args.space or "",
        "prop_swap": args.props or "",
        "dialogue_policy": args.dialogue_policy or "keep",
    }
    emit(
        create_replica(
            args.slug,
            args.reference_file,
            profile=args.profile,
            note=args.note or "",
            overrides=overrides,
            selected_direction_id=args.direction or "",
            decision_selections=json.loads(Path(args.decisions_file).read_text(encoding="utf-8-sig")) if args.decisions_file else None,
            confirm=bool(args.confirm),
        )
    )


def command_replica_status(args) -> None:
    emit(get_replica(args.slug) or {"enabled": False})


def command_save_treatments(args) -> None:
    raw = json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
    emit({"status": "saved", "treatments": save_treatment_proposals(args.slug, raw)})


def command_select_treatment(args) -> None:
    emit(select_treatment(args.slug, args.proposal_id, mix_note=args.mix_note or ""))


def command_brief(args) -> None:
    result = build_stage_brief(args.slug, role=args.role, act=args.act)
    if args.json:
        emit(result, as_json=True)
    else:
        print(result["brief_md"])


def command_run_flow(args) -> None:
    emit(
        run_flow_batch(
            args.slug,
            unit_ids=args.units,
            layer=args.layer,
            act=args.act,
            count=args.count,
            upscale_2k=bool(args.upscale_2k),
            dry_run=bool(args.dry_run),
            flow_project_id=args.flow_project,
            edit_from=args.edit_from,
            thinking_level=args.thinking_level,
        ),
        bool(args.json),
    )


def command_run_dreamina(args) -> None:
    emit(
        run_dreamina_batch(
            args.slug,
            args.file,
            act=args.act,
            model=args.model,
            resolution=args.resolution,
            quote_only=bool(args.quote_only),
            confirm_ceiling=args.confirm_ceiling,
            canvas_id=args.canvas_id,
            live_quote=bool(args.live_quote),
            force_resubmit=bool(args.force_resubmit),
            strict_ratio=bool(args.strict_ratio),
            dry_run=bool(args.dry_run),
        ),
        bool(args.json),
    )


def command_extract_tail(args) -> None:
    emit(
        extract_video_tail_frame(
            args.slug,
            args.clip,
            args.unit,
            allow_deep_chain=bool(args.allow_deep_chain),
        ),
        True,
    )


def command_extract_voice(args) -> None:
    emit(
        extract_actor_voice_anchor(
            args.slug,
            args.clip,
            args.actor,
            start_sec=args.start,
            duration_sec=args.dur,
            strict_qa=bool(args.strict_qa),
        ),
        True,
    )


def command_inspect_video(args) -> None:
    root = project_dir(args.slug)
    rel_clip = args.clip.replace("\\", "/")
    clip_path = sandbox_path(root, rel_clip)
    res = inspect_video_clip(
        clip_path,
        expected_dur=args.expected_dur,
        expect_dialogue=bool(args.expect_dialogue),
        shot_type=getattr(args, "shot_type", "normal"),
        allow_black_end=bool(getattr(args, "allow_black_end", False)),
    )
    qa_sheet_rel: str | None = None
    qa_target = args.qa_out
    if not qa_target and getattr(args, "with_sheet", False):
        qa_target = f"{clip_path.parent.relative_to(root).as_posix()}/{clip_path.stem}_qa.jpg"
    if qa_target:
        qa_path = sandbox_path(root, qa_target.replace("\\", "/"))
        clip_label = f"{clip_path.parent.name}/{clip_path.stem}" if clip_path.parent != root else clip_path.stem
        res["qa_sheet"] = build_video_qa_sheet(clip_path, qa_path, frames=args.frames, clip_label=clip_label)
        if qa_path.is_file():
            qa_sheet_rel = qa_path.relative_to(root).as_posix()
    if not getattr(args, "no_persist", False):
        if rel_clip.startswith("out/"):
            sub = rel_clip[len("out/"):]
            clip_id = str(Path(sub).with_suffix("")).replace("\\", "/")
        else:
            clip_id = clip_path.stem
        res["persisted"] = save_video_qa(args.slug, clip_id, res, qa_sheet=qa_sheet_rel)
    emit(res, bool(args.json))


def command_qa_tag(args) -> None:
    tags = [t.strip() for t in str(args.tags or "").split(",") if t.strip()]
    rec = set_unit_qa_tags(args.slug, args.unit_id, args.version, tags, note=args.note or "", verdict=args.verdict)
    emit({"status": "updated", "unit_id": args.unit_id, "record": rec}, True)


def command_scaffold_video(args) -> None:
    res = scaffold_video_script(args.slug, act=args.act, model_id=args.model, overwrite=bool(args.overwrite))
    emit(res, bool(args.json))


def command_assemble(args) -> None:
    emit(
        assemble_episode(
            args.slug,
            act=args.act,
            clips=args.clips,
            bgm_path=args.bgm,
            bgm_volume=args.bgm_volume,
            ending_card=args.ending_card or "",
            ending_subtext=args.ending_subtext or "",
            burn_subtitles=bool(args.burn_subtitles),
            export_jianying=not bool(args.no_jianying),
            draft_name=args.draft_name,
            draft_root=args.draft_root,
            allow_overwrite_draft=bool(args.allow_overwrite_draft),
            allow_draft_preview=bool(args.draft_preview),
        ),
        bool(args.json),
    )


def command_inherit_base(args) -> None:
    data = inherit_visual_base(args.slug, args.from_project)
    emit({"status": "inherited", "slug": args.slug, "inherited_from": args.from_project, "units": len(data.get("units") or {})}, True)


def command_trial_archive(args) -> None:
    data = archive_trial_act(args.slug)
    emit({"status": "archived", "trial_acts": data.get("trial_acts")}, True)


def command_trial_promote(args) -> None:
    data = promote_trial_unit(args.slug, args.unit_id, args.target_act, new_unit_id=args.new_unit_id, new_shot_id=args.new_shot_id)
    emit({"status": "promoted", "src_unit": data["units"].get(args.unit_id), "units": len(data.get("units") or {})}, True)


def command_video_blind_audit(args) -> None:
    data = set_video_blind_audit(
        args.slug,
        args.file,
        args.status,
        act=args.act,
        notes=args.notes or "",
        reviewer=args.reviewer or "independent-auditor",
    )
    emit({"status": "recorded", "video_blind_audits": data.get("video_blind_audits")}, True)


def command_reopen_delivery(args) -> None:
    rec = open_delivery_revision(
        args.slug,
        args.act,
        args.reason,
        preserve_continuity_baseline=not bool(args.update_continuity),
    )
    emit({"status": "revising", "delivery": rec}, True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NB-AI-VEDIO local production studio")
    sub = parser.add_subparsers(dest="command", required=True)

    item = sub.add_parser("init", help="create a creator project")
    item.add_argument("slug")
    item.add_argument("--title", required=True)
    item.add_argument("--platform", default="douyin-9x16")
    item.add_argument("--budget-track", default="free_preview", choices=["free_preview", "paid_hq"])
    item.add_argument("--genre-track", default="boutique_short", choices=["boutique_short", "serial_drama"])
    item.add_argument("--style-mode", default="realistic", choices=["realistic", "comic"])
    item.add_argument("--image-model", default=None)
    item.add_argument("--video-model", default="seedance-2.5")
    item.add_argument("--inherit-from", default=None, help="optional source project slug to inherit Gate-2 visual & voice base")
    item.set_defaults(func=command_init)

    item = sub.add_parser("set-project", help="update project default image/video model, platform, or tracks")
    item.add_argument("slug")
    item.add_argument("--image-model", default=None)
    item.add_argument("--video-model", default=None)
    item.add_argument("--platform", default=None)
    item.add_argument("--budget-track", default=None, choices=["free_preview", "paid_hq"])
    item.add_argument("--genre-track", default=None, choices=["boutique_short", "serial_drama"])
    item.add_argument("--style-mode", default=None, choices=["realistic", "comic"])
    item.set_defaults(func=command_set_project)

    item = sub.add_parser("doctor", help="check Python, ffmpeg, external CLIs, proxy reachability, and project SSOT")
    item.add_argument("slug", nargs="?", default=None)
    item.add_argument("--offline", action="store_true", help="skip TCP proxy reachability probes")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_doctor)

    item = sub.add_parser("qa-sheet", help="build labeled visual QA contact or 50%% alpha overlay alignment sheet (Windows PowerShell System.Drawing only)")
    item.add_argument("--spec", default=None, help="JSON spec file describing tiles and layout")
    item.add_argument("--out", default=None, help="output .jpg or .png path")
    item.add_argument("--images", nargs="+", default=None, help="input image paths in quick mode")
    item.add_argument("--labels", nargs="+", default=None, help="optional labels matching --images")
    item.add_argument("--base", default=None, help="optional master/plate base image for 50%% overlay comparison")
    item.add_argument("--overlay-only", action="store_true", help="when --base is set, emit only overlay tiles")
    item.add_argument("--title", default="", help="header title on the sheet")
    item.add_argument("--cols", type=int, default=None, help="grid columns (default 2)")
    item.add_argument("--tile-w", type=int, default=None, help="tile width in pixels (default 900)")
    item.add_argument("--tile-h", type=int, default=None, help="tile height in pixels (default 506)")
    item.add_argument("--no-grid", action="store_true", help="disable 4x4 cyan alignment grid on overlay tiles")
    item.add_argument("--mode", default="auto", choices=["auto", "overlay", "side_by_side"], help="explicitly select 50%% overlay or pure side-by-side contact sheet")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_qa_sheet)

    item = sub.add_parser("lock-script", help="lock a non-empty script pack")
    item.add_argument("slug")
    item.add_argument("--fixed-style", default=None, help="optional explicit whole-film fixed style sentence")
    item.set_defaults(func=command_lock)

    item = sub.add_parser("entity", help="register or update an actor, space, or prop entity")
    item.add_argument("slug")
    item.add_argument("group", choices=["actors", "spaces", "props"])
    item.add_argument("entity_id")
    item.add_argument("--name", required=True)
    item.add_argument("--tier", default=None, choices=["A", "B"])
    item.add_argument("--anchors", help="comma-separated actor anchor unit IDs")
    item.add_argument("--tone", help="voice tone description for actors")
    item.add_argument("--ref-audio", help="optional local reference audio path for actors")
    item.add_argument("--lock-voice", action="store_true", help="lock actor voice profile at Gate 2")
    item.add_argument("--master", help="space master asset unit ID")
    item.add_argument("--angle-plates", help="comma-separated space angle plate unit IDs")
    item.add_argument("--anchor-asset", help="prop reference asset unit ID")
    item.add_argument("--states", help='prop state mapping JSON, e.g. \'{"S0":"lit","S1":"off"}\'')
    item.set_defaults(func=command_entity)

    item = sub.add_parser("sync", help="incrementally sync storyboard units, arcs, and entities")
    item.add_argument("slug")
    item.add_argument("--file", required=True)
    item.add_argument("--prune", action="store_true", help="remove stale unapproved shots absent from synced act")
    item.add_argument("--force-prune-approved", action="store_true", help="also allow removing previously approved shots")
    item.set_defaults(func=command_sync)

    item = sub.add_parser("lint", help="run deterministic P0 and advisory P1 gates")
    item.add_argument("slug")
    item.add_argument("--file")
    item.add_argument("--mode", default="ready", choices=["ready", "plan"])
    item.add_argument("--layer", choices=["entity", "hero", "shot"])
    item.add_argument("--unit", help="lint only a specific unit ID")
    item.add_argument("--light", action="store_true", help="run 1-min zero-credit light cross-shot hard scan")
    item.add_argument("--act", default=None, help="optional act filter for --light scan")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_lint)

    item = sub.add_parser("lint-video", help="run deterministic Stage-4 video prompt gates on shots/E01.md")
    item.add_argument("slug")
    item.add_argument("--file", default="shots/E01.md")
    item.add_argument("--act", default=None, help="target act/episode id (e.g. 01) for scoped Phase-4 unlock check")
    item.add_argument("--model", help="override video model id (e.g. seedance-2.5 or seedance-2.0)")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_lint_video)

    item = sub.add_parser("ingest", help="scan the project inbox")
    item.add_argument("slug")
    item.set_defaults(func=command_ingest)

    item = sub.add_parser("attach-markup", help="attach a scribble image")
    item.add_argument("slug")
    item.add_argument("unit_id")
    item.add_argument("image_path")
    item.set_defaults(func=command_attach_markup)

    item = sub.add_parser("review", help="record an approved/revise/fallback decision")
    item.add_argument("slug")
    item.add_argument("unit_id")
    item.add_argument("--status", required=True, choices=["approved", "revise", "fallback"])
    item.add_argument("--version")
    item.add_argument("--note", default="")
    item.add_argument("--fallback-route", choices=["scribble", "gflow-nano-banana", "nano-banana-3", "seedream-5.5", "nano-banana-2.1", "chatgpt-image", "bridge-to-seedream"])
    item.set_defaults(func=command_review)

    item = sub.add_parser("video-review", help="record an approved/revise/reshoot decision for a video clip or final")
    item.add_argument("slug")
    item.add_argument("clip_id")
    item.add_argument("--status", required=True, choices=["pending", "approved", "revise", "reshoot"])
    item.add_argument("--note", default="")
    item.add_argument("--trim-start", type=float, default=None, help="optional lossless trim start in seconds")
    item.add_argument("--trim-end", type=float, default=None, help="optional lossless trim end in seconds")
    item.set_defaults(func=command_video_review)

    item = sub.add_parser("select-video-version", help="switch the selected take version (e.g. v1/v2) for a video segment")
    item.add_argument("slug")
    item.add_argument("clip_id")
    item.add_argument("--version", required=True)
    item.set_defaults(func=command_select_video_version)

    item = sub.add_parser("serve", help="start the local darkroom workbench (multi-project hub or specific slug)")
    item.add_argument("slug", nargs="?", default=None)
    item.add_argument("--host", default="127.0.0.1")
    item.add_argument("--port", type=int, default=8765)
    item.add_argument("--open", action="store_true", help="auto-pick free port if busy and open default browser")
    item.set_defaults(func=command_serve)

    item = sub.add_parser("status", help="show production-gate status")
    item.add_argument("slug")
    item.add_argument("--act", default=None, help="check Phase-4 unlock status for a single act/episode (e.g. 01)")
    item.set_defaults(func=command_status)

    item = sub.add_parser("check-freshness", help="check registry verification dates")
    item.set_defaults(func=command_freshness)

    item = sub.add_parser("save-breakdown", help="validate and dual-save 5-module reference breakdown JSON & Markdown")
    item.add_argument("slug")
    item.add_argument("reference_file", help="project-relative path like reference/sample.mp4")
    item.add_argument("--json-file", required=True, help="path to structured 5-module breakdown JSON")
    item.add_argument("--model", default="agent-handoff", help="model or agent label")
    item.add_argument("--focus", default="", help="optional breakdown focus note")
    item.set_defaults(func=command_save_breakdown)

    item = sub.add_parser("workshop-status", help="inspect 3-step Script Workshop state, versions, and handoff prompts")
    item.add_argument("slug")
    item.set_defaults(func=command_workshop_status)

    item = sub.add_parser("save-outline", help="save Step 2 structured story outline JSON into Script Workshop")
    item.add_argument("slug")
    item.add_argument("--json-file", required=True, help="path to structured outline JSON")
    item.set_defaults(func=command_save_outline)

    item = sub.add_parser("confirm-outline", help="record explicit creator confirmation of Step 2 story outline")
    item.add_argument("slug")
    item.set_defaults(func=command_confirm_outline)

    item = sub.add_parser("save-script-review", help="save Entry A 9-dimension semantic script quality review JSON")
    item.add_argument("slug")
    item.add_argument("--json-file", required=True)
    item.set_defaults(func=command_save_script_review)

    item = sub.add_parser("save-linkage-review", help="save 9-dimension adaptation linkage semantic review JSON")
    item.add_argument("slug")
    item.add_argument("--json-file", required=True)
    item.set_defaults(func=command_save_linkage_review)

    item = sub.add_parser("save-script-draft", help="validate and publish a Step 3 script draft (or append new act)")
    item.add_argument("slug")
    item.add_argument("--file", required=True, help="path to Markdown screenplay draft")
    item.add_argument("--summary", default="", help="version summary note")
    item.add_argument("--scope", default="full", help="revision scope (full, style, cast_space, act:01, adaptation_table)")
    item.add_argument("--append-act", default=None, help="append as act N>=2 when script is already locked")
    item.add_argument("--accept", action="store_true", help="immediately write into 01_script_pack.md after P0 check")
    item.set_defaults(func=command_save_script_draft)

    item = sub.add_parser("init-replica", help="save pure-text AI reference replica intent & reference shot index")
    item.add_argument("slug")
    item.add_argument("reference_file", help="project-relative path like reference/sample.mp4")
    item.add_argument("--profile", default="faithful", choices=["faithful", "reskin"])
    item.add_argument("--note", default="", help="director note on what to keep, emphasize, or tweak")
    item.add_argument("--style", default="", help="reskin visual style override")
    item.add_argument("--actors", default="", help="reskin character override")
    item.add_argument("--space", default="", help="reskin space override")
    item.add_argument("--props", default="", help="reskin core prop override")
    item.add_argument("--dialogue-policy", default="keep", choices=["keep", "rewrite_same_beat", "silent"])
    item.add_argument("--direction", default="")
    item.add_argument("--decisions-file", default="")
    item.add_argument("--confirm", action="store_true")
    item.set_defaults(func=command_init_replica)

    item = sub.add_parser("replica-status", help="inspect active pure-text 1:1 reference replica contract")
    item.add_argument("slug")
    item.set_defaults(func=command_replica_status)

    item = sub.add_parser("save-treatments", help="save 2-4 Show-Don't-Ask director visual/audio treatment proposals")
    item.add_argument("slug")
    item.add_argument("--json-file", required=True)
    item.set_defaults(func=command_save_treatments)

    item = sub.add_parser("select-treatment", help="select a director treatment proposal and lock style/music palette")
    item.add_argument("slug")
    item.add_argument("proposal_id")
    item.add_argument("--mix-note", default="")
    item.set_defaults(func=command_select_treatment)

    item = sub.add_parser("brief", help="generate a compact role-scoped context brief (<4k tokens)")
    item.add_argument("slug")
    item.add_argument("--role", default="director", choices=["director", "motion", "gatekeeper"])
    item.add_argument("--act", default=None)
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_brief)

    item = sub.add_parser("run-flow", help="built-in Google Flow multi-candidate image runner")
    item.add_argument("slug")
    item.add_argument("--units", nargs="+", default=None)
    item.add_argument("--layer", choices=["entity", "hero", "shot"], default=None)
    item.add_argument("--act", default=None)
    item.add_argument("--count", type=int, default=None)
    item.add_argument("--upscale-2k", action="store_true")
    item.add_argument("--flow-project", default=None)
    item.add_argument("--edit-from", default=None, help="in-place i2i edit from an existing version of the same unit (e.g. v1 or latest)")
    item.add_argument("--thinking-level", choices=["minimal", "medium", "high"], default=None, help="Nano Banana thinking level (defaults to high)")
    item.add_argument("--dry-run", action="store_true")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_run_flow)

    item = sub.add_parser("upscale-2k", help="post-approval 2K upscale strictly for the creator-selected approved version")
    item.add_argument("slug")
    item.add_argument("unit_id")
    item.add_argument("--version", default=None)
    item.add_argument("--flow-project", default=None)
    item.add_argument("--dry-run", action="store_true")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_upscale_2k)

    item = sub.add_parser("run-dreamina", help="built-in Dreamina video batch runner with quote gate")
    item.add_argument("slug")
    item.add_argument("--file", default="shots/E01.md")
    item.add_argument("--act", default=None)
    item.add_argument("--model", default=None)
    item.add_argument("--resolution", default=None, choices=["480p", "720p", "1080p"])
    item.add_argument("--quote-only", action="store_true")
    item.add_argument("--confirm-ceiling", type=int, default=None)
    item.add_argument("--canvas-id", default=None)
    item.add_argument("--live-quote", action="store_true")
    item.add_argument("--force-resubmit", action="store_true", help="ignore completed/inflight resume guard and submit a new take")
    item.add_argument("--strict-ratio", action="store_true", help="block cross-aspect-ratio reference images instead of warning")
    item.add_argument("--dry-run", action="store_true")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_run_dreamina)

    item = sub.add_parser("extract-tail", help="zero-cost smart extract last clean frame from an approved clip as next-unit anchor")
    item.add_argument("slug")
    item.add_argument("clip")
    item.add_argument("--unit", required=True)
    item.add_argument("--allow-deep-chain", action="store_true", help="override 2-generation tail relay guardrail")
    item.set_defaults(func=command_extract_tail)

    item = sub.add_parser("extract-voice", help="zero-cost extract 3-5s WAV voice anchor from an approved clip with QA & backup")
    item.add_argument("slug")
    item.add_argument("clip")
    item.add_argument("--actor", required=True)
    item.add_argument("--start", type=float, default=0.0)
    item.add_argument("--dur", type=float, default=4.0)
    item.add_argument("--strict-qa", action="store_true", help="reject near-silent or clipping audio instead of warning")
    item.set_defaults(func=command_extract_voice)

    item = sub.add_parser("inspect-video", help="run zero-false-positive math QA on a video clip")
    item.add_argument("slug")
    item.add_argument("clip")
    item.add_argument("--qa-out", default=None)
    item.add_argument("--frames", type=int, default=6)
    item.add_argument("--expected-dur", type=float, default=None)
    item.add_argument("--expect-dialogue", action="store_true")
    item.add_argument("--shot-type", default="normal", choices=["normal", "noir_dark", "static_reaction"])
    item.add_argument("--allow-black-end", action="store_true")
    item.add_argument("--with-sheet", action="store_true", help="auto-save 6-frame labeled video QA sheet beside the clip")
    item.add_argument("--no-persist", action="store_true")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_inspect_video)

    item = sub.add_parser("qa-tag", help="persist Pixel QA tags and verdict onto a specific unit version")
    item.add_argument("slug")
    item.add_argument("unit_id")
    item.add_argument("--version", required=True)
    item.add_argument("--verdict", default="pass", choices=["pass", "warn", "fail"])
    item.add_argument("--tags", default="", help="comma-separated defect/QA tags")
    item.add_argument("--note", default="")
    item.set_defaults(func=command_qa_tag)

    item = sub.add_parser("scaffold-video", help="auto-generate Stage-4 shots/EXX.md skeleton from Stage-1 units & Gate-2 voices")
    item.add_argument("slug")
    item.add_argument("--act", default="01")
    item.add_argument("--model", default=None)
    item.add_argument("--overwrite", action="store_true")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_scaffold_video)

    item = sub.add_parser("assemble", help="assemble playable master MP4 + SRT + Jianying VIP spotting sheet + draft")
    item.add_argument("slug")
    item.add_argument("--act", default="01")
    item.add_argument("--clips", nargs="+", default=None)
    item.add_argument("--bgm", default=None, help="optional local free audio file for ducked BGM mix")
    item.add_argument("--bgm-volume", type=float, default=0.25)
    item.add_argument("--ending-card", default="")
    item.add_argument("--ending-subtext", default="")
    item.add_argument("--burn-subtitles", action="store_true", help="optional hard-burn SRT subtitles into master MP4")
    item.add_argument("--draft-name", default=None)
    item.add_argument("--draft-root", default=None, help="optional custom Jianying draft directory")
    item.add_argument("--allow-overwrite-draft", action="store_true", help="allow overwriting an existing Jianying draft of the same name")
    item.add_argument("--no-jianying", action="store_true")
    item.add_argument("--draft-preview", action="store_true", help="skip Gate-4 review lock to output a non-delivered preview MP4")
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=command_assemble)

    item = sub.add_parser("inherit-base", help="inherit Gate-2 approved visual & voice base from another project")
    item.add_argument("slug")
    item.add_argument("--from", dest="from_project", required=True)
    item.set_defaults(func=command_inherit_base)

    item = sub.add_parser("trial-archive", help="archive act 00 trial shots so they do not affect formal stats")
    item.add_argument("slug")
    item.set_defaults(func=command_trial_archive)

    item = sub.add_parser("trial-promote", help="promote an approved act 00 trial shot unit to a formal act")
    item.add_argument("slug")
    item.add_argument("unit_id")
    item.add_argument("--act", dest="target_act", required=True)
    item.add_argument("--new-unit-id", default=None)
    item.add_argument("--new-shot-id", default=None)
    item.set_defaults(func=command_trial_promote)

    item = sub.add_parser("video-blind-audit", help="record independent Stage-4 blind-audit result for a video script")
    item.add_argument("slug")
    item.add_argument("--file", default="shots/E01.md")
    item.add_argument("--act", default=None)
    item.add_argument("--status", required=True, choices=["PASS", "FAIL"])
    item.add_argument("--notes", default="")
    item.add_argument("--reviewer", default="independent-auditor")
    item.set_defaults(func=command_video_blind_audit)

    item = sub.add_parser("reopen-delivery", help="reopen a sealed Gate-4 episode delivery into controlled revision")
    item.add_argument("slug")
    item.add_argument("--act", default="01")
    item.add_argument("--reason", required=True)
    item.add_argument("--update-continuity", action="store_true", help="allow updating cross-episode continuity baseline on re-delivery")
    item.set_defaults(func=command_reopen_delivery)

    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        args.func(args)
        return 0
    except (ManifestError, ParseError, RegistryError, RuntimeError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
