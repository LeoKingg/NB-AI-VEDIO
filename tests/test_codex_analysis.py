from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from engine.codex_analysis import CodexAnalysisError, analyze_images, read_chat_model


THREAD = "3c2367c4-f95c-4232-b49c-857bcd410fd2"
MODEL = "gpt-fixture"
CLI = Path("codex")
CHATGPT_LOGIN = subprocess.CompletedProcess([], 0, "", "Logged in using ChatGPT\n")


class _RequestPipe(io.StringIO):
    def close(self):
        self.messages = [json.loads(line) for line in self.getvalue().splitlines()]
        super().close()


class CodexAnalysisTests(unittest.TestCase):
    def model_process(self, thread):
        response = [
            {"id": 1, "result": {"userAgent": "test"}},
            {"method": "unrelatedNotification", "params": {}},
            {"id": 2, "result": {"thread": thread}},
        ]
        return Mock(stdin=_RequestPipe(), stdout=io.StringIO("\n".join(map(json.dumps, response))))

    def test_reads_only_the_explicit_thread_metadata(self):
        proc = self.model_process({"id": THREAD, "modelProvider": "openai", "model": MODEL})
        with patch("engine.codex_analysis.subprocess.Popen", return_value=proc) as start:
            self.assertEqual(MODEL, read_chat_model(CLI, THREAD))
        self.assertEqual(["codex", "app-server", "--stdio"], start.call_args.args[0])
        self.assertEqual(["initialize", "initialized", "thread/read"], [m["method"] for m in proc.stdin.messages])
        self.assertEqual({"threadId": THREAD, "includeTurns": False}, proc.stdin.messages[-1]["params"])
        proc.kill.assert_called()
        proc.wait.assert_called_once()

    def test_refuses_missing_model_wrong_provider_or_wrong_thread(self):
        for change in ({"id": "other"}, {"modelProvider": "custom"}, {"model": None}, {"model": "-other"}):
            info = {"id": THREAD, "modelProvider": "openai", "model": MODEL, **change}
            with self.subTest(change=change), patch("engine.codex_analysis.subprocess.Popen",
                                                    return_value=self.model_process(info)):
                with self.assertRaises(CodexAnalysisError):
                    read_chat_model(CLI, THREAD)
        with patch("engine.codex_analysis.subprocess.Popen") as start, self.assertRaises(CodexAnalysisError):
            read_chat_model(CLI, "latest")
        start.assert_not_called()

    def test_unresponsive_metadata_process_is_reaped(self):
        stopped = threading.Event()
        proc = Mock(stdin=_RequestPipe())
        proc.kill.side_effect = stopped.set

        class SlowPipe(io.StringIO):
            def __iter__(self):
                if not stopped.wait(1):
                    raise AssertionError("watchdog failed to terminate the CLI")
                return iter(())

        proc.stdout = SlowPipe()
        with patch("engine.codex_analysis.MODEL_TIMEOUT", 0.02), patch(
            "engine.codex_analysis.subprocess.Popen", return_value=proc
        ), self.assertRaisesRegex(CodexAnalysisError, "超时"):
            read_chat_model(CLI, THREAD)
        proc.wait.assert_called_once()

    def test_finished_visual_answer_uses_new_pinned_readonly_turn(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            frames = [work / "接触表 1.jpg", work / "接触表 2.jpg"]
            for frame in frames:
                frame.touch()
            events = [
                {"type": "item.completed", "item": {"type": "agent_message", "phase": "commentary", "text": "稍候"}},
                {"type": "item.completed", "item": {"type": "agent_message", "text": "从远景切到近景。"}},
                {"type": "turn.completed"},
            ]
            answer = subprocess.CompletedProcess([], 0, stdout="\n".join(map(json.dumps, events)), stderr="")
            with patch.dict(os.environ, {"CODEX_API_KEY": "fixture", "OPENAI_API_KEY": "fixture"}), patch(
                "engine.codex_analysis.subprocess.run", side_effect=[CHATGPT_LOGIN, answer]
            ) as run:
                self.assertEqual("从远景切到近景。", analyze_images(CLI, MODEL, frames, "测试指令", work))
            self.assertEqual(["login", "status"], run.call_args_list[0].args[0][-2:])
            for call in run.call_args_list:
                self.assertNotIn("CODEX_API_KEY", call.kwargs["env"])
                self.assertNotIn("OPENAI_API_KEY", call.kwargs["env"])
                self.assertIn('cli_auth_credentials_store="auto"', call.args[0])
            args = run.call_args.args[0]
            self.assertNotIn("resume", args)
            self.assertEqual(MODEL, args[args.index("--model") + 1])
            self.assertEqual("read-only", args[args.index("--sandbox") + 1])
            self.assertIn("--ephemeral", args)
            self.assertIn("--ignore-user-config", args)
            self.assertIn('web_search="disabled"', args)
            flags = {args[i + 1] for i, flag in enumerate(args) if flag == "--disable"}
            self.assertTrue({"plugins", "apps", "hooks", "shell_tool", "unified_exec"} <= flags)
            self.assertEqual([str(p.resolve()) for p in frames],
                             [args[i + 1] for i, flag in enumerate(args) if flag == "--image"])
            self.assertEqual("测试指令", run.call_args.kwargs["input"])
            self.assertEqual(work, run.call_args.kwargs["cwd"])

    def test_stored_api_key_or_missing_login_does_not_start_analysis(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root / "frame.jpeg"
            image.touch()
            for status, detail in ((0, "Logged in using an API key - sk-fixture"), (1, "Not logged in")):
                check = subprocess.CompletedProcess([], status, "", detail)
                with self.subTest(status=status), patch("engine.codex_analysis.subprocess.run", return_value=check) as run:
                    with self.assertRaisesRegex(CodexAnalysisError, "ChatGPT") as error:
                        analyze_images(CLI, MODEL, [image], "拆解", root)
                    self.assertNotIn("sk-fixture", str(error.exception))
                    run.assert_called_once()
                    self.assertEqual(["login", "status"], run.call_args.args[0][-2:])

    def test_timeout_and_incomplete_or_failed_reports_do_not_publish(self):
        cases = [
            (subprocess.TimeoutExpired("codex", 1), "超时"),
            (subprocess.CompletedProcess([], 0, '{"type":"turn.completed"}', ""), "完整"),
            (subprocess.CompletedProcess([], 0, '{"type":"item.completed","item":{"type":"agent_message","text":"部分"}}', ""), "完整"),
            (subprocess.CompletedProcess([], 1, '{"type":"turn.failed","error":{"message":"401 unauthorized"}}', ""), "登录"),
            (subprocess.CompletedProcess([], 1, "", "rate limit exceeded; private diagnostic text"), "上限"),
        ]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root / "shot.png"
            image.touch()
            for value, expected in cases:
                cmd = Mock(side_effect=[CHATGPT_LOGIN, value])
                with self.subTest(expected=expected), patch("engine.codex_analysis.subprocess.run", cmd):
                    with self.assertRaisesRegex(CodexAnalysisError, expected) as error:
                        analyze_images(CLI, MODEL, [image], "拆解", root)
                    self.assertNotIn("private diagnostic", str(error.exception))


if __name__ == "__main__":
    unittest.main()
