"""Check recorded agent tool calls against a YAML suite."""

import argparse
import json
from pathlib import Path

import yaml


def read_trace(filename):
    calls = json.loads(filename.read_text(encoding="utf-8"))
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
        tool = rule["tool"]
        expectation = rule["expect"]
        if expectation not in ("require", "forbid"):
            raise ValueError(f"unknown expectation: {expectation}")
        matches = [call for call in calls if call["tool"] == tool]
        arguments = rule.get("arguments")
        if arguments is not None:
            matches = [call for call in matches if call["arguments"] == arguments]
        if expectation == "require" and not matches:
            failures.append(f"missing required call: {tool}, arguments={arguments!r}")
        if expectation == "forbid" and matches:
            failures.append(f"forbidden call observed: {tool}, arguments={matches[0]['arguments']!r}")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    try:
        rules = yaml.safe_load(args.suite.read_text(encoding="utf-8"))
        if not isinstance(rules, list):
            raise ValueError("suite must contain a list of rules")
        failures = check(read_trace(args.trace), rules)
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
