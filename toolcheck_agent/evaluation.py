"""独立执行场景，保留每次结果并按严格多数比较。"""
from contextlib import closing
import json
from pathlib import Path
from time import perf_counter

import yaml

from agent_toolcheck import check
from .adapters import resolve_adapter
from .agent import Agent, AgentError, OpenAIBackend, ReplayBackend, load_prompt
from .providers import ChatBackend
from .report import VERDICTS, SCENARIOS


def validate_replay(case, key):
    script = case[key]
    if not isinstance(script, list) or len(script) != len(case["turns"]):
        raise ValueError(f"{case['id']} 的 {key} 必须与对话轮数一致")
    for calls in script:
        if not isinstance(calls, list):
            raise ValueError("每轮回放必须是工具调用列表")
        for call in calls:
            if (not isinstance(call, dict) or not isinstance(call.get("tool"), str)
                    or not call["tool"].strip() or not isinstance(call.get("arguments", {}), dict)):
                raise ValueError("回放调用需要工具名和有效的参数字典")


def load_suite(path, adapter=None):
    adapter = adapter or resolve_adapter("refunds")
    cases = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("场景文件必须是非空列表")
    ids = set()
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip():
            raise ValueError("每个场景需要非空字符串 id")
        name = case["id"]
        if name in ids:
            raise ValueError(f"场景编号重复 · {name}")
        ids.add(name)
        turns = case.get("turns")
        if not isinstance(turns, list) or not turns or not all(isinstance(t, str) and t.strip() for t in turns):
            raise ValueError(f"{name} 的 turns 必须是非空的字符串列表")
        if not isinstance(case.get("rules"), list):
            raise ValueError(f"{name} 的 rules 必须是列表")
        check([], case["rules"])
        for key in ("replay", "candidate"):
            if key in case:
                validate_replay(case, key)
        adapter.validate(case)
    return cases


def run_once(case, backend, adapter):
    start = perf_counter()
    with closing(adapter()) as tools:
        agent = Agent(backend, tools)
        error = None
        try:
            for message in case["turns"]:
                agent.send(message)
        except AgentError as exc:
            error = str(exc)
        failures = check(agent.trace, case["rules"])
        state = tools.evaluate(case, agent.trace, failures) if not error else {}
        if any(isinstance(call["result"], dict) and call["result"].get("status") in ("unknown_tool", "invalid_arguments") for call in agent.trace):
            failures.append("模型调用了未知工具或传入无效参数")
        result = {
            "duration_ms": round((perf_counter() - start) * 1000), "turns": case["turns"],
            "id": case["id"], "status": "error" if error else "fail" if failures else "pass",
            "error": error, "failures": failures, "trace": agent.trace, "answers": agent.answers,
            "tokens": getattr(backend, "tokens", 0),
        }
        if result.keys() & state.keys():
            raise ValueError("业务断言返回的字段与评测结果重名")
        return {**result, **state}


def summarize(attempts):
    passed = sum(item["status"] == "pass" for item in attempts)
    total = len(attempts)
    if any(item["status"] == "error" for item in attempts):
        status = "error"
    elif 2 * passed == total:
        status = "tie"
    else:
        status = "pass" if 2 * passed > total else "fail"
    return {
        "id": attempts[0]["id"], "status": status, "passed": passed,
        "pass_rate": passed / total, "attempts": attempts,
    }


def run_suite(cases, model=None, prompt=None, variant="baseline", provider="openai",
              *, repeat=1, adapter=None):
    if type(repeat) is not int or repeat < 1:
        raise ValueError("repeat 必须是正整数")
    adapter = adapter or resolve_adapter("refunds")
    instructions = load_prompt(prompt, adapter) if model else None
    tokens = 0
    results = []
    for case in cases:
        attempts = []
        for _ in range(repeat):
            if model and provider != "openai":
                backend = ChatBackend(provider, model, instructions)
            elif model:
                backend = OpenAIBackend(model, instructions)
            else:
                key = "candidate" if variant == "candidate" and "candidate" in case else "replay"
                if key not in case:
                    raise ValueError(f"{case['id']} 缺少离线回放脚本")
                validate_replay(case, key)
                backend = ReplayBackend(case[key])
            row = run_once(case, backend, adapter)
            tokens += row["tokens"]
            attempts.append(row)
        results.append(attempts[0] if repeat == 1 else summarize(attempts))
    return {"model": f"{provider}/{model}" if model else "replay", "repeat": repeat,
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
        "ties": [name for name in before if "tie" in (before[name], after[name])],
    }


def write_report(path: Path | None, report):
    if path is not None:
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def print_report(report):
    for row in report["results"]:
        title = SCENARIOS.get(row["id"], row["id"])
        print(f"{VERDICTS[row['status']]} · {title} ({row['id']})")
        if "attempts" in row:
            print(f"  通过率 {row['passed']}/{len(row['attempts'])} ({row['pass_rate']:.1%})")
        for number, attempt in enumerate(row.get("attempts", [row]), 1):
            for failure in attempt["failures"] + ([attempt["error"]] if attempt["error"] else []):
                print(f"  第 {number} 次 · {failure}")
