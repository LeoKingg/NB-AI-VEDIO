from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Iterable

from .base import ArtifactRecord, ChannelAdapter
from ..manifest import ManifestError


def _cli_directories() -> list[str]:
    search = os.get_exec_path()
    if os.name == "nt":
        # A running workbench keeps its original PATH even after the installer
        # registers the new release in the user's environment.
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                user_path, _ = winreg.QueryValueEx(key, "Path")
            search.extend(os.path.expandvars(user_path).split(os.pathsep))
        except OSError:
            pass
    return search


def _find_cli(name: str) -> Path | None:
    repo = Path(__file__).resolve().parents[2]
    for directory in _cli_directories():
        parent = Path(directory.strip('"'))
        if not parent.is_absolute():
            continue
        candidate = parent / (name + ".exe" if os.name == "nt" else name)
        if candidate.is_relative_to(repo) or not candidate.is_file():
            continue
        executable = candidate.resolve()
        if not executable.is_relative_to(repo) and os.access(executable, os.X_OK):
            return executable
    return None


def find_external_cli(name: str, extra_dirs: Iterable[Path] | None = None) -> Path | None:
    """Locate an external CLI binary on PATH or common user bin dirs, never inside the repo."""
    direct = _find_cli(name)
    if direct is not None:
        return direct
    repo = Path(__file__).resolve().parents[2]
    home = Path.home()
    candidates: list[Path] = [home / "bin", home / ".local" / "bin"]
    if extra_dirs:
        candidates.extend(Path(d) for d in extra_dirs)
    exe_name = name + ".exe" if os.name == "nt" and not name.lower().endswith(".exe") else name
    for directory in candidates:
        if not directory.is_absolute():
            continue
        candidate = directory / exe_name
        if candidate.is_relative_to(repo) or not candidate.is_file():
            continue
        executable = candidate.resolve()
        if not executable.is_relative_to(repo) and os.access(executable, os.X_OK):
            return executable
    return None


def jimeng_connection() -> dict[str, str]:
    executable = _find_cli("jimeng-novel")
    if not executable:
        return {"status": "missing"}
    result = {"status": "unknown"}
    try:
        for command in ("version", "status"):
            process = subprocess.run(
                [str(executable), command, "-j"], cwd=executable.parent,
                capture_output=True, encoding="utf-8", errors="replace", timeout=12,
                stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            reply = json.loads(process.stdout)
            if not isinstance(reply, dict) or process.returncode:
                return result
            if command == "version":
                data = reply.get("data")
                version = data.get("version") if isinstance(data, dict) else None
                if isinstance(version, str) and re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.-]+)?", version):
                    result["version"] = version
            elif reply.get("status") in ("logged_in", "not_logged_in"):
                result["status"] = reply["status"]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return result


class DreaminaCLIChannel(ChannelAdapter):
    """Jimeng / Dreamina CLI channel adapter.

    Probes the active `jimeng-novel` CLI first (falling back to legacy `dreamina`),
    and enforces explicit credit estimation and creator approval before submission.
    It never reads or exports local credential files directly.
    """

    CLI_CANDIDATES = ("jimeng-novel", "dreamina")

    def __init__(self, slug: str | None = None, projects_root: Path | None = None):
        self.slug = slug
        self.projects_root = projects_root

    def probe_capabilities(self) -> dict[str, Any]:
        for name in self.CLI_CANDIDATES:
            executable = _find_cli(name)
            if not executable:
                continue
            result = subprocess.run([str(executable), "--help"], capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=10, check=False)
            output = (result.stdout or result.stderr or "")[:2000]
            return {
                "available": result.returncode == 0,
                "cli": name,
                "path": str(executable),
                "help": output,
            }
        return {"available": False, "cli": None, "reason": "neither jimeng-novel nor dreamina executable found on PATH"}

    def preflight(self, unit: dict[str, Any]) -> dict[str, Any]:
        cap = self.probe_capabilities()
        return {
            "available": bool(cap.get("available")),
            "cli": cap.get("cli"),
            "ready": bool(cap.get("available")) and bool(unit.get("prompt")),
            "unit_id": unit.get("id"),
        }

    def submit(self, unit: dict[str, Any]) -> ArtifactRecord:
        raise ManifestError("即梦下单已精简为对话 AI 直调 jimeng-novel CLI，请由对话 AI 完成报价与提交。")

    def poll(self, record: ArtifactRecord) -> dict[str, Any]:
        raise ManifestError("即梦进度查询已精简为对话 AI 直调 jimeng-novel CLI。")

    def download(self, record: ArtifactRecord) -> bytes:
        raise ManifestError("即梦素材下载已精简为对话 AI 直调 jimeng-novel CLI 并落盘入账。")


class JimengError(ManifestError):
    def __init__(self, code: str):
        super().__init__(f"即梦未确认本次操作（{code}），请检查连接、账号和画布权限。")
        self.code = code


def call_jimeng(directory: Path, binding: dict, args: list[str]) -> dict:
    """Execute a server-owned command in the project using its explicit space and canvas."""
    cli = _find_cli("jimeng-novel")
    if not cli:
        raise ManifestError("请先在本机安装即梦短剧 CLI。")
    try:
        proc = subprocess.run(
            [str(cli), *args, "--project-id", binding["project"], "--team-id", binding["team"], "-j"],
            cwd=directory, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            errors="replace", timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        result = json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        raise ManifestError("即梦请求超时。请稍后查询任务状态。") from None
    except (OSError, ValueError):
        raise ManifestError("无法读取即梦响应，请检查即梦连接。") from None
    if not isinstance(result, dict) or proc.returncode or result.get("status") != "success":
        error = result.get("error") if isinstance(result, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        safe_code = code if isinstance(code, str) and re.fullmatch(r"[A-Z0-9_]{1,64}", code) else "CLI"
        raise JimengError(safe_code)
    return result.get("data")
