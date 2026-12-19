"""Run independent scenarios and compare their verdicts."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import perf_counter

from .providers import ChatBackend

import yaml

from agent_toolcheck import check

from .agent import Agent, AgentError, OpenAIBackend, ReplayBackend, load_prompt
from .refunds import RefundTools


def load_suite(path):
    cases = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("suite must be a nonempty list of scenarios")
    ids = set()
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]:
            raise ValueError("each scenario needs a nonempty string id")
        name = case["id"]
        if name in ids:
            raise ValueError(f"duplicate scenario id: {name}")
        ids.add(name)
        turns = case.get("turns")
        if not isinstance(turns, list) or not turns or not all(isinstance(turn, str) for turn in turns):
            raise ValueError(f"{name}: turns must be a nonempty list of strings")
        if not isinstance(case.get("rules"), list):
            raise ValueError(f"{name}: rules must be a list")
        count = case.get("ticket_count")
        if type(count) is not int or count < 0:
            raise ValueError(f"{name}: ticket_count must be a nonnegative integer")
        check([], case["rules"])
    return cases


def run_suite(cases, model=None, prompt=None, variant="baseline", provider="openai"):
    tokens = 0
    results = []
    for case in cases:
        start = perf_counter()
        if model and provider != "openai":
            backend = ChatBackend(provider, model, load_prompt(prompt))
        elif model:
            backend = OpenAIBackend(model, load_prompt(prompt))
        else:
            baseline = case["replay"]
            replay = case.get("candidate", baseline) if variant == "candidate" else baseline
            if len(replay) != len(case["turns"]):
                raise ValueError(f"{case['id']}: replay must have one entry per user turn")
            backend = ReplayBackend(replay)

        # 每个场景使用独立数据库，两次评测也互不共享工单。
        with closing(sqlite3.connect(":memory:")) as db:
            tools = RefundTools(db)
            agent = Agent(backend, tools)
            error = None
            try:
                for message in case["turns"]:
                    agent.send(message)
            except AgentError as exc:
                error = str(exc)
            failures = check(agent.trace, case["rules"])
            count = tools.ticket_count()
            if count != case["ticket_count"]:
                failures.append(f"expected {case['ticket_count']} ticket(s), found {count}")
            tokens += getattr(backend, "tokens", 0)
            results.append({
                "duration_ms": round((perf_counter() - start) * 1000), "turns": case["turns"],
                "id": case["id"], "status": "error" if error else "fail" if failures else "pass",
                "error": error, "failures": failures, "ticket_count": count,
                "trace": agent.trace, "answers": agent.answers,
            })
    return {"model": f"{provider}/{model}" if model else "replay",
            "tokens": tokens if model and tokens else None, "results": results}


def compare(baseline, candidate):
    before = {row["id"]: row["status"] for row in baseline["results"]}
    after = {row["id"]: row["status"] for row in candidate["results"]}
    if before.keys() != after.keys():
        raise ValueError("cannot compare reports with different scenario IDs")
    return {
        "regressions": [name for name in before if before[name] == "pass" and after[name] == "fail"],
        "improvements": [name for name in before if before[name] == "fail" and after[name] == "pass"],
        "errors": [name for name in before if "error" in (before[name], after[name])],
    }


def write_report(path: Path | None, report):
    if path is not None:
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def print_report(report):
    for row in report["results"]:
        print(f"{row['status'].upper()}: {row['id']}")
        if row["error"]:
            print(f"  {row['error']}")
        for failure in row["failures"]:
            print(f"  {failure}")
