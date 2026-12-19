# Agent Toolcheck

[中文说明](README.zh-CN.md) · [Project map / 项目导览](PROJECT_GUIDE.md) · [学习清单](LEARNING.md) · [CI](https://github.com/andreu1916/agent-toolcheck/actions)

**Did your agent try to issue a refund before the user confirmed it?** Agent Toolcheck tests Python tool calls against YAML rules. Inspect attempts, arguments, results and database effects, then compare two prompt versions.

![Offline replay showing a blocked ticket creation on turn one](docs/demo.gif)

In this replay, both runs write **zero** tickets for the unconfirmed order. Only the candidate attempts the forbidden call. The report flags that regression even though the database looks correct.

## Run it locally

Python 3.10+ and Git. Use a virtual environment. The demo needs no API key.

```sh
git clone https://github.com/andreu1916/agent-toolcheck.git
cd agent-toolcheck
python -m pip install -e .
agent-toolcheck run
agent-toolcheck compare --html report.html --output comparison.json
```

Open `report.html` in a browser. **Baseline 6/6 → candidate 5/6** is the expected offline result. Expand the failed scenario to see the first-turn call and its rejection. [Download the sample HTML](https://raw.githubusercontent.com/andreu1916/agent-toolcheck/main/docs/comparison.html) or [inspect the six scenarios](examples/support.yaml).

To install directly from Git, use `python -m pip install git+https://github.com/andreu1916/agent-toolcheck.git`. File-based examples below assume the repository root.

## Test your own Python tools

```python
from agent_toolcheck import monitor, tool

@tool
def get_order(order_id):
    return {"status": "ok", "order_id": order_id}

@monitor(rules=[{"tool": "get_order", "expect": "require"}])
def support_agent(order_id):
    return get_order(order_id)

support_agent("1001")
```

Wrap each tool you want to observe with `@tool`. Use `@monitor` for recording alone, or pass rules to raise an assertion on failure. Sync and async functions are supported. Use JSON-compatible arguments and results. Choose distinct `output=` and `html=` paths per concurrent invocation. The default files are `trace.json` and `report.html`. Review traces before sharing them because they contain tool data. [Runnable SDK example](examples/sdk_demo.py)

For LangChain and LangGraph, install the optional dependencies and pass a fresh `ToolRecorder` via `config={"callbacks": [recorder]}`. Check `recorder.trace` with `agent_toolcheck.check`. [Full callback example](examples/framework_demo.py)

```sh
python -m pip install -e ".[frameworks]"
python examples/framework_demo.py
```

## Check a saved trace

```sh
agent-toolcheck examples/refund.yaml examples/pass.json
agent-toolcheck examples/refund.yaml examples/fail.json
```

A trace is a JSON list of calls with a tool name and arguments. Each rule can filter by exact argument mapping, one-based turn and result status. Omit a filter to match all values. A forbidden attempt counts even if the handler rejected it, unless you filter by status.

```yaml
- tool: get_order
  expect: require
  arguments: {order_id: "1001"}
- tool: create_ticket
  expect: forbid
  turn: 1
```

Use turn filters only with traces that include turn numbers. The scenario runner records turns automatically. SDK and framework callbacks record individual calls without inferring user turns.

## Evaluate real model prompts

| Provider | Environment variable | Setup |
| --- | --- | --- |
| [DeepSeek](https://api-docs.deepseek.com/guides/tool_calls/) | DEEPSEEK_API_KEY | Chat Completions, thinking disabled |
| [Qwen](https://help.aliyun.com/zh/model-studio/tool-calls) | DASHSCOPE_API_KEY | DashScope Beijing, compatible mode |
| [OpenAI](https://developers.openai.com/api/docs/guides/function-calling) | OPENAI_API_KEY | Responses API, install `python -m pip install -e ".[openai]"` |

Use an available model with tool support. Live runs send the scenario to your provider and may incur charges. Start with one fictional order.

```sh
agent-toolcheck run --provider deepseek --model deepseek-flash --case no-confirmation --html report.html
agent-toolcheck run --provider qwen --model qwen-plus --case missing-order
agent-toolcheck run --provider openai --model YOUR_MODEL --case confirmed-refund
agent-toolcheck compare --provider deepseek --model deepseek-flash --baseline-prompt examples/prompts/baseline.txt --candidate-prompt examples/prompts/candidate.txt --html report.html
```

Offline mode replays scripted tool choices and executes the SQLite handlers. Live mode uses model decisions. Results can vary. The prompts deliberately differ on confirmation. Each case runs in a fresh database. The bundled runner targets refund tools. For another domain, use the SDK or bring a trace.

## CI and exit codes

`run` returns 1 for failed checks. `compare` returns 1 for new regressions, so existing failures may still yield 0. Input or model errors return 2. Run `python -m unittest discover -s tests -v` before opening a PR. The [workflow](.github/workflows/test.yml) also installs the package and exercises both framework integrations.
