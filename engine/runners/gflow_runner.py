"""Built-in thin Google Flow runner (`studio.py run-flow`): multi-candidate sampling & automatic ingest."""
from __future__ import annotations

import graphlib
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

from ..cli_probe import find_external_cli
from ..ingest import ingest_bytes
from ..project_state import load_manifest, normalize_act_id, save_manifest
from ..services import run_and_persist_lint
from ..storage import MANIFEST_LOCK, ManifestError, project_dir, sandbox_path
from .common import parse_json_output, resolve_proxy_env


def _resolve_gflow_bin() -> str:
    found = find_external_cli("gflow")
    return str(found) if found else "gflow"


def _select_target_units(
    manifest: dict[str, Any],
    *,
    unit_ids: list[str] | None = None,
    layer: str | None = None,
    act: str | None = None,
) -> list[str]:
    units = manifest.get("units") or {}
    if unit_ids:
        missing = [uid for uid in unit_ids if uid not in units]
        if missing:
            raise ManifestError(f"Unknown unit(s): {', '.join(missing)}")
        selected = list(unit_ids)
    else:
        norm_act = normalize_act_id(act) if act else None
        selected = [
            uid
            for uid, u in units.items()
            if (u.get("kind") or "image") == "image"
            and (layer is None or u.get("layer") == layer)
            and (norm_act is None or normalize_act_id(u.get("act")) == norm_act)
        ]

    # Topologically order selected units according to refs/depends_on inside selection.
    selected_set = set(selected)
    graph = {
        uid: [dep for dep in (units[uid].get("depends_on") or units[uid].get("refs") or []) if dep in selected_set and dep != uid]
        for uid in selected
    }
    sorter = graphlib.TopologicalSorter(graph)
    return list(sorter.static_order())


def _default_candidate_count(unit: dict[str, Any], override_count: int | None) -> int:
    if override_count is not None:
        return max(1, min(4, int(override_count)))
    uid = str(unit.get("id") or "")
    if unit.get("layer") == "hero" or uid.startswith("TREAT-") or str(unit.get("shot_tier") or "").lower() == "hero":
        return 2
    return 1


def _record_ref_value(rec: dict[str, Any], root: Path, flow_project_id: str) -> str | None:
    # Always prefer the verified local file path on disk: Flow's migrated host rejects
    # t2i-generated UUIDs that have not been uploaded into the UI project's media picker grid.
    if rec.get("file"):
        local = (root / str(rec["file"])).resolve()
        if local.is_file():
            return str(local)
    remote = rec.get("remote") or {}
    if flow_project_id and remote.get("gflow_media_id") and remote.get("gflow_project_id") == flow_project_id:
        return str(remote["gflow_media_id"])
    return None


def _match_image_meta(img_file: Path, images_meta: list[Any], fallback_idx: int) -> dict[str, Any]:
    stem = img_file.name
    for item in images_meta:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("media_name") or item.get("media_id") or "").strip()
        if mid and mid in stem:
            return item
    if 0 <= fallback_idx < len(images_meta) and isinstance(images_meta[fallback_idx], dict):
        return images_meta[fallback_idx]
    return {}


def _resolve_self_edit_arg(
    unit: dict[str, Any],
    root: Path,
    flow_project_id: str,
    edit_from: str,
) -> tuple[str, str]:
    vers = unit.get("versions") or []
    if not vers:
        raise ManifestError(f"{unit.get('id')} 尚未生成任何版本，无法使用 --edit-from={edit_from}")
    if edit_from == "latest":
        rec = vers[-1]
    else:
        rec = next((v for v in vers if str(v.get("version") or "") == edit_from), None)
    if not rec:
        raise ManifestError(f"{unit.get('id')} 未找到指定版本 {edit_from}")
    ref_val = _record_ref_value(rec, root, flow_project_id)
    if not ref_val:
        raise ManifestError(f"{unit.get('id')} 版本 {rec.get('version')} 缺少有效本地文件或云端 ID")
    return ref_val, str(rec.get("version") or edit_from)


