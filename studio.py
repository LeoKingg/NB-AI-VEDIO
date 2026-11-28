#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import webbrowser
from copy import deepcopy
from pathlib import Path

from engine.ingest import attach_markup, scan_inbox
from engine.linter import lint_manifest, summary
from engine.manifest import (
    ManifestError,
    init_project,
    load_manifest,
    lock_script,
    phase4_by_act,
    phase4_status,
    project_dir,
    resolve_approved_unit_file,
    save_manifest,
    set_review,
    set_video_review,
    sync_units,
    upsert_entity,
)
from engine.parser import ParseError, parse_document
from engine.post import render_subs_check_sheet, render_title_card
from engine.ref_intake import intake_reference
from engine.reference_analysis import bind_current_chat, prepare_evidence_for_reference
from engine.reference_breakdown import save_breakdown
from engine.reference_replica import create_replica, get_replica
from engine.registry import RegistryError, freshness_issues
from engine.script_workshop import get_workshop, save_outline_direct, save_script_draft_direct
from engine.server import export_artifact, export_bundle, export_html, make_server
from engine.video_linter import lint_video_file


def emit(data, as_json: bool = False) -> None:
    if as_json or isinstance(data, (dict, list)):
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(data)


def command_init(args) -> None:
    data = init_project(args.slug, args.title, args.platform, args.image_model, video_model=args.video_model)
    emit({"status": "created", "project": data["project"]})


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
    emit({"status": "upserted", "group": args.group, "entity_id": args.entity_id, "entity": data["entities"][args.group][args.entity_id]})


def command_sync(args) -> None:
    units, arcs, entities = parse_document(Path(args.file))
    data = sync_units(args.slug, units, arcs, entities=entities)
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
    data = load_manifest(args.slug)
    persist = True
    if args.file:
        units, arcs, entities = parse_document(Path(args.file))
        if data["project"].get("script_locked"):
            data = sync_units(args.slug, units, arcs, entities=entities)
        else:
            # Preview-lint unlocked storyboard in memory without writing to manifest.
            persist = False
            preview = deepcopy(data)
            for ent in entities:
                group = ent.get("group")
                if group in preview["entities"]:
                    preview["entities"][group][ent["id"]] = ent
            for unit in units:
                preview["units"][unit["id"]] = unit
            data = preview

    selected_ids: set[str] | None = None
    if args.unit:
        selected_ids = {args.unit}
    elif args.layer:
        selected_ids = {uid for uid, u in data.get("units", {}).items() if u.get("layer") == args.layer}

    findings = lint_manifest(
        data,
        project_root=project_dir(args.slug),
        mode=args.mode,
        unit_ids=selected_ids,
    )
    result = summary(findings)
    if persist:
        has_global_p0 = any(finding.level == "P0" and not finding.unit_id for finding in findings)
        p0_by_unit = {finding.unit_id for finding in findings if finding.level == "P0" and finding.unit_id}
        target_ids = selected_ids if selected_ids is not None else set(data.get("units", {}).keys())
        for unit_id in target_ids:
            if unit_id in data.get("units", {}):
                if args.mode == "ready":
                    data["units"][unit_id]["lint_status"] = "FAIL" if (has_global_p0 or unit_id in p0_by_unit) else "PASS"
                elif has_global_p0 or unit_id in p0_by_unit:
                    # Planning mode never promotes lint_status to PASS (prevents bypassing phase4_ready).
                    data["units"][unit_id]["lint_status"] = "FAIL"
        data["last_lint"] = {"mode": args.mode, **result}
        save_manifest(args.slug, data)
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
    if os.name == "nt" and not shutil.which("ffmpeg") and os.environ.get("LOCALAPPDATA"):
        ffmpeg_dir = Path(os.environ["LOCALAPPDATA"]) / "NB-AI-VEDIO" / "bin"
        if (ffmpeg_dir / "ffmpeg.exe").is_file():
            os.environ["PATH"] = str(ffmpeg_dir) + os.pathsep + os.environ.get("PATH", "")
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


