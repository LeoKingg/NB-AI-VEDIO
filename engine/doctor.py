"""Environment, proxy, external CLI, and project SSOT health diagnostics."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .registry import style_matrix_model
from .cli_probe import find_external_cli, jimeng_connection
from .storage import project_dir
from .project_state import load_manifest, phase4_by_act


PROXY_ENV_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "GFLOW_CLI_BROWSER_PROXY")
COMMON_CLASH_PORTS = (7897, 7890)


def _probe_tcp(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _parse_proxy_host_port(raw_url: str) -> tuple[str, int] | None:
    text = str(raw_url or "").strip()
    if not text:
        return None
    if "://" not in text:
        text = f"http://{text}"
    parsed = urlparse(text)
    if not parsed.hostname:
        return None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return parsed.hostname, port


def _find_ffmpeg() -> dict[str, Any]:
    found = shutil.which("ffmpeg")
    source = "PATH" if found else None
    if not found and os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidate = Path(local_app) / "NB-AI-VEDIO" / "bin" / "ffmpeg.exe"
            if candidate.is_file():
                found = str(candidate)
                source = "LOCALAPPDATA_CONVENTION"
    return {"found": bool(found), "path": found, "source": source}


def _probe_simple_cli(name: str, args: list[str] | None = None) -> dict[str, Any]:
    exe = find_external_cli(name)
    if not exe:
        return {"found": False, "path": None}
    info: dict[str, Any] = {"found": True, "path": str(exe)}
    if not args:
        return info
    try:
        proc = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        info["returncode"] = proc.returncode
        if out:
            info["output"] = out[0][:200]
    except (OSError, subprocess.TimeoutExpired) as exc:
        info["error"] = str(exc)
    return info


def _probe_dreamina_canvas() -> dict[str, Any]:
    exe = find_external_cli("dreamina-canvas")
    if not exe:
        return {"found": False, "path": None}
    info: dict[str, Any] = {"found": True, "path": str(exe)}

    def _run_sub(sub: list[str]) -> tuple[list[str], str | None, str | None]:
        try:
            proc = subprocess.run(
                [str(exe), *sub],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return sub, (proc.stdout or "").strip(), None
        except (OSError, subprocess.TimeoutExpired) as exc:
            return sub, None, str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_run_sub, (["version"], ["auth", "status", "--json"])))

    for sub, text, err in results:
        if err:
            info["error"] = err
            continue
        if not text:
            continue
        if sub == ["version"]:
            info["version"] = text.splitlines()[0][:120]
        elif sub[0] == "auth":
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    if "loggedIn" in parsed:
                        info["logged_in"] = bool(parsed["loggedIn"])
                    elif isinstance(parsed.get("data"), dict) and "loggedIn" in parsed["data"]:
                        info["logged_in"] = bool(parsed["data"]["loggedIn"])
            except ValueError:
                if "loggedIn" in text or "logged_in" in text:
                    info["auth_output"] = text[:160]
    return info


def _inspect_proxies(probe_network: bool) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    env_proxies = {k: os.environ.get(k, "") for k in PROXY_ENV_KEYS if os.environ.get(k)}
    env_reachability: dict[str, Any] = {}
    reachable_local: list[str] = []

    if probe_network:
        for key, val in env_proxies.items():
            hp = _parse_proxy_host_port(val)
            if not hp:
                env_reachability[key] = {"url": val, "reachable": False, "reason": "invalid_url"}
                warnings.append(f"代理环境变量 {key}={val} 格式无法解析")
                continue
            ok = _probe_tcp(hp[0], hp[1])
            env_reachability[key] = {"url": val, "host": hp[0], "port": hp[1], "reachable": ok}
            if not ok:
                warnings.append(f"代理环境变量 {key}={val} 不可达（可能是失效的沙箱/旧代理）")
        for port in COMMON_CLASH_PORTS:
            if _probe_tcp("127.0.0.1", port):
                reachable_local.append(f"http://127.0.0.1:{port}")

    return (
        {
            "probed": probe_network,
            "env": env_proxies,
            "env_reachability": env_reachability,
            "reachable_local_proxies": reachable_local,
        },
        warnings,
    )


def _inspect_project(slug: str, projects_root: Path | None) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    data = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    proj = data.get("project") or {}
    default_img = str(proj.get("default_image_model") or "").strip()

    actual_img_models = sorted(
        {
            str(u.get("model") or "").strip()
            for u in (data.get("units") or {}).values()
            if (u.get("kind") or "image") == "image" and str(u.get("model") or "").strip()
        }
    )
    model_drift = bool(default_img and actual_img_models and default_img not in actual_img_models)
    if model_drift:
        warnings.append(
            f"项目 {slug} manifest.project.default_image_model={default_img!r} 与实际单元模型 {actual_img_models} 不一致；请运行 studio.py set-project {slug} --image-model <model>"
        )

    matrix_model = style_matrix_model(root)
    style_matrix_drift = bool(matrix_model and default_img and matrix_model != default_img.lower())
    if style_matrix_drift:
        warnings.append(
            f"项目 {slug} 00_style_matrix.md 声明主力生图={matrix_model}，与 default_image_model={default_img} 不一致"
        )

    geo_path = root / "00_geometry_fact_card.md"
    geo_info: dict[str, Any] = {"exists": geo_path.is_file()}
    if geo_path.is_file():
        geo_text = geo_path.read_text(encoding="utf-8", errors="replace")
        has_static = ("静态建筑" in geo_text) or ("墙体与折角拓扑" in geo_text)
        has_corners = ("四角" in geo_text) or ("边缘防缩放" in geo_text)
        has_dynamic = "动态时间锚点" in geo_text
        geo_info.update(
            {
                "has_static_topology": has_static,
                "has_corner_landmarks": has_corners,
                "has_dynamic_time_anchors": has_dynamic,
            }
        )
        missing_sections = [
            label
            for label, ok in (
                ("静态建筑拓扑", has_static),
                ("四角边缘防缩放地标", has_corners),
                ("动态时间锚点", has_dynamic),
            )
            if not ok
        ]
        if missing_sections:
            warnings.append(f"项目 {slug} 00_geometry_fact_card.md 缺少推荐分区：{'、'.join(missing_sections)}")

    return (
        {
            "slug": slug,
            "script_locked": bool(proj.get("script_locked")),
            "default_image_model": default_img,
            "default_video_model": str(proj.get("default_video_model") or "").strip(),
            "actual_image_models": actual_img_models,
            "model_drift": model_drift,
            "style_matrix_model": matrix_model,
            "style_matrix_drift": style_matrix_drift,
            "geometry_fact_card": geo_info,
            "phase4_by_act": phase4_by_act(data, project_root=root),
        },
        warnings,
    )


def run_doctor(
    slug: str | None = None,
    *,
    projects_root: Path | None = None,
    registry_root: Path | None = None,
    probe_network: bool = True,
) -> dict[str, Any]:
    """Run local runtime, CLI, proxy, and optional project SSOT diagnostics."""
    del registry_root
    warnings: list[str] = []

    py_info: dict[str, Any] = {
        "executable": sys.executable,
        "version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "platform": sys.platform,
    }
    if os.name == "nt":
        py_info["windows_note"] = "Windows 终端沙盒请直接用 `python`，禁用 `py` 启动器"

    def _probe_jimeng() -> dict[str, Any]:
        p = find_external_cli("jimeng-novel")
        return {
            "found": bool(p),
            "path": str(p) if p else None,
            **jimeng_connection(),
        }

    with ThreadPoolExecutor(max_workers=8) as pool:
        fut_ffmpeg = pool.submit(_find_ffmpeg)
        fut_gflow = pool.submit(_probe_simple_cli, "gflow", ["--version"])
        fut_dreamina = pool.submit(_probe_dreamina_canvas)
        fut_jimeng = pool.submit(_probe_jimeng)
        fut_uv = pool.submit(_probe_simple_cli, "uv")
        fut_git = pool.submit(_probe_simple_cli, "git")
        fut_gh = pool.submit(_probe_simple_cli, "gh")
        fut_proxy = pool.submit(_inspect_proxies, probe_network)

        ffmpeg_info = fut_ffmpeg.result()
        if not ffmpeg_info["found"]:
            warnings.append("未检测到 ffmpeg（如需局部抽帧/字幕拼图可安装至 %LOCALAPPDATA%\\NB-AI-VEDIO\\bin\\ffmpeg.exe）")

        clis = {
            "gflow": fut_gflow.result(),
            "dreamina-canvas": fut_dreamina.result(),
            "jimeng-novel": fut_jimeng.result(),
            "uv": fut_uv.result(),
            "git": fut_git.result(),
            "gh": fut_gh.result(),
        }

        proxy_info, proxy_warnings = fut_proxy.result()
        warnings.extend(proxy_warnings)

    result: dict[str, Any] = {
        "status": "OK",
        "python": py_info,
        "ffmpeg": ffmpeg_info,
        "clis": clis,
        "proxy": proxy_info,
        "warnings": warnings,
    }
    if slug is not None:
        proj_info, proj_warnings = _inspect_project(slug, projects_root)
        result["project"] = proj_info
        warnings.extend(proj_warnings)

    result["status"] = "OK" if not warnings else "WARN"
    return result
