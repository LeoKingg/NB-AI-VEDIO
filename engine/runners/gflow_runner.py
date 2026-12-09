"""Built-in thin Google Flow runner (`studio.py run-flow`): multi-candidate sampling & automatic ingest."""
from __future__ import annotations

import graphlib
import os
import re
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

from ..cli_probe import find_external_cli
from ..ingest import ingest_bytes
from ..project_state import load_manifest, normalize_act_id, save_manifest
from ..registry import REGISTRY_ROOT, load_models
from ..services import run_and_persist_lint
from ..storage import MANIFEST_LOCK, ManifestError, project_dir, sandbox_path
from .common import parse_json_output, resolve_proxy_env


def _resolve_gflow_bin() -> str:
    found = find_external_cli("gflow")
    return str(found) if found else "gflow"


_GFLOW_SUPPORTED_MODELS_CACHE: dict[str, set[str]] = {}


def _probe_gflow_supported_models(gflow_bin: str) -> set[str]:
    if gflow_bin in _GFLOW_SUPPORTED_MODELS_CACHE:
        return _GFLOW_SUPPORTED_MODELS_CACHE[gflow_bin]
    supported: set[str] = set()
    try:
        proc = subprocess.run(
            [gflow_bin, "image", "t2i", "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        m = re.search(r"--model\s+\[([^\]]+)\]", (proc.stdout or "") + "\n" + (proc.stderr or ""))
        if m:
            supported = {tok.strip().lower() for tok in m.group(1).split("|") if tok.strip()}
    except Exception:
        supported = set()
    _GFLOW_SUPPORTED_MODELS_CACHE[gflow_bin] = supported
    return supported


def _resolve_gflow_model_alias(gflow_bin: str, model_id: str) -> tuple[str, str | None]:
    env_override = os.environ.get("GFLOW_MODEL_ALIAS", "").strip()
    if env_override:
        return env_override, None
    norm = str(model_id or "nano-banana-3").strip().lower()
    if norm in {"nano-banana-2.1", "nano2.1", "nano21"}:
        return "nano2.1", None
    if norm in {"nano-banana-3", "gemini-nano-banana-3", "nano3", "nano-3", "nano3.0"}:
        supported = _probe_gflow_supported_models(gflow_bin)
        for cand in ("nano3", "nano-3", "nano3.0", "nano-banana-3"):
            if cand in supported:
                return cand, None
        return (
            "nano2.1",
            "本机 gflow-cli 尚未支持 nano3 参数，已暂回退 nano2.1（仍启用 high 档思考）；升级 gflow-cli 后将自动切至 nano3。",
        )
    return "nano2.1", None


def _resolve_thinking_level(
    unit: dict[str, Any],
    proj_cfg: dict[str, Any],
    override_level: str | None = None,
) -> tuple[str, str]:
    raw = str(override_level or unit.get("thinking_level") or proj_cfg.get("default_thinking_level") or "high").strip().lower()
    if raw not in {"minimal", "low", "medium", "high"}:
        raw = "high"
    canonical = "minimal" if raw == "low" else raw
    cli_val = "low" if canonical == "minimal" else canonical
    return canonical, cli_val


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
    strict_approved: bool = True,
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
        if ref_u.get("review_status") != "approved" or not approved or ref_u.get("dirty"):
            if strict_approved:
                raise ManifestError(
                    f"{unit.get('id')} 依赖的参考 {ref_id} 尚未定稿过审或已标脏，严禁拿未过审草图垫图"
                )
            continue
        rec = next((v for v in vers if v.get("version") == approved), None)
        if not rec:
            if strict_approved:
                raise ManifestError(f"{unit.get('id')} 依赖的参考 {ref_id} 缺少定稿版本 {approved} 记录")
            continue
        ref_val = _record_ref_value(rec, root, flow_project_id)
        if not ref_val:
            if strict_approved:
                raise ManifestError(f"{unit.get('id')} 依赖的参考 {ref_id} 定稿文件在本地与云端均不可用")
            continue
        args.append(ref_val)

    disabled_aux = {str(x or "").strip().replace("\\", "/") for x in (unit.get("disabled_aux_inputs") or [])}
    for aux in unit.get("aux_inputs") or []:
        rel = str(aux or "").strip().replace("\\", "/")
        if not rel or rel in disabled_aux:
            continue
        local = sandbox_path(root, rel)
        if not local.is_file():
            raise ManifestError(f"{unit.get('id')} 绑定的参考图不存在：{rel}")
        args.append(str(local))
        markup_rel = rel

    return args, parent_ver, markup_rel


def _upstream_blockers_for_unit(manifest: dict[str, Any], uid: str) -> list[str]:
    units = manifest.get("units") or {}
    unit = units.get(uid) or {}
    deps: list[str] = []
    for d in list(unit.get("refs") or []) + list(unit.get("depends_on") or []):
        ds = str(d).strip()
        if ds and ds != uid and ds not in deps:
            deps.append(ds)
    if (
        unit.get("layer") == "shot"
        and str(unit.get("keyframe_slot") or "start").strip().lower() in {"mid", "end"}
        and unit.get("shot_id")
    ):
        act_id = normalize_act_id(unit.get("act"))
        for other_id, other_u in units.items():
            if (
                other_id != uid
                and other_u.get("layer") == "shot"
                and normalize_act_id(other_u.get("act")) == act_id
                and other_u.get("shot_id") == unit.get("shot_id")
                and str(other_u.get("keyframe_slot") or "start").strip().lower() == "start"
                and other_id not in deps
            ):
                deps.append(other_id)

    waiting: list[str] = []
    for dep_id in deps:
        dep_u = units.get(dep_id)
        if not dep_u:
            continue
        if dep_u.get("review_status") != "approved" or not dep_u.get("approved_version") or dep_u.get("dirty"):
            waiting.append(dep_id)
    return waiting


def _check_model_ref_limit(
    uid: str,
    unit: dict[str, Any],
    proj_cfg: dict[str, Any],
    ref_count: int,
    registry_root: Path | None,
) -> None:
    model_id = str(unit.get("model") or proj_cfg.get("default_image_model") or "nano-banana-3").strip()
    try:
        models = load_models(registry_root or REGISTRY_ROOT)
    except Exception:
        models = {}
    card = models.get(model_id) or {}
    caps = card.get("capabilities") or {}
    max_refs = int(caps.get("max_refs") or (10 if "seedream" in model_id else 14))
    if ref_count > max_refs:
        raise ManifestError(f"{uid} 参考图总数（{ref_count}张）超出模型 {model_id} 上限（{max_refs}张）")


def upscale_unit_2k(
    slug: str,
    unit_id: str,
    *,
    version: str | None = None,
    dry_run: bool = False,
    flow_project_id: str | None = None,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Post-approval 2K upscale strictly for the creator-selected approved version (G2-06 / G4-S1)."""
    manifest = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    units = manifest.get("units") or {}
    if unit_id not in units:
        raise ManifestError(f"Unknown unit: {unit_id}")
    unit = units[unit_id]
    approved_ver = str(unit.get("approved_version") or "").strip()
    if unit.get("review_status") != "approved" or not approved_ver:
        raise ManifestError(f"{unit_id} 尚未挑片定稿过审，严禁提前盲目升频 2K；请先在暗房选定定稿版本。")
    target_ver = str(version or approved_ver).strip()
    if target_ver != approved_ver:
        raise ManifestError(f"{unit_id} 当前定稿版本为 {approved_ver}，仅允许对已选定的定稿版本执行 2K 升频。")

    rec = next((v for v in (unit.get("versions") or []) if str(v.get("version")) == target_ver), None)
    if not rec:
        raise ManifestError(f"{unit_id} 未找到定稿版本 {target_ver} 的记录")

    proj_cfg = manifest.get("project") or {}
    saved_flow_id = str(flow_project_id or proj_cfg.get("gflow_project_id") or "").strip()
    remote = rec.get("remote") or {}
    media_target = str(remote.get("gflow_media_id") or "").strip() or _record_ref_value(rec, root, saved_flow_id)
    if not media_target:
        raise ManifestError(f"{unit_id} 版本 {target_ver} 缺少可用于 2K 升频的云端媒体 ID 或本地文件")

    if dry_run:
        return {
            "slug": slug,
            "unit_id": unit_id,
            "source_version": target_ver,
            "media_target": media_target,
            "status": "dry_run",
        }

    gflow_bin = _resolve_gflow_bin()
    env = resolve_proxy_env()
    with tempfile.TemporaryDirectory(prefix=f"gflow_2k_{unit_id}_") as td:
        up_file = Path(td) / f"{unit_id}_{target_ver}_2k.jpg"
        proc = subprocess.run(
            [gflow_bin, "image", "upscale", media_target, "--resolution", "2k", "--out-file", str(up_file), "--json"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=240,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not up_file.is_file():
            raise RuntimeError(f"{unit_id} 2K 升频失败：{(proc.stderr or proc.stdout or '')[:400]}")
        up_ing = ingest_bytes(
            slug,
            unit_id,
            up_file.read_bytes(),
            up_file.name,
            parent_version=target_ver,
            projects_root=projects_root,
            channel="gflow_2k",
        )
        new_ver = str((up_ing.get("record") or {}).get("version") or "")
        if new_ver:
            with MANIFEST_LOCK:
                m2 = load_manifest(slug, projects_root)
                u2 = m2["units"][unit_id]
                for v in u2.get("versions") or []:
                    if v.get("version") == new_ver:
                        v["resolution"] = "2K"
                u2["resolution"] = "2K"
                u2["approved_version"] = new_ver
                u2["review_status"] = "approved"
                u2["dirty"] = False
                save_manifest(slug, m2, projects_root)
        return {
            "slug": slug,
            "unit_id": unit_id,
            "source_version": target_ver,
            "upscaled_version": new_ver,
            "resolution": "2K",
            "status": "ok",
        }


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
    thinking_level: str | None = None,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any]:
    """Execute Google Flow image generation in dependency waves with slot checks, lint gate, and atomic ingest."""
    manifest = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    ordered_ids = _select_target_units(manifest, unit_ids=unit_ids, layer=layer, act=act)
    if not ordered_ids:
        raise ManifestError("未找到符合条件的静态生成单元")
    if edit_from and len(ordered_ids) > 1 and edit_from != "latest":
        raise ManifestError("--edit-from 指定具体版本时仅支持单个目标单元")
    if upscale_2k:
        raise ManifestError(
            "2K 升频已从批量出图中剥离，严禁未挑片就盲升第 1 张；请先在暗房挑片定稿后运行 `studio.py upscale-2k <slug> <unit_id>`。"
        )

    # Wave scheduling (G4-05): run ready wave first and defer downstream END/tree units waiting on upstream approval.
    is_multi_batch = len(ordered_ids) > 1 or bool(act) or bool(layer)
    ready_ids: list[str] = []
    deferred: list[dict[str, Any]] = []
    for uid in ordered_ids:
        waiting = _upstream_blockers_for_unit(manifest, uid)
        if waiting and is_multi_batch and not dry_run:
            deferred.append({
                "unit_id": uid,
                "status": "deferred_waiting_upstream",
                "waiting_on": waiting,
            })
        else:
            ready_ids.append(uid)

    if not ready_ids:
        raise ManifestError(
            f"当前批次所有目标单元均在等待上游底座/首帧过审：{', '.join(d['unit_id'] for d in deferred)}"
        )

    proj_cfg = manifest.get("project") or {}
    saved_flow_id = str(flow_project_id or proj_cfg.get("gflow_project_id") or "").strip()
    gflow_bin = _resolve_gflow_bin()
    env = resolve_proxy_env() if not dry_run else {}
    batch_id = f"flow-{uuid.uuid4().hex[:8]}"
    results: list[dict[str, Any]] = []

    for uid in ready_ids:
        manifest = load_manifest(slug, projects_root)
        unit = manifest["units"][uid]
        try:
            if not dry_run:
                lint_res = run_and_persist_lint(
                    slug,
                    mode="ready",
                    unit_id=uid,
                    projects_root=projects_root,
                    registry_root=registry_root,
                )
                if lint_res["status"] != "PASS":
                    raise ManifestError(f"静态门禁未通过（P0={lint_res['p0']}），已拦截出图")

            n_cand = _default_candidate_count(unit, count)
            aspect = str(unit.get("aspect_ratio") or "16:9")
            prompt = str(unit.get("prompt") or "").strip()
            ref_vals, parent_ver, markup_rel = _resolve_ref_args(
                manifest, unit, root, saved_flow_id, edit_from=edit_from, strict_approved=not dry_run
            )
            declared_count = len(unit.get("refs") or []) + len(unit.get("aux_inputs") or []) + (1 if edit_from else 0)
            ref_count = max(len(ref_vals), declared_count)
            _check_model_ref_limit(uid, unit, proj_cfg, ref_count, registry_root)

            visibility = "auto" if ref_count <= 1 else "headed"
            subcmd = "i2i" if ref_count > 0 else "t2i"
            unit_model = str(unit.get("model") or proj_cfg.get("default_image_model") or "nano-banana-3").strip()
            gflow_model, model_fallback_warn = _resolve_gflow_model_alias(gflow_bin, unit_model)
            canon_thinking, gflow_thinking = _resolve_thinking_level(unit, proj_cfg, thinking_level)

            if dry_run:
                waiting_on = _upstream_blockers_for_unit(manifest, uid)
                entry: dict[str, Any] = {
                    "unit_id": uid,
                    "mode": subcmd,
                    "model": unit_model,
                    "gflow_model_alias": gflow_model,
                    "thinking_level": canon_thinking,
                    "count": n_cand,
                    "aspect": aspect,
                    "browser_visibility": visibility,
                    "refs": ref_vals,
                    "aux_inputs": list(unit.get("aux_inputs") or []),
                    "edit_from": parent_ver,
                    "waiting_on": waiting_on,
                    "status": "dry_run",
                }
                if model_fallback_warn:
                    entry["model_fallback_warning"] = model_fallback_warn
                results.append(entry)
                continue

            with tempfile.TemporaryDirectory(prefix=f"gflow_{uid}_") as td:
                out_dir = Path(td)
                cmd = [
                    gflow_bin,
                    "image",
                    subcmd,
                    prompt,
                    "--model",
                    gflow_model,
                    "--thinking-level",
                    gflow_thinking,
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

                ok_entry: dict[str, Any] = {
                    "unit_id": uid,
                    "status": "ok",
                    "mode": subcmd,
                    "model": unit_model,
                    "gflow_model_alias": gflow_model,
                    "thinking_level": canon_thinking,
                    "browser_visibility": visibility,
                    "requested_count": n_cand,
                    "ingested_versions": ingested_versions,
                    "batch_group": batch_id,
                }
                if model_fallback_warn:
                    ok_entry["model_fallback_warning"] = model_fallback_warn
                results.append(ok_entry)
        except Exception as exc:
            if len(ready_ids) == 1 and not deferred:
                raise
            results.append(
                {
                    "unit_id": uid,
                    "status": "error",
                    "error": str(exc)[:500],
                }
            )

    return {
        "slug": slug,
        "batch_group": batch_id,
        "gflow_project_id": saved_flow_id,
        "dry_run": dry_run,
        "wave": 1,
        "ready_count": len(ready_ids),
        "deferred": deferred,
        "results": results,
    }
