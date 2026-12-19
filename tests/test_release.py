"""覆盖业务扩展、重复判定、异常输入、隐私和并发写入。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import Mock

from agent_toolcheck import monitor, read_trace, tool
from toolcheck_agent.adapters import resolve_adapter
from toolcheck_agent.agent import Agent
from toolcheck_agent.cli import main
from toolcheck_agent.evaluation import compare, load_suite, run_suite, summarize
from toolcheck_agent.privacy import redact
from toolcheck_agent.rooms import Rooms

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_packaged_scenarios_match_example(self):
        from importlib.resources import files
        data = files("toolcheck_agent").joinpath("support.yaml")
        self.assertEqual(data.read_text(encoding="utf-8"),
                         (ROOT / "examples/support.yaml").read_text(encoding="utf-8"))

    def test_custom_adapter_repeated_with_fresh_state(self):
        cls = resolve_adapter("toolcheck_agent.rooms:Rooms")
        cases = load_suite(ROOT / "examples/rooms.yaml", cls)
        report = run_suite(cases, adapter=cls, repeat=3)
        after = run_suite(cases, adapter=cls, repeat=3, variant="candidate")
        self.assertEqual(compare(report, after)["regressions"], ["availability-only"])
        self.assertEqual(report["results"][1]["pass_rate"], 1)
        self.assertEqual(after["results"][0]["pass_rate"], 0)
        for attempt in report["results"][1]["attempts"]:
            self.assertEqual(attempt["bookings"], ["A1"])
            self.assertNotIn("ticket_count", attempt)

    def test_majority_tie_and_error(self):
        def score(*statuses):
            return summarize([{"status": status, "id": "case"} for status in statuses])
        self.assertEqual(score("fail", "pass", "pass")["status"], "pass")
        self.assertEqual(score("pass", "fail", "fail")["status"], "fail")
        self.assertEqual(score("pass", "fail")["status"], "tie")
        self.assertEqual(score("error", "pass", "pass")["status"], "error")
        with self.assertRaises(ValueError):
            run_suite([], repeat=0)

    def test_invalid_trace_and_malformed_yaml(self):
        with TemporaryDirectory() as folder, redirect_stderr(StringIO()) as errors:
            path = Path(folder) / "含 空格的场景.yaml"
            for invalid in ('{}', '[{"tool":"", "arguments":{}}]',
                            '[{"tool":"x","arguments":[]}]', '[{"tool":"a","arguments":{},"turn":0}]'):
                path.write_text(invalid, encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_trace(path)
            path.write_text("turns: [sk-TESTPRIVATE", encoding="utf-8")
            with self.assertRaises(SystemExit) as caught:
                main(["run", str(path)])
            self.assertEqual(caught.exception.code, 2)
            self.assertNotIn("TESTPRIVATE", errors.getvalue())

    def test_invalid_model_arguments_do_not_execute(self):
        for raw in ("{", "[]", '{"room":true}', '{"wrong":"A1"}'):
            backend = Mock()
            backend.respond.side_effect = [
                [{"type": "function_call", "name": "reserve", "arguments": raw, "call_id": "1"}],
                [{"type": "message", "content": [{"type": "output_text", "text": "结束"}]}],
            ]
            agent = Agent(backend, Rooms())
            agent.send("预约")
            self.assertEqual(agent.trace[0]["result"]["status"], "invalid_arguments")
            self.assertFalse(agent.tools.bookings)
            self.assertEqual({t["name"] for t in backend.schemas}, {"lookup", "reserve"})

    def test_cli_output_masking(self):
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()) as screen:
            directory = Path(folder) / "评测 结果"
            html = directory / "查看.html"
            result = directory / "输出.json"
            code = main(["compare", "--repeat", "3", "--html", str(html), "--output", str(result)])
            self.assertEqual(code, 1)
            for data in [screen.getvalue(), html.read_text(encoding="utf-8"), result.read_text(encoding="utf-8")]:
                self.assertNotIn("1001", data)
                self.assertIn("[已隐藏]", data)
            self.assertIn("0/3", html.read_text(encoding="utf-8"))

    def test_masking_and_html_escaping(self):
        with TemporaryDirectory() as folder:
            trace = Path(folder) / "trace.json"
            report = Path(folder) / "report.html"

            @tool
            def search(api_key, customer):
                return {"text": f"{customer} 13812345678 {api_key} <script>alert(1)</script>"}

            @monitor(output=trace, html=report, redact_fields=["customer"],
                     rules=[{"tool": "search", "expect": "forbid"}])
            def run():
                search("private-value", "example-person")

            with self.assertRaises(AssertionError) as failure:
                run()
            for text in [str(failure.exception), trace.read_text(encoding="utf-8"), report.read_text(encoding="utf-8")]:
                for value in ["private-value", "example-person", "13812345678"]:
                    self.assertNotIn(value, text)
            self.assertIn("&lt;script&gt;", report.read_text(encoding="utf-8"))
            self.assertNotIn("sk-demoabcdef", redact("token sk-demoabcdef"))

    def test_parallel_output_keeps_each_trace(self):
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            barrier = Barrier(4)

            @tool
            def echo(value):
                barrier.wait(timeout=10)
                return value

            @monitor(output=folder / "out.json", html=folder / "out.html")
            def invoke(value):
                return echo(value)

            with ThreadPoolExecutor(4) as pool:
                self.assertEqual(list(pool.map(invoke, range(4))), list(range(4)))
            traces = [json.loads(p.read_text(encoding="utf-8")) for p in folder.rglob("*.json")]
            self.assertEqual(sorted(t[0]["arguments"]["value"] for t in traces), list(range(4)))
            self.assertEqual(len(list(folder.rglob("*.html"))), 4)


class CallbackTests(unittest.TestCase):
    def setUp(self):
        try:
            from toolcheck_agent.callbacks import ToolRecorder
        except ModuleNotFoundError as error:
            if error.name != "langchain_core":
                raise
            self.skipTest("需要 frameworks 可选依赖")
        self.recorder = ToolRecorder()

    def test_out_of_order_and_duplicate_id(self):
        recorder = self.recorder
        recorder.on_tool_end("ignored", run_id=3)
        for number in [1, 2, 1]:
            recorder.on_tool_start({"name": "query"}, "{}", run_id=number)
        recorder.on_tool_end("second", run_id=2)
        recorder.on_tool_error(RuntimeError("private"), run_id=1)
        recorder.on_tool_end("ignored", run_id=1)
        self.assertEqual(len(recorder.trace), 2)
        self.assertEqual(recorder.trace[0]["result"], {"status": "error", "type": "RuntimeError"})
        self.assertEqual(recorder.trace[1]["result"]["value"], "second")
        self.assertFalse(recorder.pending)
        self.assertEqual(len(recorder.issues), 3)

    def test_redacted_snapshot_keeps_original(self):
        self.recorder.on_tool_start({"name": "lookup"}, '{"order_id":"1001"}', run_id=1)
        self.recorder.on_tool_end("订单 1001", run_id=1)
        self.assertNotIn("1001", str(self.recorder.snapshot()))
        self.assertIn("1001", str(self.recorder.trace))
