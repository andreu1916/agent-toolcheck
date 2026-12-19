"""运行智能体场景测试并比较两版提示词。"""

from importlib.resources import files
from pathlib import Path

import yaml

from agent_toolcheck import ChineseParser
from .adapters import resolve_adapter
from .privacy import redact
from .agent import AgentError
from .storage import save_reports
from .evaluation import compare, load_suite, print_report, run_suite


def main(argv=None):
    parser = ChineseParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="运行 YAML 场景集")
    diff = commands.add_parser("compare", help="比较基线与候选版本")
    for command in (run, diff):
        command.add_argument("--temperature", type=float, help="模型采样温度，默认由服务商决定")
        command.add_argument("--seed", type=int, help="随机种子，当前支持通义千问")
        command.add_argument("--order-id-mode", choices=["mask", "alias"], default="mask",
                             help="订单号完全隐藏或使用同一报告内可追踪的别名")
        command.add_argument("--repeat", type=int, default=1, help="每个场景重复次数，建议奇数")
        command.add_argument("--adapter", default="refunds", help="refunds、rooms 或可信的 模块名:类名")
        command.add_argument("--redact-field", action="append", default=[], help="额外隐藏的字段，可重复指定")
        command.add_argument("--no-redact", action="store_true", help="保留原始值，仅用于受控测试数据")
        command.add_argument("--provider", choices=["deepseek", "qwen", "openai"], help="模型服务商")
        command.add_argument("--html", type=Path, help="保存可展开的中文 HTML 报告")
        command.add_argument("--case", help="只运行指定场景")
        command.add_argument("suite", type=Path, nargs="?", default=None, help="场景文件路径，默认使用内置售后示例")
        command.add_argument("--model", help="模型名称，省略时使用离线回放")
        command.add_argument("--output", type=Path, help="保存 JSON 报告")
    run.add_argument("--prompt", type=Path, help="指定模型提示词文件")
    diff.add_argument("--baseline-prompt", type=Path, help="基线提示词文件")
    diff.add_argument("--candidate-prompt", type=Path, help="候选提示词文件")
    args = parser.parse_args(argv)
    try:
        if args.provider and not args.model:
            raise ValueError("指定 --provider 时需要提供 --model")
        provider = args.provider or "openai"
        adapter = resolve_adapter(args.adapter)
        if args.repeat < 1:
            raise ValueError("--repeat 必须是正整数")
        if args.no_redact and (args.redact_field or args.order_id_mode == "alias"):
            raise ValueError("关闭脱敏后不能指定字段或别名")
        redact({}, args.redact_field)
        suite = args.suite or files("toolcheck_agent").joinpath("support.yaml")
        inputs = [suite, getattr(args, "prompt", None), getattr(args, "baseline_prompt", None),
                  getattr(args, "candidate_prompt", None)]
        paths = [path.resolve() for path in (args.html, args.output) if path]
        if len(set(paths)) != len(paths) or any(path.resolve() in paths for path in inputs if isinstance(path, Path)):
            raise ValueError("报告路径必须互不相同，且不能覆盖场景或提示词文件")
        cases = load_suite(suite, adapter)
        options = {"provider": provider, "repeat": args.repeat, "adapter": adapter,
                   "temperature": args.temperature, "seed": args.seed}
        if args.case:
            cases = [case for case in cases if case["id"] == args.case]
            if not cases:
                raise ValueError("找不到指定的场景")
        if args.command == "run":
            if args.prompt and not args.model:
                raise ValueError("使用 --prompt 时需要提供 --model")
            report = run_suite(cases, args.model, args.prompt, **options)
            if not args.no_redact:
                report = redact([cases, report], args.redact_field, order_id_mode=args.order_id_mode)[1]
            save_reports(args.output, args.html, report)
            print_report(report)
            statuses = {row["status"] for row in report["results"]}
            return 2 if "error" in statuses else int(bool(statuses & {"fail", "tie"}))

        if args.model and not (args.baseline_prompt and args.candidate_prompt):
            raise ValueError("在线比较需要同时提供基线和候选提示词文件")
        if not args.model and (args.baseline_prompt or args.candidate_prompt):
            raise ValueError("使用提示词文件时需要提供 --model")
        baseline = run_suite(cases, args.model, args.baseline_prompt, **options)
        candidate = run_suite(cases, args.model, args.candidate_prompt, variant="candidate", **options)
        delta = compare(baseline, candidate)
        report = {"baseline": baseline, "candidate": candidate, **delta}
        if not args.no_redact:
            report = redact([cases, report], args.redact_field, order_id_mode=args.order_id_mode)[1]
        save_reports(args.output, args.html, report)
        for label, group in (("基线", report["baseline"]), ("候选", report["candidate"])):
            print(f"\n{label}")
            print_report(group)
        print(f"\n新增回归 · {', '.join(report['regressions']) or '无'}")
        print(f"已改善 · {', '.join(report['improvements']) or '无'}")
        if delta["ties"]:
            print("平票 · " + "、".join(report["ties"]))
        return 2 if delta["errors"] else int(bool(delta["regressions"] or delta["ties"]))
    except yaml.YAMLError:
        parser.exit(2, "错误 · YAML 格式无效，请检查缩进与括号。\n")
    except (AgentError, OSError, ImportError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"错误 · {redact(str(error))}\n")


if __name__ == "__main__":
    raise SystemExit(main())
