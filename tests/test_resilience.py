"""验证单次故障隔离、采样参数和脱敏关联。"""
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from toolcheck_agent.agent import OpenAIBackend
from toolcheck_agent.cli import main
from toolcheck_agent.evaluation import load_suite, run_suite
from toolcheck_agent.privacy import MASK, redact
from toolcheck_agent.providers import ChatBackend
from toolcheck_agent.rooms import Rooms


ROOMS = Path(__file__).resolve().parents[1] / "examples" / "rooms.yaml"


class FaultyRooms(Rooms):
    def reserve(self, room):
        raise RuntimeError("adapter bug with private data")


class IsolationTests(TestCase):
    def test_error_keeps_the_failed_call_and_runs_remaining_cases(self):
        cases = load_suite(ROOMS, FaultyRooms)[::-1]
        failed, passed = run_suite(cases, adapter=FaultyRooms, repeat=2)["results"]
        self.assertEqual(failed["status"], "error")
        self.assertEqual(len(failed["attempts"]), 2)
        for row in failed["attempts"]:
            self.assertIn("RuntimeError", row["error"])
            self.assertNotIn("private data", json.dumps(row))
            self.assertEqual(row["trace"][-1]["result"], {"status": "error", "type": "RuntimeError"})
            self.assertEqual(row["trace"][-1]["turn"], 2)
            self.assertEqual(row["trace"][0]["tool"], "lookup")
        self.assertEqual(passed["pass_rate"], 1)

    def test_setup_evaluation_and_cleanup_errors(self):
        cases = load_suite(ROOMS, Rooms)
        for method in ("validate", "__init__", "begin_turn", "evaluate", "close"):
            with self.subTest(method=method), patch.object(Rooms, method, side_effect=LookupError):
                rows = run_suite(cases, adapter=Rooms)["results"]
                self.assertEqual(len(rows), 2)
                self.assertTrue(all("LookupError" in row["error"] for row in rows))
        with patch.object(FaultyRooms, "close", side_effect=OSError):
            row = run_suite(cases, adapter=FaultyRooms)["results"][1]
            for kind in ("RuntimeError", "OSError"):
                self.assertIn(kind, row["error"])

    def test_interrupt_is_not_swallowed(self):
        with patch.object(Rooms, "begin_turn", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                run_suite(load_suite(ROOMS, Rooms), adapter=Rooms)

    def test_cli_returns_two_and_writes_both_sides(self):
        with TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            path = Path(directory) / "compare.json"
            with patch("toolcheck_agent.cli.resolve_adapter", return_value=FaultyRooms):
                code = main(["compare", str(ROOMS), "--output", str(path)])
            self.assertEqual(code, 2)
            data = json.loads(path.read_text(encoding="utf8"))
            self.assertEqual(len(data["baseline"]["results"]), 2)
            self.assertEqual(len(data["candidate"]["results"]), 2)
            self.assertIn("reserve-on-request", data["errors"])


class SamplingTests(TestCase):
    @patch.dict(os.environ, {"DASHSCOPE_API_KEY": "stub", "DEEPSEEK_API_KEY": "stub"})
    @patch("urllib.request.urlopen")
    def test_sampling_in_both_versions_and_every_attempt(self, send):
        def response(*args, **kwargs):
            return io.BytesIO(b'{"choices":[{"message":{"content":"done"}}]}')
        send.side_effect = response
        with TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            path = Path(directory) / "run.json"
            prompt = Path(directory) / "prompt.txt"
            prompt.write_text("test", encoding="utf8")
            main(["compare", str(ROOMS), "--adapter", "rooms", "--model", "test", "--provider", "qwen",
                  "--temperature", "0", "--seed", "0", "--case", "availability-only", "--repeat", "2",
                  "--output", str(path), "--baseline-prompt", str(prompt), "--candidate-prompt", str(prompt)])
            data = json.loads(path.read_text(encoding="utf8"))
            for group in ("baseline", "candidate"):
                self.assertEqual(data[group]["sampling"], {"temperature": 0, "seed": 0})
            self.assertEqual(send.call_count, 4)
            for call in send.call_args_list:
                payload = json.loads(call.args[0].data)
                self.assertEqual(payload["temperature"], 0)
                self.assertEqual(payload["seed"], 0)
        ChatBackend("deepseek", "test", "system").respond([])
        self.assertNotIn("temperature", json.loads(send.call_args.args[0].data))

    def test_openai_and_invalid_sampling(self):
        client = Mock()
        client.responses.create.return_value = Mock(status="completed", output=[], usage=None)
        OpenAIBackend("test", "prompt", client, temperature=0).respond([])
        self.assertEqual(client.responses.create.call_args.kwargs["temperature"], 0)
        for options in ({"seed": 42}, {"temperature": -1}, {"temperature": float("nan")},
                        {"provider": "qwen", "seed": 2**31}, {"provider": "qwen", "temperature": 2}):
            with self.assertRaises(ValueError):
                run_suite([], model="test", **options)
        with self.assertRaises(ValueError):
            run_suite([], temperature=0)


class AliasTests(TestCase):
    def test_aliases_are_consistent_and_private(self):
        data = [{"order_id": "1001"}, {"orderId": 1002},
                "订单 1001 和 confirm 1002", "调用 {'order_id': '1001'}"]
        with patch.dict(os.environ, {"TOOLCHECK_ALIAS_KEY": "test-secret"}):
            masked = redact(data, order_id_mode="alias")
            self.assertEqual(masked, redact(data, order_id_mode="alias"))
        first, second = masked[0]["order_id"], masked[1]["orderId"]
        self.assertNotEqual(first, second)
        self.assertIn(first, masked[2])
        self.assertIn(second, masked[2])
        self.assertIn(first, masked[3])
        self.assertNotIn("1001", str(masked))
        self.assertEqual(redact(data)[0]["order_id"], MASK)
        self.assertEqual(redact(data, ["order_id"], order_id_mode="alias")[0]["order_id"], MASK)
        secret = {"token": "1001", "order_id": "1001"}
        self.assertEqual(redact(secret, order_id_mode="alias")["order_id"], MASK)
