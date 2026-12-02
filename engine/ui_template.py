from __future__ import annotations

from pathlib import Path


WEB_ROOT = Path(__file__).with_name("web")


def render_workbench() -> str:
    shell = (WEB_ROOT / "index.html").read_text(encoding="utf-8")
    styles = (WEB_ROOT / "styles.css").read_text(encoding="utf-8")
    scripts = []
    for filename in ("icons.js", "canvas.js", "reader.js", "app.js"):
        scripts.append((WEB_ROOT / filename).read_text(encoding="utf-8"))
    return shell.replace("/*__STYLES__*/", styles, 1).replace(
        "/*__SCRIPT__*/", "\n".join(scripts), 1
    )
