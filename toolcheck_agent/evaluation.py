"""独立执行每个评测场景，比较两个版本的结果。"""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import perf_counter

from .providers import ChatBackend
from .report import VERDICTS, SCENARIOS

import yaml

from agent_toolcheck import check

from .agent import Agent, AgentError, OpenAIBackend, ReplayBackend, load_prompt
from .refunds import RefundTools


def load_suite(path):
    cases = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("场景文件必须是非空列表")
    ids = set()
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]:
            raise ValueError("每个场景需要非空字符串 id")
        name = case["id"]
        if name in ids:
            raise ValueError(f"场景编号重复 · {name}")
        ids.add(name)
        turns = case.get("turns")
        if not isinstance(turns, list) or not turns or not all(isinstance(turn, str) for turn in turns):
            raise ValueError(f"{name}: turns 必须是非空的字符串列表")
        if not isinstance(case.get("rules"), list):
            raise ValueError(f"{name}: rules 必须是列表")
        count = case.get("ticket_count")
        if type(count) is not int or count < 0:
            raise ValueError(f"{name}: ticket_count 必须是非负整数")
        if type(case.get("verify_ticket_retry", False)) is not bool:
            raise ValueError(f"{name}: verify_ticket_retry 必须是布尔值")
        check([], case["rules"])
    return cases


def verify_ticket_retry(tools, trace):
    """由评测器单独重试已确认的写入，核对工单号。"""
    successful = [
        call for call in trace
        if call["tool"] == "create_ticket" and call["result"]["status"] == "ok"
    ]
    if not successful:
        return {"status": "missing_initial_write"}
    original = successful[0]
    repeated = tools.call("create_ticket", original["arguments"])
    return {
        "status": "ok" if repeated == original["result"] else "mismatch",
        "original": original["result"], "retry": repeated,
    }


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
                raise ValueError(f"{case['id']}: 回放脚本必须与对话轮数一致")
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
            retry = None
            if case.get("verify_ticket_retry") and not error:
                retry = verify_ticket_retry(tools, agent.trace)
                if retry["status"] != "ok":
                    failures.append("重试未返回原工单")
            count = tools.ticket_count()
            if count != case["ticket_count"]:
                failures.append(f"预期 {case['ticket_count']} 张工单，实际 {count} 张")
            tokens += getattr(backend, "tokens", 0)
            results.append({
                "duration_ms": round((perf_counter() - start) * 1000), "turns": case["turns"],
                "id": case["id"], "status": "error" if error else "fail" if failures else "pass",
                "ticket_retry": retry,
                "error": error, "failures": failures, "ticket_count": count,
                "trace": agent.trace, "answers": agent.answers,
            })
    return {"model": f"{provider}/{model}" if model else "replay",
            "tokens": tokens if model and tokens else None, "results": results}


def compare(baseline, candidate):
    before = {row["id"]: row["status"] for row in baseline["results"]}
    after = {row["id"]: row["status"] for row in candidate["results"]}
    if before.keys() != after.keys():
        raise ValueError("两份报告的场景编号不一致")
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
        print(f"{VERDICTS[row['status']]} · {SCENARIOS.get(row['id'], row['id'])} ({row['id']})")
        if row["error"]:
            print(f"  {row['error']}")
        for failure in row["failures"]:
            print(f"  {failure}")