def _resolve_ref_args(
    manifest: dict[str, Any],
    unit: dict[str, Any],
    root: Path,
    flow_project_id: str,
    *,
    edit_from: str | None = None,
) -> tuple[list[str], str | None, str | None]:
    args: list[str] = []
    parent_ver: str | None = None
    markup_rel: str | None = None

    if edit_from:
        self_arg, parent_ver = _resolve_self_edit_arg(unit, root, flow_project_id, edit_from)
        args.append(self_arg)

    units = manifest.get("units") or {}
    for ref_id in unit.get("refs") or []:
        ref_u = units.get(ref_id)
        if not ref_u:
            continue
        vers = ref_u.get("versions") or []
        approved = ref_u.get("approved_version")
        rec = next((v for v in vers if v.get("version") == approved), vers[-1] if vers else None)
        if not rec:
            continue
        ref_val = _record_ref_value(rec, root, flow_project_id)
        if ref_val:
            args.append(ref_val)

    for aux in unit.get("aux_inputs") or []:
        rel = str(aux or "").strip().replace("\\", "/")
        if not rel:
            continue
        local = sandbox_path(root, rel)
        if not local.is_file():
            raise ManifestError(f"{unit.get('id')} 绑定的参考图不存在：{rel}")
        args.append(str(local))
        markup_rel = rel

    return args, parent_ver, markup_rel


