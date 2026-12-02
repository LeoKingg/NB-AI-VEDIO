from pathlib import Path


WEB_ROOT = Path(__file__).with_name("web")


def render_workbench() -> str:
    return (WEB_ROOT / "index.html").read_text(encoding="utf-8")
