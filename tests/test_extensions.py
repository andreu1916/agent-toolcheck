import asyncio
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agent_toolcheck import monitor, tool
from toolcheck_agent.cli import main
from toolcheck_agent.providers import ChatBackend, chat_messages


class Extensions(unittest.TestCase):
    def test_sdk(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            trace = path / "trace.json"
            html = path / "report.html"

            @tool
            def lookup(value):
                return value

            @tool
            async def other():
                return "done"

            @monitor(output=trace, html=html, rules=[{"tool": "lookup", "expect": "require"}])
            async def run():
                lookup("<script>alert(1)</script>")
                return await other()

            self.assertEqual(asyncio.run(run()), "done")
            self.assertEqual(len(json.loads(trace.read_text())), 2)
            self.assertNotIn("<script>", html.read_text(encoding="utf-8"))

    def test_previous_failure_report_is_archived(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            path = Path(directory) / "results.json"
            self.assertEqual(main(["compare", "--output", str(path)]), 1)
            previous = path.read_bytes()
            self.assertEqual(main(["run", "--output", str(path)]), 0)
            backups = list((path.parent / ".toolcheck-history").glob("*.json"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_bytes(), previous)

    def test_comparison_report(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            path = Path(directory) / "report.html"
            code = main(["compare", "--html", str(path)])
            self.assertEqual(code, 1)
            report = path.read_text(encoding="utf-8")
            for label in ("基线", "候选", "confirmation_required", "5/6", "6/6"):
                self.assertIn(label, report)

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "stub", "DASHSCOPE_API_KEY": "stub"})
    @patch("urllib.request.urlopen")
    def test_chat_backends(self, send):
        for provider in ("deepseek", "qwen"):
            backend = ChatBackend(provider, "example", "system")
            message = {"tool_calls": [{"id": "abc", "function": {
                "name": "get_policy", "arguments": "{}"}}]}
            send.return_value = io.BytesIO(json.dumps({"choices": [{"message": message}]}).encode())
            output = backend.respond([{"role": "user", "content": "Policy?"}])
            output.append({"type": "function_call_output", "call_id": "abc", "output": "{}"})
            self.assertEqual(chat_messages("prompt", output)[-1]["tool_call_id"], "abc")
