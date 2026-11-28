"""Analyze a reference film in a background session using the bound chat's model, with Agent handoff support."""
from __future__ import annotations

import errno
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from .analysis_frames import prepare_analysis_material, prepare_reference_evidence
from .codex_analysis import analyze_images, read_chat_model
from .manifest import (PROJECTS_ROOT, REPO_ROOT, ManifestError, atomic_write_json, load_manifest,
                       project_dir, sandbox_path)
from .media import VIDEO_EXTS, valid_component
from .reference_breakdown import (
    breakdown_paths,
    build_agent_breakdown_handoff,
    build_breakdown_llm_prompt,
    load_breakdown,
    load_evidence,
    parse_json_payload,
    save_breakdown,
)
from .registry import load_platforms


JOBS = ".reference-analysis"
BINDING = ".darkroom-chat.json"
WORKER_LOCKS = ".darkroom-analysis-workers"
MAX_REPORT_BYTES = 256 * 1024
MAX_WORKERS = 2
WORKERS = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="reference-film")
ACTIVE = {"auto_queued": "queued", "auto_running": "running"}
INTERRUPTED = {"status": "failed", "message": "先前的任务已中断，可以重新拆解。"}
_REAL_PREPARE_ANALYSIS_MATERIAL = prepare_analysis_material


def _thread_id(raw: str | None) -> str | None:
    try:
        parsed = str(uuid.UUID(str(raw)))
    except ValueError:
        return None
    return parsed if parsed == str(raw).lower() else None


def bind_current_chat(projects_root: Path | None = None) -> str:
    thread = _thread_id(os.environ.get("CODEX_THREAD_ID"))
    if not thread:
        raise ManifestError("请在想要沿用其模型的 Codex 对话里绑定暗房。")
    root = (projects_root or PROJECTS_ROOT).resolve()
    atomic_write_json(sandbox_path(root, BINDING), {"thread_id": thread})
    return thread


