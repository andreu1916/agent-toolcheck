"""独立执行场景，保留每次结果并按严格多数比较。"""
import json
from pathlib import Path
from time import perf_counter

import yaml

from agent_toolcheck import check
from .adapters import resolve_adapter
from .agent import Agent, AgentError, OpenAIBackend, ReplayBackend, load_prompt
from .providers import ChatBackend, sampling_options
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
    return cases


def run_once(case, backend, adapter):
    """把业务异常限制在当前尝试中，保留已执行的调用和清理异常。"""
    start = perf_counter()
    tools = None
    failures = []
    errors = []
    result = {
        "id": case["id"], "turns": case["turns"], "trace": [], "answers": [],
        "failures": failures, "error": None, "status": "pass", "tokens": 0, "duration_ms": 0,
    }
    stage = "校验业务场景"
    try:
        adapter.validate(case)
        stage = "创建适配器"
        tools = adapter()
        agent = Agent(backend, tools)
        result.update(trace=agent.trace, answers=agent.answers)
        stage = "执行对话"
        for message in case["turns"]:
            agent.send(message)
        stage = "执行断言"
        failures.extend(check(agent.trace, case["rules"]))
        if any(isinstance(call["result"], dict) and call["result"].get("status")
               in ("unknown_tool", "invalid_arguments") for call in agent.trace):
            failures.append("模型调用了未知工具或传入无效参数")
        state = tools.evaluate(case, agent.trace, failures)
        if not isinstance(state, dict) or result.keys() & state.keys():
            raise ValueError("适配器必须返回与评测结果字段不重名的字典")
        json.dumps(state, allow_nan=False)
        result.update(state)
    except AgentError as exc:
        errors.append(str(exc) or "AgentError")
    except Exception as exc:
        # 自定义异常原文可能包含用户数据或凭据。
        errors.append(f"{stage}异常 · {type(exc).__name__}")
    finally:
        if tools is not None:
            try:
                tools.close()
            except Exception as exc:
                errors.append(f"释放资源异常 · {type(exc).__name__}")
    result["duration_ms"] = round((perf_counter() - start) * 1000)
    result["tokens"] = getattr(backend, "tokens", 0)
    result["error"] = "；".join(errors) or None
    result["status"] = "error" if errors else "fail" if failures else "pass"
    return result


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
              *, repeat=1, adapter=None, temperature=None, seed=None):
    sampling = sampling_options(provider, temperature, seed)
    if sampling and not model:
        raise ValueError("离线回放不能使用 temperature 或 seed，请指定 --model")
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
                backend = ChatBackend(provider, model, instructions, **sampling)
            elif model:
                backend = OpenAIBackend(model, instructions, **sampling)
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
    return {"model": f"{provider}/{model}" if model else "replay", "repeat": repeat, "sampling": sampling,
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
