"""Read one chat's selected model and run an isolated visual analysis with it."""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import uuid
from contextlib import suppress
from pathlib import Path

from .manifest import ManifestError


MODEL_TIMEOUT = 15
ANALYSIS_TIMEOUT = 300
_MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_CREDENTIAL_STORE = 'cli_auth_credentials_store="auto"'


class CodexAnalysisError(ManifestError):
    """A short actionable message suitable for the workbench."""


def _codex_env() -> dict[str, str]:
    return {name: value for name, value in os.environ.items()
            if name.upper() not in {"OPENAI_API_KEY", "CODEX_API_KEY"}}


def _require_chatgpt_login(cli: Path, workdir: Path, env: dict[str, str]) -> None:
    # login status leaves existing credentials intact, including API-key logins.
    # Use the same store for the check and the isolated exec that ignores config.
    try:
        check = subprocess.run(
            [str(cli), "-c", _CREDENTIAL_STORE, "login", "status"], cwd=workdir, env=env,
            capture_output=True, timeout=MODEL_TIMEOUT, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise CodexAnalysisError("无法确认 Codex 登录，请打开桌面应用并使用 ChatGPT 账户登录后重试。") from None
    output = check.stdout + "\n" + check.stderr
    if check.returncode or not re.search(r"(?im)^Logged in using ChatGPT\b", output):
        raise CodexAnalysisError("后台拆解需要 ChatGPT 账户登录。请在本机 Codex 中使用 ChatGPT 登录后重试。")


def read_chat_model(cli: Path, thread: str) -> str:
    """Read thread metadata over the documented local app-server protocol."""
    try:
        exact_thread = str(uuid.UUID(thread))
    except (ValueError, AttributeError, TypeError):
        raise CodexAnalysisError("暗房绑定的聊天编号无效，请重新绑定。") from None
    if exact_thread != thread.lower():
        raise CodexAnalysisError("暗房绑定的聊天编号无效，请重新绑定。")
    try:
        proc = subprocess.Popen(
            [str(cli), "app-server", "--stdio"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", errors="replace", creationflags=_NO_WINDOW, env=_codex_env(),
        )
    except OSError:
        raise CodexAnalysisError("无法启动本机 Codex，请确认桌面应用可以打开后重试。") from None

    def send(method: str, params: dict, request_id: int | None = None) -> None:
        message = {"method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()

    def response(request_id: int) -> dict:
        for line in proc.stdout:
            event = json.loads(line)
            if event.get("id") == request_id:
                return event.get("result") or {}
        return {}

    expired = threading.Event()

    def stop_on_timeout() -> None:
        expired.set()
        proc.kill()

    # Wait for initialize to finish before sending the read, without blocking
    # a worker forever if a CLI installation stops answering on its pipe.
    watchdog = threading.Timer(MODEL_TIMEOUT, stop_on_timeout)
    watchdog.daemon = True
    watchdog.start()
    try:
        send("initialize", {"clientInfo": {"name": "darkroom", "version": "2.0"}}, 1)
        if not response(1):
            raise CodexAnalysisError("本机 Codex 未能初始化，请更新或重新打开后重试。")
        send("initialized", {})
        send("thread/read", {"threadId": exact_thread, "includeTurns": False}, 2)
        info = response(2).get("thread") or {}
        if info.get("id") != exact_thread:
            raise CodexAnalysisError("无法读取已绑定的聊天，请在原聊天中重新绑定暗房。")
        model = info.get("model")
        if info.get("modelProvider") != "openai" or not isinstance(model, str) or not _MODEL_ID.fullmatch(model):
            raise CodexAnalysisError("无法确认这条聊天所选的 OpenAI 模型，请在 Codex 中检查模型选择后重试。")
        return model
    except CodexAnalysisError:
        raise
    except (OSError, ValueError, AttributeError):
        raise CodexAnalysisError("未能读取已绑定聊天的模型，请确认本机 Codex 可用后重试。") from None
    finally:
        watchdog.cancel()
        proc.kill()
        proc.wait()
        with suppress(OSError):
            proc.stdin.close()
        proc.stdout.close()
        if expired.is_set():
            raise CodexAnalysisError("读取聊天模型超时，请稍后重试。")


def _failure(detail: str) -> CodexAnalysisError:
    text = detail.lower()
    if any(key in text for key in ("quota", "usage limit", "rate limit", "429", "usage_limit")):
        return CodexAnalysisError("当前 Codex 账户已达用量或速率上限，请稍后重试。")
    if any(key in text for key in ("401", "unauthorized", "not logged in", "sign in", "authentication")):
        return CodexAnalysisError("Codex 登录已失效，请重新登录同一账户后重试。")
    if any(key in text for key in ("not supported", "not found", "does not exist", "not available", "403")):
        return CodexAnalysisError("当前 Codex 账户或命令行暂时无法使用所选模型进行识图，请检查模型权限与版本后重试。")
    if any(key in text for key in ("network", "connection", "timed out", "error sending request")):
        return CodexAnalysisError("未能连接 Codex 模型服务，请检查网络后重试。")
    return CodexAnalysisError("Codex 没有返回完整内容，请检查本机登录和网络后重试。")


def analyze_images(cli: Path, model: str, images: list[Path], prompt: str, workdir: Path) -> str:
    """Run a fresh, read-only Codex turn with supplied images as attachments."""
    if not images or not all(image.is_file() for image in images):
        raise CodexAnalysisError("拆解所需的画面不完整，请重新抽帧后重试。")
    return _run_model(cli, model, images, prompt, workdir)


def generate_text(cli: Path, model: str, prompt: str, workdir: Path) -> str:
    """Generate text in a fresh session with the same login and tool isolation."""
    return _run_model(cli, model, [], prompt, workdir)


def _run_model(cli: Path, model: str, images: list[Path], prompt: str, workdir: Path) -> str:
    if not _MODEL_ID.fullmatch(model):
        raise CodexAnalysisError("无法确认生成模型，请重新绑定聊天后重试。")
    env = _codex_env()
    _require_chatgpt_login(cli, workdir, env)
    args = [
        str(cli), "--no-daemon", "-a", "never", "exec",
        "--model", model, "--sandbox", "read-only", "--ephemeral", "--ignore-user-config",
        "--skip-git-repo-check", "--json",
        "-c", _CREDENTIAL_STORE, "-c", 'model_provider="openai"',
        "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0",
        "--enable", "skip_host_skill_discovery",
    ]
    for feature in ("shell_tool", "unified_exec", "apps", "plugins", "image_generation",
                    "hooks", "multi_agent", "multi_agent_v2", "code_mode", "browser_use",
                    "computer_use", "view_image", "memories"):
        args.extend(["--disable", feature])
    for image in images:
        args.extend(["--image", str(image.resolve())])
    args.extend(["--", "-"])
    try:
        run = subprocess.run(
            args, input=prompt, cwd=workdir, timeout=ANALYSIS_TIMEOUT, capture_output=True,
            check=False, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW, env=env,
        )
    except subprocess.TimeoutExpired:
        raise CodexAnalysisError("模型生成超时，请稍后重试。") from None
    except OSError:
        raise CodexAnalysisError("无法启动本机 Codex，请检查安装后重试。") from None

    completed = False
    report = ""
    last_error = ""
    for line in run.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "item.completed":
            item = event.get("item") or {}
            if item.get("type") == "agent_message" and item.get("phase") != "commentary":
                report = str(item.get("text") or "").strip()
        elif kind == "turn.completed":
            completed = True
        elif kind in ("error", "turn.failed"):
            last_error = str(event.get("error") or event.get("message") or "")
            if kind == "turn.failed":
                completed = False
    if run.returncode or not completed or not report:
        raise _failure(last_error + "\n" + run.stderr)
    return report
