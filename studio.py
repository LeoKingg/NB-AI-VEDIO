#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from engine.ingest import attach_markup, scan_inbox
from engine.linter import lint_manifest, summary
from engine.manifest import (
    ManifestError,
    init_project,
    load_manifest,
    lock_script,
    phase4_status,
    project_dir,
    save_manifest,
    set_review,
    sync_units,
)
from engine.parser import ParseError, parse_storyboard
from engine.ref_intake import intake_reference
from engine.registry import RegistryError, freshness_issues
from engine.server import export_html, make_server


def emit(data, as_json: bool = False) -> None:
    if as_json or isinstance(data, (dict, list)):
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(data)


def command_init(args) -> None:
    data = init_project(args.slug, args.title, args.platform, args.image_model)
    emit({"status": "created", "project": data["project"]})


def command_lock(args) -> None:
    data = lock_script(args.slug)
    emit({"status": "locked", "locked_at": data["project"]["script_locked_at"]})


def command_sync(args) -> None:
    units, arcs = parse_storyboard(Path(args.file))
    data = sync_units(args.slug, units, arcs)
    emit({"status": "synced", "units": len(units), "arcs": len(arcs), "total_units": len(data["units"])})


def command_lint(args) -> None:
    data = load_manifest(args.slug)
    if args.file:
        units, arcs = parse_storyboard(Path(args.file))
        if not data["project"].get("script_locked"):
            pass
        else:
            data = sync_units(args.slug, units, arcs)
    findings = lint_manifest(data, project_root=project_dir(args.slug))
    result = summary(findings)
    p0_by_unit = {finding.unit_id for finding in findings if finding.level == "P0" and finding.unit_id}
    for unit_id, unit in data.get("units", {}).items():
        unit["lint_status"] = "FAIL" if unit_id in p0_by_unit else "PASS"
    save_manifest(args.slug, data)
    emit(result, args.json)
    if result["status"] != "PASS":
        raise SystemExit(2)


def command_ingest(args) -> None:
    emit(scan_inbox(args.slug))


def command_attach_markup(args) -> None:
    relative = attach_markup(args.slug, args.unit_id, Path(args.image_path))
    emit({"status": "attached", "file": relative})


def command_review(args) -> None:
    data = set_review(args.slug, args.unit_id, args.status, args.version, args.note, args.fallback_route)
    emit({"status": "updated", "unit": data["units"][args.unit_id]})


def command_serve(args) -> None:
    server = make_server(args.slug, args.host, args.port)
    host, port = server.server_address
    print(f"Workbench for {args.slug}: http://{host}:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def command_export(args) -> None:
    emit({"status": "exported", "file": str(export_html(args.slug))})


def command_status(args) -> None:
    data = load_manifest(args.slug)
    ready, blockers = phase4_status(data)
    emit({
        "project": data["project"],
        "unit_count": len(data.get("units", {})),
        "phase4_ready": ready,
        "phase4_blockers": blockers,
    })


def command_freshness(args) -> None:
    issues = freshness_issues()
    emit({"status": "PASS" if not issues else "WARN", "issues": issues})


def command_intake_ref(args) -> None:
    emit(intake_reference(args.slug, Path(args.video_path), args.threshold, args.interval))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NB-AI-VEDIO local production studio")
    sub = parser.add_subparsers(dest="command", required=True)

    item = sub.add_parser("init", help="create a creator project")
    item.add_argument("slug"); item.add_argument("--title", required=True)
    item.add_argument("--platform", default="douyin-9x16"); item.add_argument("--image-model", default="seedream-5.5")
    item.set_defaults(func=command_init)

    item = sub.add_parser("lock-script", help="lock a non-empty script pack")
    item.add_argument("slug"); item.set_defaults(func=command_lock)

    item = sub.add_parser("sync", help="incrementally sync storyboard prompt blocks")
    item.add_argument("slug"); item.add_argument("--file", required=True); item.set_defaults(func=command_sync)

    item = sub.add_parser("lint", help="run deterministic P0 and advisory P1 gates")
    item.add_argument("slug"); item.add_argument("--file"); item.add_argument("--json", action="store_true"); item.set_defaults(func=command_lint)

    item = sub.add_parser("ingest", help="scan the project inbox")
    item.add_argument("slug"); item.set_defaults(func=command_ingest)

    item = sub.add_parser("attach-markup", help="attach a scribble image")
    item.add_argument("slug"); item.add_argument("unit_id"); item.add_argument("image_path"); item.set_defaults(func=command_attach_markup)

    item = sub.add_parser("review", help="record an approved/revise/fallback decision")
    item.add_argument("slug"); item.add_argument("unit_id"); item.add_argument("--status", required=True, choices=["approved", "revise", "fallback"])
    item.add_argument("--version"); item.add_argument("--note", default=""); item.add_argument("--fallback-route", choices=["scribble", "nano-banana-2.1", "chatgpt-image", "bridge-to-seedream"])
    item.set_defaults(func=command_review)

    item = sub.add_parser("serve", help="start the local darkroom workbench")
    item.add_argument("slug"); item.add_argument("--host", default="127.0.0.1"); item.add_argument("--port", type=int, default=8765); item.set_defaults(func=command_serve)

    item = sub.add_parser("export-html", help="export a read-only offline workbench")
    item.add_argument("slug"); item.set_defaults(func=command_export)

    item = sub.add_parser("status", help="show production-gate status")
    item.add_argument("slug"); item.set_defaults(func=command_status)

    item = sub.add_parser("check-freshness", help="check registry verification dates")
    item.set_defaults(func=command_freshness)

    item = sub.add_parser("intake-ref", help="extract a reference-video contact sheet")
    item.add_argument("slug"); item.add_argument("video_path"); item.add_argument("--threshold", type=float, default=0.35); item.add_argument("--interval", type=float, default=2.0); item.set_defaults(func=command_intake_ref)
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        args.func(args)
        return 0
    except (ManifestError, ParseError, RegistryError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