def run_flow_batch(
    slug: str,
    *,
    unit_ids: list[str] | None = None,
    layer: str | None = None,
    act: str | None = None,
    count: int | None = None,
    upscale_2k: bool = False,
    dry_run: bool = False,
    flow_project_id: str | None = None,
    edit_from: str | None = None,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Execute Google Flow image generation cleanly with lint gate, multi-candidate sampling, and atomic ingest."""
    manifest = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    ordered_ids = _select_target_units(manifest, unit_ids=unit_ids, layer=layer, act=act)
    if not ordered_ids:
        raise ManifestError("未找到符合条件的静态生成单元")
    if edit_from and len(ordered_ids) > 1 and edit_from != "latest":
        raise ManifestError("--edit-from 指定具体版本时仅支持单个目标单元")

    # Enforce deterministic ready-mode lint gate on non-dry runs unless only entity plan assets.
    if not dry_run:
        lint_res = run_and_persist_lint(
            slug,
            mode="ready",
            unit_id=ordered_ids[0] if len(ordered_ids) == 1 else None,
            layer=layer if len(ordered_ids) > 1 else None,
            projects_root=projects_root,
            registry_root=registry_root,
        )
        if lint_res["status"] != "PASS":
            raise ManifestError(f"静态门禁未通过（P0={lint_res['p0']}），已拦截出图")

    proj_cfg = manifest.get("project") or {}
    saved_flow_id = str(flow_project_id or proj_cfg.get("gflow_project_id") or "").strip()
    gflow_bin = _resolve_gflow_bin()
    env = resolve_proxy_env() if not dry_run else {}
    batch_id = f"flow-{uuid.uuid4().hex[:8]}"
    results: list[dict[str, Any]] = []

    for uid in ordered_ids:
        manifest = load_manifest(slug, projects_root)
        unit = manifest["units"][uid]
        n_cand = _default_candidate_count(unit, count)
        aspect = str(unit.get("aspect_ratio") or "16:9")
        prompt = str(unit.get("prompt") or "").strip()
        ref_vals, parent_ver, markup_rel = _resolve_ref_args(
            manifest, unit, root, saved_flow_id, edit_from=edit_from
        )
        declared_count = len(unit.get("refs") or []) + len(unit.get("aux_inputs") or []) + (1 if edit_from else 0)
        ref_count = max(len(ref_vals), declared_count)
        visibility = "auto" if ref_count <= 1 else "headed"
        subcmd = "i2i" if ref_count > 0 else "t2i"

        if dry_run:
            results.append(
                {
                    "unit_id": uid,
                    "mode": subcmd,
                    "count": n_cand,
                    "aspect": aspect,
                    "browser_visibility": visibility,
                    "refs": ref_vals,
                    "aux_inputs": list(unit.get("aux_inputs") or []),
                    "edit_from": parent_ver,
                    "upscale_2k": bool(upscale_2k),
                    "status": "dry_run",
                }
            )
            continue

        with tempfile.TemporaryDirectory(prefix=f"gflow_{uid}_") as td:
            out_dir = Path(td)
            cmd = [
                gflow_bin,
                "image",
                subcmd,
                prompt,
                "--model",
                "nano2.1",
                "--aspect",
                aspect,
                "-n",
                str(n_cand),
                "--browser-visibility",
                visibility,
                "--out",
                str(out_dir),
                "--json",
            ]
            if saved_flow_id:
                cmd.extend(["--project", saved_flow_id])
            for rv in ref_vals:
                cmd.extend(["--ref", rv])

            proc = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=360,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            meta = parse_json_output(proc.stdout)
            if not saved_flow_id and meta.get("project_id"):
                saved_flow_id = str(meta["project_id"])
                with MANIFEST_LOCK:
                    m2 = load_manifest(slug, projects_root)
                    m2.setdefault("project", {})["gflow_project_id"] = saved_flow_id
                    save_manifest(slug, m2, projects_root)

            images_meta = meta.get("images") if isinstance(meta.get("images"), list) else []
            files = sorted(
                p for p in out_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            )
            if proc.returncode != 0 or not files:
                results.append(
                    {
                        "unit_id": uid,
                        "status": "error",
                        "returncode": proc.returncode,
                        "error": (proc.stderr or proc.stdout or "")[:500],
                    }
                )
                continue

            ingested_versions: list[str] = []
            for idx, img_file in enumerate(files):
                imeta = _match_image_meta(img_file, images_meta, idx)
                media_id = str(imeta.get("media_name") or imeta.get("media_id") or "")
                remote_info = {
                    "gflow_project_id": saved_flow_id,
                    "gflow_media_id": media_id,
                    "workflow_id": str(imeta.get("workflow_id") or ""),
                }
                ing = ingest_bytes(
                    slug,
                    uid,
                    img_file.read_bytes(),
                    img_file.name,
                    parent_version=parent_ver,
                    markup_file=markup_rel,
                    projects_root=projects_root,
                    channel="gflow",
                    remote=remote_info,
                    batch_group=batch_id,
                )
                ver = (ing.get("record") or {}).get("version")
                if ver:
                    ingested_versions.append(str(ver))

            # Optional explicit 2K upscale only when requested (skipped by default on 720p route).
            upscaled = None
            if upscale_2k and images_meta:
                first_id = str((images_meta[0] or {}).get("media_name") or "")
                if first_id:
                    up_file = out_dir / f"{uid}_2k.jpg"
                    up_proc = subprocess.run(
                        [gflow_bin, "image", "upscale", first_id, "--resolution", "2k", "--out-file", str(up_file), "--json"],
                        env=env,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=240,
                        stdin=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if up_proc.returncode == 0 and up_file.is_file():
                        up_ing = ingest_bytes(
                            slug,
                            uid,
                            up_file.read_bytes(),
                            up_file.name,
                            parent_version=ingested_versions[0] if ingested_versions else None,
                            projects_root=projects_root,
                            channel="gflow_2k",
                            batch_group=batch_id,
                        )
                        upscaled = (up_ing.get("record") or {}).get("version")

            results.append(
                {
                    "unit_id": uid,
                    "status": "ok",
                    "mode": subcmd,
                    "browser_visibility": visibility,
                    "requested_count": n_cand,
                    "ingested_versions": ingested_versions,
                    "upscaled_version": upscaled,
                    "batch_group": batch_id,
                }
            )

    return {
        "slug": slug,
        "batch_group": batch_id,
        "gflow_project_id": saved_flow_id,
        "dry_run": dry_run,
        "results": results,
    }
