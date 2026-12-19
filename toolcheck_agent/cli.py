"""Command-line entry point for scenario evaluation."""

import argparse
from pathlib import Path

import yaml

from .agent import AgentError
from .evaluation import compare, load_suite, print_report, run_suite, write_report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Run a YAML scenario suite")
    diff = commands.add_parser("compare", help="Run and compare baseline and candidate")
    for command in (run, diff):
        command.add_argument("suite", type=Path)
        command.add_argument("--model", help="OpenAI model ID; omit for offline replay")
        command.add_argument("--output", type=Path, help="Save a JSON report")
    run.add_argument("--prompt", type=Path)
    diff.add_argument("--baseline-prompt", type=Path)
    diff.add_argument("--candidate-prompt", type=Path)
    args = parser.parse_args(argv)
    try:
        cases = load_suite(args.suite)
        if args.command == "run":
            if args.prompt and not args.model:
                raise ValueError("--prompt requires --model")
            report = run_suite(cases, args.model, args.prompt)
            write_report(args.output, report)
            print_report(report)
            statuses = {row["status"] for row in report["results"]}
            return 2 if "error" in statuses else int("fail" in statuses)

        if args.model and not (args.baseline_prompt and args.candidate_prompt):
            raise ValueError("live comparison requires both prompt files")
        if not args.model and (args.baseline_prompt or args.candidate_prompt):
            raise ValueError("prompt files require --model")
        baseline = run_suite(cases, args.model, args.baseline_prompt)
        candidate = run_suite(cases, args.model, args.candidate_prompt, variant="candidate")
        delta = compare(baseline, candidate)
        write_report(args.output, {"baseline": baseline, "candidate": candidate, **delta})
        for label, report in (("Baseline", baseline), ("Candidate", candidate)):
            print(f"\n{label}")
            print_report(report)
        print(f"\nRegressions: {', '.join(delta['regressions']) or 'none'}")
        print(f"Improvements: {', '.join(delta['improvements']) or 'none'}")
        return 2 if delta["errors"] else int(bool(delta["regressions"]))
    except (AgentError, OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        parser.exit(2, f"Error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
