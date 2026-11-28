"""Draft a screenplay from a creator's brief or a published reference review."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from pathlib import Path

from .codex_analysis import generate_text, read_chat_model
from .manifest import MANIFEST_LOCK, ManifestError, atomic_write_json, extract_fixed_style_sentence
from .manifest import load_manifest, project_dir, sandbox_path
from .reference_analysis import WORKERS, _bound_thread, _codex_cli, _model_slot, _try_lock, get_analysis


STATE_FILE = ".script-generation.json"
MAX_TEXT = 128 * 1024


def _digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _script(root: Path) -> str:
    path = sandbox_path(root, "01_script_pack.md")
    if not path.is_file():
        return ""
    if path.stat().st_size > MAX_TEXT:
        raise ManifestError("剧本超过单次改稿长度，请按幕整理后重试。")
    return path.read_text(encoding="utf-8-sig")


def _read(root: Path) -> dict:
    path = sandbox_path(root, STATE_FILE)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _lease(root: Path):
    directory = sandbox_path(root.parent, ".script-generation-locks")
    directory.mkdir(exist_ok=True)
    return _try_lock(sandbox_path(directory, root.name + ".lock"), create=True)


def _present(root: Path, job: dict) -> dict:
    if not job:
        return {"status": "idle"}
    reply = {key: job[key] for key in ("job_id", "status", "message", "content", "model") if key in job}
    if job["status"] == "running":
        lease = _lease(root)
        if lease is not None:
            with lease:
                latest = _read(root)
                if latest.get("status") != "running":
                    return _present(root, latest)
                reply.update(status="failed", message="上次剧本生成中断，可以重新生成。")
    if job.get("content"):
        reply["outdated"] = _digest(_script(root)) != job["base"]
    return reply


def get_script_generation(slug: str, projects_root: Path | None = None) -> dict:
    root = project_dir(slug, projects_root)
    load_manifest(slug, projects_root)
    with MANIFEST_LOCK:
        return _present(root, _read(root))


def _write_script(root: Path, content: str) -> None:
    path = sandbox_path(root, "01_script_pack.md")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix=".script-", delete=False) as f:
            tmp = Path(f.name)
            f.write(content.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _accept(root: Path, job: dict, expected_id: str) -> dict:
    if job.get("job_id") != expected_id or job.get("status") not in {"ready", "accepted"}:
        raise ManifestError("候选稿已更新，请重新查看当前版本。")
    if job["status"] != "accepted":
        actual = _digest(_script(root))
        if actual == job["base"]:
            _write_script(root, job["content"])
        elif actual != _digest(job["content"]):
            raise ManifestError("当前剧本已被修改。请以最新剧本重新生成，或手动合并候选稿。")
        job.update(status="accepted", message="已采用这版剧本，可以审阅并锁本。")
        job.pop("content", None)
        atomic_write_json(sandbox_path(root, STATE_FILE), job)
    return _present(root, job)


def _run(root: Path, job: dict, cli: Path, prompt: str, lease) -> None:
    with lease:
        try:
            with _model_slot(root.parent), tempfile.TemporaryDirectory(prefix="darkroom-script-") as tmp:
                model = read_chat_model(cli, job["thread"])
                content = generate_text(cli, model, prompt, Path(tmp)).strip()
            if (len(content.encode("utf-8")) > MAX_TEXT or not extract_fixed_style_sentence(content)
                    or not any(line.strip() and not line.startswith("#") for line in content.splitlines())):
                raise ManifestError("模型没有返回含完整定调与正文的剧本，请重试。")
            job.update(status="ready", message="候选稿已生成，请审阅后采用。", content=content, model=model)
        except Exception as exc:
            message = str(exc) if isinstance(exc, ManifestError) else "这次剧本生成未完成，请重试。"
            if job.get("content"):
                job.update(status="ready", message=message + " 上一版候选稿仍可采用或修改。")
            else:
                job.update(status="failed", message=message)
        with MANIFEST_LOCK:
            if root.is_dir() and _read(root).get("job_id") == job["job_id"]:
                if _bound_thread(root.parent) != job["thread"]:
                    job.update(status="failed", message="绑定的聊天已变更，请重新生成。")
                    job.pop("content", None)
                atomic_write_json(sandbox_path(root, STATE_FILE), job)


def _brief(project: dict, direction: str, reference: str, original: str) -> str:
    data = {"片名": project["title"], "画幅与平台": project["platform"], "创作者的要求": direction,
            "已发布的对标拆解": reference, "待改的剧本": original}
    return (
        "你是短片编剧。下面 JSON 是创作者的素材和要求。若提供已有剧本，只改创作者指定的方面，"
        "保持原文其余人物、台词与故事走向；若为新剧，按创作者所选方向写原创短片。"
        "输出直接可供导演审阅的中文 Markdown 剧本，写明画幅、目标时长、人物、具体动作、对白与结尾。"
        "末尾单列「全片固定风格句：」和「纯灰底资产风格句：」，各接一句确切中文。"
        "仅写剧本与定调，不生成分镜、生图或视频提示词，不声明已锁本、不调用工具。\n"
        + json.dumps(data, ensure_ascii=False)
    )


def script_generation_action(payload: dict, projects_root: Path | None = None) -> dict:
    if not isinstance(payload, dict):
        raise ManifestError("剧本请求无效。")
    slug, action = payload.get("project"), payload.get("action")
    allowed = {"project", "action", "job_id"} if action == "accept" else {
        "project", "action", "direction", "reference", "candidate_id"}
    if action not in ("accept", "generate") or set(payload) - allowed:
        raise ManifestError("剧本操作无效。")
    root = project_dir(slug, projects_root)
    with MANIFEST_LOCK:
        project = load_manifest(slug, projects_root)["project"]
        if project.get("script_locked"):
            raise ManifestError("剧本已锁定。")
        lease = _lease(root)
        if lease is None:
            if action == "accept":
                raise ManifestError("正在生成，请稍后采纳最新候选稿。")
            return {"status": "running", "message": "正在生成剧本。"}
        try:
            job = _read(root)
            if action == "accept":
                return _accept(root, job, payload.get("job_id"))
            direction, reference = payload.get("direction"), payload.get("reference", "")
            if not isinstance(direction, str) or not 1 <= len(direction.strip()) <= 3000:
                raise ManifestError("请填写 1 到 3000 字的创作方向或修改意见。")
            if not isinstance(reference, str):
                raise ManifestError("请选择本剧目的原片。")
            report = ""
            if reference:
                review = get_analysis(slug, reference, projects_root)
                if review["status"] != "done":
                    raise ManifestError("请先完成这部原片的拆解。")
                report = review["report"]
            thread, cli = _bound_thread(root.parent), _codex_cli()
            if not thread or not cli:
                raise ManifestError("请先把本机 Codex 聊天绑定到暗房。")
            base = _script(root)
            original = base if any(line.strip() and not line.strip().startswith("#")
                                   for line in base.splitlines()) else ""
            if payload.get("candidate_id"):
                if job.get("job_id") != payload["candidate_id"] or not job.get("content") or job["base"] != _digest(base):
                    raise ManifestError("候选稿或原剧本已更新，请重新读取。")
                original = job["content"]
            prompt = _brief(project, direction.strip(), report, original)
            prior = job.get("content") if payload.get("candidate_id") else None
            job = {"job_id": str(uuid.uuid4()), "status": "running", "message": "正在生成剧本。",
                   "base": _digest(base), "thread": thread}
            if prior:
                job["content"] = prior
            atomic_write_json(sandbox_path(root, STATE_FILE), job)
            WORKERS.submit(_run, root, job.copy(), cli, prompt, lease)
            lease = None
            return {"status": "running", "job_id": job["job_id"], "message": job["message"]}
        finally:
            if lease is not None:
                lease.close()
