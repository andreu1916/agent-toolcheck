# Agent Toolcheck

[中文首页](https://github.com/andreu1916/agent-toolcheck/blob/main/README.md) · [MIT](https://github.com/andreu1916/agent-toolcheck/blob/main/LICENSE) · [Release notes](https://github.com/andreu1916/agent-toolcheck/blob/main/CHANGELOG.md) · [Contributing](https://github.com/andreu1916/agent-toolcheck/blob/main/CONTRIBUTING.md)

Test Python agent tool calls against YAML rules. Compare prompt versions, inspect each attempt in an offline HTML report, and verify side effects with a scenario adapter.

## Install and try it

Install from [PyPI](https://pypi.org/project/agent-toolcheck/) in a Python 3.10+ virtual environment. These commands use bundled examples and require no API key.

```sh
python -m pip install agent-toolcheck
agent-toolcheck run
agent-toolcheck compare --html report.html --output comparison.json
```

The offline refund example passes 6/6 baseline cases. The candidate attempts to create a ticket before confirmation, so the comparison flags one regression and returns 1. Both versions write zero tickets in that case. Open `report.html` to inspect the trace. The CLI and report interface use Chinese.

## Change the domain

For commands that reference `examples/`, clone the repository and change into its root directory.

```sh
git clone https://github.com/andreu1916/agent-toolcheck.git
cd agent-toolcheck
```

```sh
agent-toolcheck run examples/rooms.yaml --adapter rooms --repeat 3
agent-toolcheck compare examples/rooms.yaml --adapter toolcheck_agent.rooms:Rooms --repeat 3
```

[Rooms](https://github.com/andreu1916/agent-toolcheck/blob/main/toolcheck_agent/rooms.py) registers two tools, simulates room availability and checks the final booking list. Subclass `toolcheck_agent.adapters.Scenario`, register handlers in the constructor and pass an importable `--adapter module:Class`. Each attempt gets a fresh instance. Use trusted Python modules. The [sample YAML](https://github.com/andreu1916/agent-toolcheck/blob/main/examples/rooms.yaml) shows turns, rules and replay scripts. Live runs send the registered tool schemas to the model.

## Test existing code

```python
from agent_toolcheck import monitor, tool

@tool
def lookup(room):
    return {"status": "available", "room": room}

@monitor(rules=[{"tool": "lookup", "expect": "require"}])
def agent():
    return lookup("A1")

agent()
```

The SDK writes `trace.json` and `report.html`. For existing traces, run `agent-toolcheck examples/refund.yaml examples/pass.json`. For LangChain or LangGraph install `python -m pip install "agent-toolcheck[frameworks]"` and run [the callback example](https://github.com/andreu1916/agent-toolcheck/blob/main/examples/framework_demo.py). Check raw data in memory and use `recorder.snapshot()` for a masked copy.

## Live evaluation

Set the corresponding environment variable, then supply a tool-capable model. DeepSeek uses `DEEPSEEK_API_KEY`, Qwen (Beijing) uses `DASHSCOPE_API_KEY`, and OpenAI uses `OPENAI_API_KEY` with `python -m pip install "agent-toolcheck[openai]"`.

```sh
agent-toolcheck run examples/rooms.yaml --adapter rooms --case availability-only --provider deepseek --model deepseek-flash --repeat 3
agent-toolcheck compare --provider deepseek --model deepseek-flash --baseline-prompt examples/prompts/baseline.txt --candidate-prompt examples/prompts/candidate.txt --repeat 3 --html report.html
```

Live requests consume API credits. Each case uses a strict majority of independent attempts. One sample is a single observation. Replaying a fixed script checks reproducibility. Exit 1 indicates a failed run, a new regression in a comparison, or a tie. Errors take priority and return 2. Inspect both sides for failures shared across versions.

## Privacy

Rules use original values. CLI and SDK exports mask known credential fields, common phone patterns and order IDs by default. Add `--redact-field customer` or `@monitor(redact_fields=["customer"])`. Use `--no-redact` or `mask=False` only for controlled fixtures. Free text may contain other personal data. Inspect exports before sharing. The model receives the original input. Previously saved reports in `.toolcheck-history` retain the content of the previous file.

## Troubleshooting and sampling

An exception during scenario validation, setup, tool execution, assertions or cleanup marks the attempt as an error. The report includes the exception type and earlier tool calls. Remaining attempts and cases continue. A failed tool call appears in the trace with status `error`. Errors take priority over a majority verdict.

Use `--temperature 0` on supported live models. Qwen also accepts `--seed 42`. The CLI rejects unsupported seeds. The JSON and HTML reports include the requested settings. Provider changes can affect reproducibility.

Use `--order-id-mode alias` for consistent order labels in a single comparison. Set a private `TOOLCHECK_ALIAS_KEY` for repeatable labels across reports. Explicitly redacting the order field overrides aliases.
