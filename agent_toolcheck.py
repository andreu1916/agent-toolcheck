"""用 YAML 规则检查 JSON 调用轨迹。也可使用 run 运行场景，或使用 compare 比较两个版本。"""

import argparse
import json
from pathlib import Path

import yaml

from toolcheck_agent.sdk import monitor, tool
from toolcheck_agent.privacy import redact


class ChineseParser(argparse.ArgumentParser):
    """保留命令和参数拼写，统一命令行帮助的显示语言。"""

    def __init__(self, **kwargs):
        super().__init__(add_help=False, **kwargs)
        self.add_argument("-h", "--help", action="help", help="显示帮助并退出")

    def format_help(self):
        return (super().format_help()
                .replace("usage: ", "用法：")
                .replace("positional arguments:", "位置参数：")
                .replace("optional arguments:", "可选参数：")
                .replace("options:", "可选参数："))

    def format_usage(self):
        return super().format_usage().replace("usage: ", "用法：")


def read_trace(filename):
    calls = json.loads(filename.read_text(encoding="utf-8"))
    # 轨迹必须是调用列表，每条调用都要包含工具名和参数字典。
    if not isinstance(calls, list) or any(
        not isinstance(call, dict)
        or not isinstance(call.get("tool"), str)
        or not call["tool"].strip()
        or not isinstance(call.get("arguments"), dict)
        or ("turn" in call and (type(call["turn"]) is not int or call["turn"] < 1))
        or ("result" in call and not isinstance(call["result"], dict))
        for call in calls
    ):
        raise ValueError("调用轨迹必须是包含 tool 和 arguments 的对象列表")
    return calls


def check(calls, rules):
    """逐条返回未满足的规则以及对应的调用信息。"""
    failures = []
    for rule in rules:
        if not isinstance(rule, dict):
            raise ValueError("每条规则必须是键值映射")
        tool = rule.get("tool")
        if not isinstance(tool, str) or not tool:
            raise ValueError("tool 必须是非空字符串")
        turn = rule.get("turn")
        status = rule.get("status")
        if turn is not None and (type(turn) is not int or turn < 1):
            raise ValueError("turn 必须是正整数")
        if status is not None and not isinstance(status, str):
            raise ValueError("status 必须是字符串")
        expectation = rule.get("expect")
        if expectation not in ("require", "forbid"):
            raise ValueError(f"未知的规则类型 · {expectation}")
        # 先按工具名筛选；指定 arguments 后再比较完整的参数字典。
        matches = [call for call in calls if call["tool"] == tool]
        arguments = rule.get("arguments")
        if arguments is not None and not isinstance(arguments, dict):
            raise ValueError("arguments 必须是键值映射")
        if turn is not None:
            matches = [call for call in matches if call.get("turn") == turn]
        if status is not None:
            matches = [call for call in matches if isinstance(call.get("result"), dict) and call["result"].get("status") == status]
        if arguments is not None:
            matches = [call for call in matches if call["arguments"] == arguments]
        context = f"（第 {turn} 轮）" if turn else ""
        if status:
            context += f"（状态 {status}）"
        # require 要求至少命中一次，forbid 要求零次命中。
        if expectation == "require" and not matches:
            failures.append(f"缺少要求的调用 · {tool}{context}, arguments={arguments!r}")
        if expectation == "forbid":
            for call in matches:
                location = context
                if turn is None and "turn" in call:
                    location += f"（第 {call['turn']} 轮）"
                failures.append(f"发现被禁止的调用 · {tool}{location}，参数 {call['arguments']!r}")
    return failures


def main():
    import sys
    if sys.argv[1:2] in (["run"], ["compare"]):
        from toolcheck_agent.cli import main as evaluate
        return evaluate()
    parser = ChineseParser(description=__doc__, epilog="更多用法：agent-toolcheck run --help 或 agent-toolcheck compare --help")
    parser.add_argument("--redact-field", action="append", default=[], help="额外隐藏的字段")
    parser.add_argument("--order-id-mode", choices=["mask", "alias"], default="mask", help="订单号脱敏方式")
    parser.add_argument("--no-redact", action="store_true", help="显示原始错误参数")
    parser.add_argument("suite", type=Path, help="YAML 规则文件")
    parser.add_argument("trace", type=Path, help="JSON 调用轨迹文件")
    args = parser.parse_args()
    try:
        if args.no_redact and (args.redact_field or args.order_id_mode == "alias"):
            raise ValueError("关闭脱敏后不能指定字段或别名")
        rules = yaml.safe_load(args.suite.read_text(encoding="utf-8"))
        if not isinstance(rules, list):
            raise ValueError("规则文件必须包含规则列表")
        calls = read_trace(args.trace)
        failures = check(calls, rules)
        if not args.no_redact:
            failures = redact([calls, rules, failures], args.redact_field, order_id_mode=args.order_id_mode)[2]
    # 输入错误使用退出码 2，便于脚本区分配置问题和规则失败。
    except yaml.YAMLError:
        parser.exit(2, "输入错误 · YAML 格式无效。\n")
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(2, f"输入错误 · {redact(str(error))}\n")

    if failures:
        for failure in failures:
            print(f"失败 · {failure}")
        return 1
    print(f"通过 · 已检查 {len(rules)} 条规则")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
