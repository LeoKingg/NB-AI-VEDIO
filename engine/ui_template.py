from __future__ import annotations

import json
from pathlib import Path
from typing import Any


WEB_ROOT = Path(__file__).with_name("web")


def _script_json(value: Any) -> str:
    # HTML parses raw script text before JavaScript sees the JSON string.
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace(
        "\u2028", "\\u2028"
    ).replace("\u2029", "\\u2029")


def render_workbench(
    embedded_state: dict[str, Any] | None = None,
    asset_prefix: str = "../",
    embedded_assets: dict[str, str] | None = None,
) -> str:
    shell = (WEB_ROOT / "index.html").read_text(encoding="utf-8")
    styles = (WEB_ROOT / "styles.css").read_text(encoding="utf-8")
    scripts = [
        f"const EMBEDDED_STATE={_script_json(embedded_state)};",
        f"const OFFLINE_ASSET_PREFIX={_script_json(asset_prefix)};",
        f"const EMBEDDED_ASSETS={_script_json(embedded_assets)};",
    ]
    for filename in ("icons.js", "canvas.js", "reader.js", "app.js"):
        scripts.append((WEB_ROOT / filename).read_text(encoding="utf-8"))
    return shell.replace("/*__STYLES__*/", styles, 1).replace(
        "/*__SCRIPT__*/", "\n".join(scripts), 1
    )