def command_bind_chat(args) -> None:
    bind_current_chat()
    emit({"status": "bound", "message": "暗房将使用这条 Codex 对话所选的模型拆解原片。"})


def command_export(args) -> None:
    emit({"status": "exported", "file": str(export_html(args.slug))})


def command_export_bundle(args) -> None:
    path = export_bundle(args.slug)
    emit({"status": "exported", "file": str(path), "size_bytes": path.stat().st_size})


def command_export_artifact(args) -> None:
    emit(export_artifact(args.slug, out_path=args.out, include_final_video=not args.no_video))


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
    data = load_manifest(args.slug)
    root = project_dir(args.slug)
    raw_path = Path(args.file)
    target = raw_path if raw_path.is_absolute() or raw_path.exists() else (root / raw_path)
    result = lint_video_file(target, model_id=args.model, project_root=root, manifest=data, act=args.act)
    data["last_video_lint"] = result
    data.setdefault("video_lint_by_file", {})[result.get("file", str(raw_path))] = result
    save_manifest(args.slug, data)
    emit(result, args.json)
    if result["status"] != "PASS":
        raise SystemExit(1)


def command_video_review(args) -> None:
    data = set_video_review(args.slug, args.clip_id, args.status, note=args.note)
    emit({"status": "updated", "review": data["video_reviews"][args.clip_id.strip().strip("/")]})


def command_post_title(args) -> None:
    root = project_dir(args.slug)
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = root / out_path
    check_path = None
    if args.check_image:
        cp = Path(args.check_image)
        check_path = cp if cp.is_absolute() else (root / cp)
    w_str, _, h_str = str(args.size).lower().partition("x")
    width, height = int(w_str), int(h_str)
    result = render_title_card(
        out_path,
        args.title,
        lines=args.line or [],
        duration=args.duration,
        width=width,
        height=height,
        fps=args.fps,
        font=args.font,
        check_image_path=check_path,
    )
    emit(result)


def command_post_subs_check(args) -> None:
    root = project_dir(args.slug)
    vid = Path(args.video)
    if not vid.is_absolute() and not vid.exists():
        vid = root / vid
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = root / out_path
    srt_path = None
    if args.srt:
        sp = Path(args.srt)
        srt_path = sp if sp.is_absolute() or sp.exists() else (root / sp)
    ts_list = [float(x) for x in (args.timestamps or "").split(",") if x.strip()] or None
    result = render_subs_check_sheet(
        vid,
        out_path,
        srt_path=srt_path,
        timestamps=ts_list,
        cols=args.cols,
    )
    emit(result)


def command_intake_ref(args) -> None:
    emit(intake_reference(args.slug, Path(args.video_path), args.threshold, args.interval))


def command_prepare_ref(args) -> None:
    transcript = Path(args.transcript_file).read_text(encoding="utf-8-sig") if args.transcript_file else ""
    srt_text = Path(args.srt_file).read_text(encoding="utf-8-sig") if args.srt_file else ""
    emit(
        prepare_evidence_for_reference(
            args.slug,
            args.reference_file,
            focus_note=args.focus or "",
            transcript=transcript,
            srt_text=srt_text,
            enable_local_asr=not args.no_asr,
        )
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
            overrides=overrides,
            accept=not args.draft_only,
        )
    )


