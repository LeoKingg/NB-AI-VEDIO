"""Shared proxy probing, JSON tolerance, and manifest remote-ID lineage helpers."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..doctor import COMMON_CLASH_PORTS, _parse_proxy_host_port, _probe_tcp
from ..project_state import load_manifest, save_manifest
from ..storage import MANIFEST_LOCK


def resolve_proxy_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment copy with reachable proxy settings injected when available."""
    env = dict(base_env if base_env is not None else os.environ)
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "GFLOW_CLI_BROWSER_PROXY"):
        raw = env.get(key, "").strip()
        if raw:
            hp = _parse_proxy_host_port(raw)
            if hp and _probe_tcp(hp[0], hp[1]):
                proxy_url = raw if "://" in raw else f"http://{raw}"
                env.setdefault("HTTP_PROXY", proxy_url)
                env.setdefault("HTTPS_PROXY", proxy_url)
                env.setdefault("ALL_PROXY", proxy_url)
                env.setdefault("GFLOW_CLI_BROWSER_PROXY", proxy_url)
                return env
    for port in COMMON_CLASH_PORTS:
        if _probe_tcp("127.0.0.1", port):
            proxy_url = f"http://127.0.0.1:{port}"
            env["HTTP_PROXY"] = proxy_url
            env["HTTPS_PROXY"] = proxy_url
            env["ALL_PROXY"] = proxy_url
            env["GFLOW_CLI_BROWSER_PROXY"] = proxy_url
            env["http_proxy"] = proxy_url
            env["https_proxy"] = proxy_url
            env["all_proxy"] = proxy_url
            return env
    return env


def find_key(obj: Any, keys: list[str] | tuple[str, ...]) -> Any:
    """Recursively find the first non-empty matching key in nested dicts/lists."""
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k] not in (None, ""):
                return obj[k]
        for v in obj.values():
            found = find_key(v, keys)
            if found not in (None, ""):
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = find_key(item, keys)
            if found not in (None, ""):
                return found
    return None


def parse_json_output(text: str) -> dict[str, Any]:
    """Parse CLI stdout that may contain prefix/log lines around a JSON payload."""
    txt = (text or "").strip()
    if not txt:
        return {}
    try:
        parsed = json.loads(txt)
        return parsed if isinstance(parsed, dict) else {"data": parsed}
    except ValueError:
        for line in reversed(txt.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    parsed = json.loads(line)
                    if isinstance(parsed, dict):
                        return parsed
                except ValueError:
                    continue
    return {"raw_stdout": txt[:800]}


def record_remote_ref(
    slug: str,
    unit_id: str,
    version: str,
    remote_patch: dict[str, Any],
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Atomically merge remote asset identifiers into manifest.units[unit_id].versions[*].remote."""
    with MANIFEST_LOCK:
        data = load_manifest(slug, projects_root)
        unit = data.get("units", {}).get(unit_id)
        if not unit:
            return {}
        for rec in unit.get("versions", []):
            if rec.get("version") == version:
                remote = dict(rec.get("remote") or {})
                remote.update({k: v for k, v in remote_patch.items() if v not in (None, "")})
                rec["remote"] = remote
                save_manifest(slug, data, projects_root)
                return remote
    return {}


def find_cached_remote_by_sha256(
    manifest: dict[str, Any],
    sha256_hex: str,
    key: str,
) -> str | None:
    """Look up a previously uploaded remote ID across any unit version sharing the exact sha256."""
    if not sha256_hex:
        return None
    for unit in (manifest.get("units") or {}).values():
        for rec in unit.get("versions") or []:
            if rec.get("sha256") == sha256_hex:
                remote = rec.get("remote") or {}
                val = remote.get(key)
                if val:
                    return str(val)
    return None
