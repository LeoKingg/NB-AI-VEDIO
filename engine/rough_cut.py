"""Assemble creator-approved clips in the episode's scripted order."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading

from .channels.dreamina_cli import _find_cli
from .manifest import MANIFEST_LOCK, ManifestError, load_manifest, project_dir, sandbox_path
from .media import valid_component
from .video_linter import parse_video_document


def episode_segments(root: Path, act: str) -> list[str]:
    if not isinstance(act, str) or not re.fullmatch(r"[0-9]{2,5}", act) or int(act) < 1:
        raise ManifestError("请选择有效的幕号。")
    script = sandbox_path(root, f"shots/E{act}.md")
    if not script.is_file():
        return []
    parsed = parse_video_document(script.read_text(encoding="utf-8"))
    sequence = list(parsed["table"])
    sections = [item["id"] for item in parsed["segments"]]
    if not sequence:
        sequence = sections
    if (any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", key) or not valid_component(key) for key in sequence)
            or len(set(sections)) != len(sections) or (sections and set(sections) != set(sequence))):
        raise ManifestError("视频编排表与片段正文不一致，请重新准备本幕视频。")
    return sequence


def _inputs(slug, act, projects_root):
    root = project_dir(slug, projects_root)
    manifest = load_manifest(slug, projects_root)
    if not manifest["project"].get("script_locked"):
        raise ManifestError("请先审阅并锁定剧本。")
    sequence = episode_segments(root, act)
    if not sequence:
        raise ManifestError("请先在创作工作区准备本幕视频片段。")
    identity = [manifest["project"]["created_at"], act]
    paths = []
    for segment in sequence:
        key = f"E{act}/{segment}"
        review = manifest.get("video_reviews", {}).get(key, {})
        if review.get("status") != "approved":
            raise ManifestError(f"请先在放映厅听审并通过 {key}。")
        path = sandbox_path(root, f"out/{key}.mp4")
        if not path.is_file():
            raise ManifestError(f"{key} 的视频文件缺失。")
        st = path.stat()
        identity.append([segment, st.st_ino, st.st_size, st.st_mtime_ns])
        paths.append(path)
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:16]
    return root, paths, f"out/E{act}-粗剪-{key}.mp4"


def rough_cut_ready(slug: str, act: str, projects_root=None) -> bool:
    try:
        _inputs(slug, act, projects_root)
    except (OSError, ValueError):
        return False
    return True


def compose_rough_cut(slug: str, act: str, projects_root=None) -> dict:
    with MANIFEST_LOCK:
        root, clips, relative = _inputs(slug, act, projects_root)
        output = sandbox_path(root, relative)
        if output.is_file() and output.stat().st_size:
            return {"status": "done", "file": relative}
    cli = _find_cli("jimeng-novel")
    if not cli:
        raise ManifestError("本机找不到即梦短剧 CLI，无法进行本地合成。")
    # Unique staging also keeps a partial export out of the screening room.
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".rough-cut-") as temp:
        staged = Path(temp) / "rough.mp4"
        args = [str(cli), "compose"]
        for path in clips:
            args.extend(["--clip", str(path)])
        args.extend(["--out", str(staged), "-j"])
        try:
            result = subprocess.run(args, cwd=temp, capture_output=True, timeout=900,
                                    stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            envelope = json.loads(result.stdout)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            raise ManifestError("本地合成未完成，请检查 FFmpeg 与视频文件后重试。") from exc
        if result.returncode or envelope.get("status") != "success" or not staged.is_file() or not staged.stat().st_size:
            raise ManifestError("请确认每段视频都能播放，且本机即梦可使用 FFmpeg 后重试。")
        with MANIFEST_LOCK:
            if _inputs(slug, act, projects_root)[2] != relative:
                raise ManifestError("合成期间有片段更新，请核对新版本后重试。")
            if not output.is_file() or not output.stat().st_size:
                os.replace(staged, output)
    return {"status": "done", "file": relative}


_canvas_lock = threading.Lock()


def canvas_binding(root: Path) -> dict:
    config = sandbox_path(root, ".jimeng/config.json")
    if not config.exists():
        return {"status": "unbound"}
    try:
        data = json.loads(config.read_text(encoding="utf-8-sig"))
        project_id = str(data["projectId"])
        if not re.fullmatch(r"[0-9]{1,32}", project_id):
            raise ValueError
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise ManifestError("即梦画布绑定信息无法读取，请检查剧目目录。") from exc
    return {"status": "bound", "url": "https://jimeng.jianying.com/novel/detail/canvas?projectId=" + project_id}


def connect_canvas(slug: str, canvas_id: str, projects_root=None) -> dict:
    root = project_dir(slug, projects_root)
    if not isinstance(canvas_id, str) or (canvas_id and not re.fullmatch(r"[0-9]{1,32}", canvas_id)):
        raise ManifestError("请输入即梦个人画布的数字编号。")
    with _canvas_lock:
        existing = canvas_binding(root)
        if existing["status"] == "bound":
            return existing
        cli = _find_cli("jimeng-novel")
        if not cli:
            raise ManifestError("请先安装并登录即梦 CLI。")
        title = load_manifest(slug, projects_root)["project"]["title"]
        args = ["--project-id", canvas_id] if canvas_id else ["--title", title]
        try:
            result = subprocess.run([str(cli), "init", *args, "--team-id", "0", "-j"], cwd=root,
                                    capture_output=True, stdin=subprocess.DEVNULL, timeout=120,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ManifestError("未能确认画布绑定。请在即梦核对已有画布，再用编号绑定。") from exc
        binding = canvas_binding(root)
        if binding["status"] != "bound" or result.returncode:
            raise ManifestError("画布绑定尚未确认，请核对即梦账号及画布编号。")
        return binding