def command_replica_status(args) -> None:
    emit(get_replica(args.slug) or {"enabled": False})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NB-AI-VEDIO local production studio")
    sub = parser.add_subparsers(dest="command", required=True)

    item = sub.add_parser("init", help="create a creator project")
    item.add_argument("slug")
    item.add_argument("--title", required=True)
    item.add_argument("--platform", default="douyin-9x16")
    item.add_argument("--image-model", default="seedream-5.5")
    item.add_argument("--video-model", default="seedance-2.5")
    item.set_defaults(func=command_init)

    item = sub.add_parser("lock-script", help="lock a non-empty script pack")
    item.add_argument("slug")
    item.add_argument("--fixed-style", default=None, help="optional explicit whole-film fixed style sentence")
    item.set_defaults(func=command_lock)

    item = sub.add_parser("entity", help="register or update an actor, space, or prop entity")
    item.add_argument("slug")
    item.add_argument("group", choices=["actors", "spaces", "props"])
    item.add_argument("entity_id")
    item.add_argument("--name", required=True)
    item.add_argument("--anchors", help="comma-separated actor anchor unit IDs")
    item.add_argument("--tone", help="voice tone description for actors")
    item.add_argument("--ref-audio", help="optional local reference audio path for actors")
    item.add_argument("--master", help="space master asset unit ID")
    item.add_argument("--angle-plates", help="comma-separated space angle plate unit IDs")
    item.add_argument("--anchor-asset", help="prop reference asset unit ID")
    item.add_argument("--states", help='prop state mapping JSON, e.g. \'{"S0":"lit","S1":"off"}\'')
    item.set_defaults(func=command_entity)

    item = sub.add_parser("sync", help="incrementally sync storyboard units, arcs, and entities")
    item.add_argument("slug")
    item.add_argument("--file", required=True)
    item.set_defaults(func=command_sync)

    item = sub.add_parser("lint", help="run deterministic P0 and advisory P1 gates")
    item.add_argument("slug")
    item.add_argument("--file")
    item.add_argument("--mode", default="ready", choices=["ready", "plan"])
    item.add_argument("--layer", choices=["entity", "hero", "shot"])
    item.add_argument("--unit", help="lint only a specific unit ID")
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
    item.add_argument("--fallback-route", choices=["scribble", "nano-banana-2.1", "chatgpt-image", "bridge-to-seedream"])
    item.set_defaults(func=command_review)

    item = sub.add_parser("video-review", help="record an approved/revise/reshoot decision for a video clip or final")
    item.add_argument("slug")
    item.add_argument("clip_id")
    item.add_argument("--status", required=True, choices=["pending", "approved", "revise", "reshoot"])
    item.add_argument("--note", default="")
    item.set_defaults(func=command_video_review)

    item = sub.add_parser("serve", help="start the local darkroom workbench (multi-project hub or specific slug)")
    item.add_argument("slug", nargs="?", default=None)
    item.add_argument("--host", default="127.0.0.1")
    item.add_argument("--port", type=int, default=8765)
    item.add_argument("--open", action="store_true", help="auto-pick free port if busy and open default browser")
    item.set_defaults(func=command_serve)

    item = sub.add_parser("bind-chat", help="use the calling Codex conversation's model for reference analysis")
    item.set_defaults(func=command_bind_chat)

    item = sub.add_parser("export-html", help="export a read-only offline workbench")
    item.add_argument("slug")
    item.set_defaults(func=command_export)

    item = sub.add_parser("export-bundle", help="export a self-contained portable offline review ZIP bundle")
    item.add_argument("slug")
    item.set_defaults(func=command_export_bundle)

    item = sub.add_parser("export-artifact", help="export a single-file self-contained interactive Darkroom HTML artifact (optional remote fallback)")
    item.add_argument("slug")
    item.add_argument("--out", default=None, help="optional destination .html path")
    item.add_argument("--no-video", action="store_true", help="skip embedding final MP4 preview")
    item.set_defaults(func=command_export_artifact)

    item = sub.add_parser("status", help="show production-gate status")
    item.add_argument("slug")
    item.add_argument("--act", default=None, help="check Phase-4 unlock status for a single act/episode (e.g. 01)")
    item.set_defaults(func=command_status)

    item = sub.add_parser("check-freshness", help="check registry verification dates")
    item.set_defaults(func=command_freshness)

    item = sub.add_parser("intake-ref", help="extract a reference-video contact sheet")
    item.add_argument("slug")
    item.add_argument("video_path")
    item.add_argument("--threshold", type=float, default=0.35)
    item.add_argument("--interval", type=float, default=2.0)
    item.set_defaults(func=command_intake_ref)

    item = sub.add_parser("prepare-ref", help="extract shot-cut frames, contact sheets, and audio/subtitle evidence")
    item.add_argument("slug")
    item.add_argument("reference_file", help="project-relative path like reference/sample.mp4")
    item.add_argument("--transcript-file", default=None, help="optional plain-text transcript file")
    item.add_argument("--srt-file", default=None, help="optional SRT subtitle file")
    item.add_argument("--focus", default="", help="optional breakdown focus note")
    item.add_argument("--no-asr", action="store_true", help="skip optional local ASR detection")
    item.set_defaults(func=command_prepare_ref)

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

    item = sub.add_parser("save-script-draft", help="validate and publish a Step 3 script draft (or append new act)")
    item.add_argument("slug")
    item.add_argument("--file", required=True, help="path to Markdown screenplay draft")
    item.add_argument("--summary", default="", help="version summary note")
    item.add_argument("--scope", default="full", help="revision scope (full, style, cast_space, act:01, adaptation_table)")
    item.add_argument("--append-act", default=None, help="append as act N>=2 when script is already locked")
    item.add_argument("--accept", action="store_true", help="immediately write into 01_script_pack.md after P0 check")
    item.set_defaults(func=command_save_script_draft)

    item = sub.add_parser("init-replica", help="create a pure-text 1:1 reference replica contract and compile screenplay")
    item.add_argument("slug")
    item.add_argument("reference_file", help="project-relative path like reference/sample.mp4")
    item.add_argument("--profile", default="faithful", choices=["faithful", "reskin"])
    item.add_argument("--style", default="", help="reskin visual style override")
    item.add_argument("--actors", default="", help="reskin character override")
    item.add_argument("--space", default="", help="reskin space override")
    item.add_argument("--props", default="", help="reskin core prop override")
    item.add_argument("--dialogue-policy", default="keep", choices=["keep", "rewrite_same_beat", "silent"])
    item.add_argument("--draft-only", action="store_true", help="stage as candidate instead of accepting immediately")
    item.set_defaults(func=command_init_replica)

    item = sub.add_parser("replica-status", help="inspect active pure-text 1:1 reference replica contract")
    item.add_argument("slug")
    item.set_defaults(func=command_replica_status)

    post_cmd = sub.add_parser("post", help="zero-credit local cinema post-production tools")
    post_sub = post_cmd.add_subparsers(dest="post_command", required=True)

    pt = post_sub.add_parser("title-card", help="render a centered Simplified Chinese cinema black title card MP4")
    pt.add_argument("slug")
    pt.add_argument("--title", required=True)
    pt.add_argument("--line", action="append", help="subtitle/tagline line (repeatable)")
    pt.add_argument("--duration", type=float, default=4.4)
    pt.add_argument("--size", default="1280x720")
    pt.add_argument("--fps", type=int, default=24)
    pt.add_argument("--font", default="Noto Serif CJK SC")
    pt.add_argument("--out", required=True)
    pt.add_argument("--check-image", help="optional midpoint PNG path for visual QA")
    pt.set_defaults(func=command_post_title)

    ps = post_sub.add_parser("subs-check", help="generate a midpoint subtitle QA contact sheet PNG")
    ps.add_argument("slug")
    ps.add_argument("--video", required=True)
    ps.add_argument("--srt", help="SRT subtitle file path")
    ps.add_argument("--timestamps", help="comma-separated extra timestamps in seconds")
    ps.add_argument("--cols", type=int, default=3)
    ps.add_argument("--out", required=True)
    ps.set_defaults(func=command_post_subs_check)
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
