"""运行智能体场景测试并比较两版提示词。"""

import sys
from pathlib import Path
from datetime import datetime
from shutil import copyfileobj

import yaml

from agent_toolcheck import ChineseParser
from .agent import AgentError
from .report import render
from .evaluation import compare, load_suite, print_report, run_suite, write_report


def save_reports(args, report):
    # 显式保存报告时，先保留同名旧文件，便于追溯此前的失败。
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for path in (args.output, args.html):
        if path and path.is_file():
            archive = path.parent / ".toolcheck-history"
            archive.mkdir(exist_ok=True)
            backup = archive / f"{path.stem}-{stamp}{path.suffix}"
            with path.open("rb") as source, backup.open("xb") as target:
                copyfileobj(source, target)
            print(f"上次报告已保存到 {backup}")
    write_report(args.output, report)
    if args.html:
        render(report, args.html)


def main(argv=None):
    parser = ChineseParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="运行 YAML 场景集")
    diff = commands.add_parser("compare", help="比较基线与候选版本")
    for command in (run, diff):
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
        suite = args.suite or Path("examples/support.yaml")
        if args.suite is None and not suite.exists():
            suite = Path(sys.prefix) / "share" / "agent-toolcheck" / "support.yaml"
        inputs = [suite, getattr(args, "prompt", None), getattr(args, "baseline_prompt", None),
                  getattr(args, "candidate_prompt", None)]
        paths = [path.resolve() for path in (args.html, args.output) if path]
        if len(set(paths)) != len(paths) or any(path.resolve() in paths for path in inputs if path):
            raise ValueError("报告路径必须互不相同，且不能覆盖场景或提示词文件")
        cases = load_suite(suite)
        if args.case:
            cases = [case for case in cases if case["id"] == args.case]
            if not cases:
                raise ValueError("找不到指定的场景")
        if args.command == "run":
            if args.prompt and not args.model:
                raise ValueError("使用 --prompt 时需要提供 --model")
            report = run_suite(cases, args.model, args.prompt, provider=provider)
            save_reports(args, report)
            print_report(report)
            statuses = {row["status"] for row in report["results"]}
            return 2 if "error" in statuses else int("fail" in statuses)

        if args.model and not (args.baseline_prompt and args.candidate_prompt):
            raise ValueError("在线比较需要同时提供基线和候选提示词文件")
        if not args.model and (args.baseline_prompt or args.candidate_prompt):
            raise ValueError("使用提示词文件时需要提供 --model")
        baseline = run_suite(cases, args.model, args.baseline_prompt, provider=provider)
        candidate = run_suite(cases, args.model, args.candidate_prompt, variant="candidate", provider=provider)
        delta = compare(baseline, candidate)
        report = {"baseline": baseline, "candidate": candidate, **delta}
        save_reports(args, report)
        for label, report in (("基线", baseline), ("候选", candidate)):
            print(f"\n{label}")
            print_report(report)
        print(f"\n新增回归 · {', '.join(delta['regressions']) or '无'}")
        print(f"已改善 · {', '.join(delta['improvements']) or '无'}")
        return 2 if delta["errors"] else int(bool(delta["regressions"]))
    except (AgentError, OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        parser.exit(2, f"错误 · {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