def _bound_thread(projects_root: Path) -> str | None:
    binding = sandbox_path(projects_root, BINDING)
    if not binding.exists():
        return _thread_id(os.environ.get("CODEX_THREAD_ID"))
    try:
        data = json.loads(binding.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return _thread_id(data.get("thread_id")) if isinstance(data, dict) else None


def _codex_cli() -> Path | None:
    expected = "codex.exe" if os.name == "nt" else "codex"
    choices = [os.environ.get("CODEX_APP_RUNTIME_CLI_PATH"), shutil.which(expected)]
    if sys.platform == "darwin":
        for apps in (Path("/Applications"), Path.home() / "Applications"):
            choices.append(apps / "Codex.app/Contents/Resources/codex")
    for item in choices:
        if item:
            path = Path(item)
            if (path.is_absolute() and path.name.lower() == expected and path.is_file()
                    and not path.resolve().is_relative_to(REPO_ROOT)):
                return path
    if os.name == "nt":
        apps = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "WindowsApps"
        try:
            packages = apps.glob("OpenAI.Codex_*/app/resources/codex.exe")
            return max(packages, default=None, key=lambda p: tuple(
                int(n) for n in re.findall(r"\d+", p.parents[2].name.split("_")[1])
            ))
        except OSError:
            pass
    return None


def _source_identity(root: Path, relative: str, created: str) -> str:
    parts = relative.split("/") if isinstance(relative, str) else []
    if (len(parts) != 2 or parts[0] != "reference" or not valid_component(parts[1])
            or Path(parts[1]).suffix.lower() not in VIDEO_EXTS):
        raise ManifestError("请选择本剧目已上传的对标原片。")
    path = sandbox_path(root, relative)
    try:
        st = path.stat()
    except OSError as exc:
        raise ManifestError("未能读取这条对标原片，请重新选择。") from exc
    if not stat.S_ISREG(st.st_mode):
        raise ManifestError("这条对标原片已移动或删除，请重新选择。")
    return json.dumps([created, st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size])


@contextmanager
def _database(root: Path, *, readonly: bool = False):
    path = sandbox_path(root, f"{JOBS}/jobs.sqlite3")
    for suffix in ("-journal", "-wal", "-shm"):
        sandbox_path(root, f"{JOBS}/jobs.sqlite3{suffix}")
    try:
        location = path.as_uri() + "?mode=ro" if readonly else path
        with closing(sqlite3.connect(location, uri=readonly, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            if readonly:
                db.execute("BEGIN")
                yield db
                return
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, thread TEXT NOT NULL, source TEXT NOT NULL,
                    identity TEXT NOT NULL, status TEXT NOT NULL, message TEXT NOT NULL,
                    report TEXT, submitted REAL NOT NULL,
                    UNIQUE (thread, source, identity)
                )
            """)
            yield db
    except sqlite3.Error as exc:
        raise ManifestError("暂时无法读取或保存本剧目的拆解任务，请稍后重试。") from exc


def _get_job(db, thread, source, identity):
    return db.execute("SELECT * FROM jobs WHERE thread=? AND source=? AND identity=?",
                      (thread, source, identity)).fetchone()


def _try_lock(path: Path, create: bool = False):
    """Return an open, kernel-owned lock, or None if another worker holds it."""
    handle = path.open("a+b" if create else "r+b", buffering=0)
    try:
        if os.name == "nt":
            import msvcrt
            if create and not os.fstat(handle.fileno()).st_size:
                handle.write(b"\0")
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
            return None
        raise
    return handle


def _state(root: Path, job) -> dict:
    status = job["status"]
    if status in ACTIVE and _thread_id(job["id"]):
        try:
            lock = _try_lock(sandbox_path(root.parent, f"{WORKER_LOCKS}/{job['id']}.lock"))
        except FileNotFoundError:
            return dict(INTERRUPTED)
        if lock is None:
            return {"status": ACTIVE[status], "message": job["message"]}
        lock.close()
        return dict(INTERRUPTED)
    if status == "done" and isinstance(job["report"], str) and job["report"].strip():
        return {"status": status, "message": job["message"], "report": job["report"]}
    if status == "failed":
        return {"status": status, "message": job["message"]}
    return dict(INTERRUPTED)


def _unbound():
    return {
        "status": "unavailable",
        "execution_mode": "agent_handoff",
        "message": "当前未绑定本机 Codex 对话：可直接抽取镜头证据后交给反重力或当前对话 Agent 拆解，或在 Codex 对话里说「把这条对话绑定到暗房」。",
    }


def _enrich_response(
    root: Path,
    slug: str,
    project: dict[str, Any],
    file: str,
    base: dict[str, Any],
    *,
    has_codex: bool,
    identity: str = "",
) -> dict[str, Any]:
    paths = breakdown_paths(root, file)
    evidence = load_evidence(root, file)
    breakdown, md = load_breakdown(root, file)
    if breakdown and identity and breakdown.get("source_identity") and breakdown.get("source_identity") != identity:
        breakdown = None
        md = ""
    result = dict(base)
    result.setdefault("execution_mode", "codex" if has_codex else "agent_handoff")
    result["evidence"] = evidence
    result["files"] = {
        "json": paths["rel_json"] if paths["json"].is_file() else None,
        "md": paths["rel_md"] if paths["md"].is_file() else None,
        "evidence": paths["rel_evidence"] if paths["evidence"].is_file() else None,
    }
    focus_note = (breakdown or evidence or {}).get("focus_note", "")
    result["handoff_prompt"] = build_agent_breakdown_handoff(
        slug, project.get("title", slug), file, evidence, focus_note=focus_note
    )
    if breakdown is not None and result.get("status") not in {"queued", "running"}:
        result["status"] = "done"
        result["breakdown"] = breakdown
        result["report"] = md
        result["legacy_report"] = False
        if not result.get("message") or result.get("message") == _unbound()["message"]:
            model_name = breakdown.get("model") or "对话 Agent / 手动修订"
            result["message"] = f"结构化拉片已完成（{model_name}），已双格式落盘。"
    elif result.get("status") == "done" and result.get("report"):
        result["breakdown"] = breakdown
        result["legacy_report"] = breakdown is None
    else:
        result["breakdown"] = None
        result["legacy_report"] = False
    return result


def prepare_evidence_for_reference(
    slug: str,
    file: str,
    *,
    focus_note: str = "",
    transcript: str = "",
    srt_text: str = "",
    enable_local_asr: bool = True,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Run zero-model-dependency FFmpeg cut + audio/subtitle extraction and persist to reference/breakdown/."""
    root = project_dir(slug, projects_root)
    project = load_manifest(slug, projects_root)["project"]
    _source_identity(root, file, project["created_at"])
    paths = breakdown_paths(root, file)
    packed = prepare_reference_evidence(
        sandbox_path(root, file),
        paths["dir"],
        project_root=root,
        transcript_text=transcript,
        srt_text=srt_text,
        focus_note=focus_note,
        enable_local_asr=enable_local_asr,
    )
    evidence = packed["evidence"]
    return {
        "status": "ready",
        "evidence": evidence,
        "evidence_file": packed["evidence_file"],
        "handoff_prompt": build_agent_breakdown_handoff(
            slug, project.get("title", slug), file, evidence, focus_note=focus_note
        ),
    }


def get_analysis(slug: str, file: str, projects_root: Path | None = None) -> dict:
    root = project_dir(slug, projects_root)
    project = load_manifest(slug, projects_root)["project"]
    created = project["created_at"]
    identity = _source_identity(root, file, created)
    thread = _bound_thread(root.parent)
    cli = _codex_cli()
    has_codex = bool(thread and cli)

    # Check active/completed background job first so an in-flight re-analysis shows running.
    if thread and sandbox_path(root, f"{JOBS}/jobs.sqlite3").is_file():
        with _database(root, readonly=True) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone():
                job = _get_job(db, thread, file, identity)
                if job:
                    state = _state(root, job)
                    return _enrich_response(root, slug, project, file, state, has_codex=has_codex, identity=identity)

    # Even without Codex binding, a breakdown saved by Antigravity/Agent or manual editing is live.
    breakdown, md = load_breakdown(root, file)
    if breakdown is not None and (not breakdown.get("source_identity") or breakdown.get("source_identity") == identity):
        return _enrich_response(
            root,
            slug,
            project,
            file,
            {"status": "done", "message": "结构化拉片已保存。", "report": md},
            has_codex=has_codex,
            identity=identity,
        )

    if not thread:
        return _enrich_response(root, slug, project, file, _unbound(), has_codex=False, identity=identity)
    if not cli:
        return _enrich_response(
            root,
            slug,
            project,
            file,
            {
                "status": "unavailable",
                "execution_mode": "agent_handoff",
                "message": "暗房未找到本机 Codex 程序；可先抽取镜头证据，再交给反重力或当前对话 Agent 完成拆解。",
            },
            has_codex=False,
            identity=identity,
        )
    return _enrich_response(root, slug, project, file, {"status": "idle"}, has_codex=True, identity=identity)


@contextmanager
def _model_slot(projects: Path):
    while True:
        for slot in range(MAX_WORKERS):
            path = sandbox_path(projects, f".darkroom-analysis-{slot}.lock")
            lock = _try_lock(path, create=True)
            if lock is not None:
                with lock:
                    yield
                return
        time.sleep(0.25)


def _check_input(root: Path, job):
    project = load_manifest(root.name, root.parent)["project"]
    if _bound_thread(root.parent) != job["thread"]:
        raise ManifestError("暗房已绑定另一条对话，请重新提交。")
    if _source_identity(root, job["source"], project["created_at"]) != job["identity"]:
        raise ManifestError("分析期间原片已变化，请重新提交。")
    return project


def _progress(root: Path, job_id: str, status: str, message: str, report: str | None = None):
    if not sandbox_path(root, f"{JOBS}/jobs.sqlite3").is_file():
        return False
    with _database(root) as db:
        changed = db.execute("""
            UPDATE jobs SET status=?, message=?, report=?
            WHERE id=? AND status IN ('auto_queued', 'auto_running')
        """, (status, message, report, job_id))
        return changed.rowcount == 1


def _analyze(root: Path, job: dict, cli: Path, lease, options: dict[str, Any] | None = None):
    job_id = job["id"]
    opts = options or {}
    stage = "准备原片"
    try:
        with _model_slot(root.parent):
            project = _check_input(root, job)
            stage = "读取对话模型"
            if not _progress(root, job_id, "auto_running", "正在读取绑定对话使用的模型。"):
                return
            model = read_chat_model(cli, job["thread"])
            stage = "抽取原片画面与声音证据"
            _progress(root, job_id, "auto_running", "正在检测原片真实切镜并提取高清帧与音轨/字幕线索。")
            with tempfile.TemporaryDirectory(prefix="darkroom-analysis-") as temp:
                workdir = Path(temp)
                evidence_obj: dict[str, Any] | None = None
                use_legacy_hook = prepare_analysis_material is not _REAL_PREPARE_ANALYSIS_MATERIAL
                if use_legacy_hook:
                    images, evidence_text = prepare_analysis_material(sandbox_path(root, job["source"]), workdir)
                    shots_for_prompt: list[dict[str, Any]] = []
                else:
                    paths = breakdown_paths(root, job["source"])
                    packed = prepare_reference_evidence(
                        sandbox_path(root, job["source"]),
                        paths["dir"],
                        project_root=root,
                        transcript_text=str(opts.get("transcript") or ""),
                        srt_text=str(opts.get("srt_text") or ""),
                        focus_note=str(opts.get("focus_note") or ""),
                        enable_local_asr=True,
                    )
                    evidence_obj = packed["evidence"]
                    images = packed["sheet_paths"]
                    evidence_text = evidence_obj["evidence_prompt"]
                    shots_for_prompt = evidence_obj.get("shots") or []

                if not images:
                    raise ManifestError("原片未能抽取到画面，请检查视频后重试。")
                _check_input(root, job)
                platform = load_platforms().get(project["platform"], {})
                prompt = build_breakdown_llm_prompt(project, platform, evidence_text, shots_for_prompt)
                stage = "模型分析"
                _progress(root, job_id, "auto_running", f"正在使用 {model} 生成 5 大制片模块结构化拉片报告。")
                raw_output = analyze_images(cli, model, images, prompt, workdir).strip()
            if not raw_output or len(raw_output.encode("utf-8")) > MAX_REPORT_BYTES:
                raise ManifestError("模型未返回可显示的报告，请重试。")
            _check_input(root, job)

            parsed = parse_json_payload(raw_output)
            if parsed is not None:
                saved = save_breakdown(
                    root.name,
                    job["source"],
                    parsed,
                    projects_root=root.parent,
                    source_identity=job["identity"],
                    model=model,
                    focus_note=str(opts.get("focus_note") or ""),
                )
                report_md = saved["markdown"]
            else:
                # Graceful compatibility when an older mock or freeform model responds in Markdown.
                report_md = raw_output

            _progress(root, job_id, "done", f"结构化拆解已完成，使用模型 {model}。", report_md)
    except Exception as exc:
        message = str(exc) if isinstance(exc, ManifestError) else f"{stage}未完成，请重试。"
        _progress(root, job_id, "failed", message)
    finally:
        lease.close()
        Path(lease.name).unlink(missing_ok=True)


def request_analysis(
    slug: str,
    file: str,
    projects_root: Path | None = None,
    *,
    force: bool = False,
    focus_note: str = "",
    transcript: str = "",
    srt_text: str = "",
) -> dict:
    root = project_dir(slug, projects_root)
    project = load_manifest(slug, projects_root)["project"]
    created = project["created_at"]
    identity = _source_identity(root, file, created)
    thread = _bound_thread(root.parent)
    if not thread:
        return _enrich_response(root, slug, project, file, _unbound(), has_codex=False, identity=identity)
    directory = sandbox_path(root, JOBS)
    directory.mkdir(exist_ok=True)
    with _database(root) as db:
        previous = _get_job(db, thread, file, identity)
        if previous:
            state = _state(root, previous)
            if state["status"] in {"queued", "running"}:
                return _enrich_response(root, slug, project, file, state, has_codex=True, identity=identity)
            if state["status"] == "done" and not force:
                return _enrich_response(root, slug, project, file, state, has_codex=True, identity=identity)
            if previous["status"] in ACTIVE and _thread_id(previous["id"]):
                orphan = sandbox_path(root.parent, f"{WORKER_LOCKS}/{previous['id']}.lock")
                orphan.unlink(missing_ok=True)
        cli = _codex_cli()
        if not cli:
            return _enrich_response(
                root,
                slug,
                project,
                file,
                {
                    "status": "unavailable",
                    "execution_mode": "agent_handoff",
                    "message": "暗房未找到本机 Codex 程序；可先抽取镜头证据，再交给反重力或当前对话 Agent 完成拆解。",
                },
                has_codex=False,
                identity=identity,
            )
        job_id = str(uuid.uuid4())
        sandbox_path(root.parent, WORKER_LOCKS).mkdir(exist_ok=True)
        lease = _try_lock(sandbox_path(root.parent, f"{WORKER_LOCKS}/{job_id}.lock"), create=True)
        if lease is None:
            raise ManifestError("后台任务未能取得执行权，请重试。")
        message = "原片已进入后台重新拆解队列。" if force else "原片已进入后台分析队列。"
        options = {
            "focus_note": str(focus_note or "").strip()[:1000],
            "transcript": str(transcript or "").strip()[:12000],
            "srt_text": str(srt_text or "").strip()[:24000],
        }
        try:
            db.execute("INSERT OR REPLACE INTO jobs VALUES (?, ?, ?, ?, 'auto_queued', ?, NULL, ?)",
                       (job_id, thread, file, identity, message, time.time()))
            job = {"id": job_id, "thread": thread, "source": file, "identity": identity}
            WORKERS.submit(_analyze, root, job, cli, lease, options)
        except BaseException:
            lease.close()
            Path(lease.name).unlink(missing_ok=True)
            raise
    return _enrich_response(root, slug, project, file, {"status": "queued", "message": message}, has_codex=True, identity=identity)
