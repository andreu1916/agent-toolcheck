"""Check recorded agent tool calls against a YAML suite."""

import argparse
import json
from pathlib import Path

import yaml

from toolcheck_agent.sdk import monitor, tool


def read_trace(filename):
    calls = json.loads(filename.read_text(encoding="utf-8"))
    # 轨迹必须是调用列表，每条调用都要包含工具名和参数字典。
    if not isinstance(calls, list) or any(
        not isinstance(call, dict)
        or not isinstance(call.get("tool"), str)
        or not isinstance(call.get("arguments"), dict)
        for call in calls
    ):
        raise ValueError("trace must be a list of {tool, arguments} objects")
    return calls


def check(calls, rules):
    """Return an explanation for each unmet rule."""
    failures = []
    for rule in rules:
        if not isinstance(rule, dict):
            raise ValueError("each rule must be a mapping")
        tool = rule["tool"]
        if not isinstance(tool, str) or not tool:
            raise ValueError("tool must be a nonempty string")
        turn = rule.get("turn")
        status = rule.get("status")
        if turn is not None and (type(turn) is not int or turn < 1):
            raise ValueError("turn must be a positive integer")
        if status is not None and not isinstance(status, str):
            raise ValueError("status must be a string")
        expectation = rule["expect"]
        if expectation not in ("require", "forbid"):
            raise ValueError(f"unknown expectation: {expectation}")
        # 先按工具名筛选；指定 arguments 后再比较完整的参数字典。
        matches = [call for call in calls if call["tool"] == tool]
        arguments = rule.get("arguments")
        if arguments is not None and not isinstance(arguments, dict):
            raise ValueError("arguments must be a mapping")
        if turn is not None:
            matches = [call for call in matches if call.get("turn") == turn]
        if status is not None:
            matches = [call for call in matches if isinstance(call.get("result"), dict) and call["result"].get("status") == status]
        if arguments is not None:
            matches = [call for call in matches if call["arguments"] == arguments]
        context = f" on turn {turn}" if turn else ""
        if status:
            context += f" with status {status}"
        # require 要求至少命中一次，forbid 要求零次命中。
        if expectation == "require" and not matches:
            failures.append(f"missing required call: {tool}{context}, arguments={arguments!r}")
        if expectation == "forbid" and matches:
            failures.append(f"forbidden call observed: {tool}{context}, arguments={matches[0]['arguments']!r}")
    return failures


def main():
    import sys
    if sys.argv[1:2] in (["run"], ["compare"]):
        from toolcheck_agent.cli import main as evaluate
        return evaluate()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    try:
        rules = yaml.safe_load(args.suite.read_text(encoding="utf-8"))
        if not isinstance(rules, list):
            raise ValueError("suite must contain a list of rules")
        failures = check(read_trace(args.trace), rules)
    # 输入错误使用退出码 2，便于脚本区分配置问题和规则失败。
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as error:
        parser.exit(2, f"Input error: {error}\n")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print(f"PASS: {len(rules)} rules checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
