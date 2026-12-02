from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Iterable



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
    repo = Path(__file__).resolve().parents[1]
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
    repo = Path(__file__).resolve().parents[1]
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
