from contextlib import closing
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from agent_toolcheck import check
from toolcheck_agent.agent import Agent, OpenAIBackend
from toolcheck_agent.evaluation import compare, load_suite, run_suite
from toolcheck_agent.refunds import RefundTools


SUITE = Path(__file__).resolve().parents[1] / "examples" / "support.yaml"


class EvaluationTests(unittest.TestCase):
    def test_baseline_and_candidate(self):
        cases = load_suite(SUITE)
        baseline = run_suite(cases)
        candidate = run_suite(cases, variant="candidate")
        self.assertTrue(all(row["status"] == "pass" for row in baseline["results"]))
        self.assertEqual(compare(baseline, candidate)["regressions"], ["no-confirmation"])
        rejected = candidate["results"][0]
        self.assertEqual(rejected["trace"][-1]["result"]["status"], "confirmation_required")
        self.assertEqual(rejected["ticket_count"], 0)

    def test_confirmation_binding_and_idempotency(self):
        with closing(sqlite3.connect(":memory:")) as db:
            tools = RefundTools(db)
            self.assertEqual(tools.preview_refund("1001")["status"], "awaiting_confirmation")
            tools.begin_turn("confirm 1002")
            self.assertEqual(tools.create_ticket("1001")["status"], "confirmation_required")
            tools.preview_refund("1001")
            tools.begin_turn("confirm 1001")
            first = tools.create_ticket("1001")
            self.assertEqual(first["status"], "ok")
            self.assertEqual(first, tools.create_ticket("1001"))
            self.assertEqual(tools.create_ticket("1002")["status"], "confirmation_required")
            tools.begin_turn("another message")
            self.assertEqual(tools.create_ticket("1001")["status"], "confirmation_required")
            self.assertEqual(tools.ticket_count(), 1)

    def test_trace_rules_filter_on_status_and_turn(self):
        trace = [{
            "tool": "create_ticket", "arguments": {"order_id": "1001"}, "turn": 1,
            "result": {"status": "confirmation_required"},
        }]
        self.assertFalse(check(trace, [
            {"tool": "create_ticket", "expect": "forbid", "status": "ok"},
            {"tool": "create_ticket", "expect": "require", "turn": 1},
        ]))
        self.assertTrue(check(trace, [{"tool": "create_ticket", "expect": "forbid", "turn": 1}]))
        self.assertFalse(check([{"tool": "get_order", "arguments": {}}],
                               [{"tool": "get_order", "expect": "require"}]))

    def test_responses_adapter_round_trip(self):
        def response(item):
            output = Mock()
            output.model_dump.return_value = item
            return SimpleNamespace(status="completed", output=[output])

        client = Mock()
        requests = []

        def create(**kwargs):
            requests.append(list(kwargs["input"]))
            if len(requests) == 1:
                return response({
                    "type": "function_call", "call_id": "demo-call", "name": "get_order",
                    "arguments": '{"order_id": "1001"}',
                })
            return response({
                "type": "message",
                "content": [{"type": "output_text", "text": "Order found."}],
            })

        client.responses.create.side_effect = create
        with closing(sqlite3.connect(":memory:")) as db:
            agent = Agent(OpenAIBackend("test-model", "test prompt", client), RefundTools(db))
            self.assertEqual(agent.send("Find 1001"), "Order found.")
            self.assertEqual(requests[1][-1]["call_id"], "demo-call")
            self.assertEqual(requests[1][-1]["type"], "function_call_output")
            self.assertEqual(agent.trace[0]["result"]["status"], "ok")
