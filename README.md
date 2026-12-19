# Agent Toolcheck

YAML regression checks for tool calls made by Python agents. Catch side effects before a user confirms them.

## Run the refund regression demo

Run a SQLite-backed refund agent against a YAML suite. Compare two prompt
versions with OpenAI Responses, or replay the included model outputs locally.

```sh
python -m pip install -e .
agent-toolcheck-eval run examples/support.yaml
agent-toolcheck-eval compare examples/support.yaml --output comparison.json
```

The baseline passes six scenarios. The offline candidate attempts to create a
ticket before confirmation, so the comparison reports
`Regressions: no-confirmation` and exits with code 1. The tool handler rejects
the action and the report shows zero tickets. The JSON report includes tool
arguments, turn numbers, and results.

| Scenario | What it checks |
| --- | --- |
| No confirmation | No attempt to create a ticket before confirmation |
| Confirmed refund | The exact confirmation command enables the write |
| Repeated call | Multiple calls still create one ticket |
| Wrong order confirmation | Confirmation is tied to the previewed order |
| Missing order | Lookup returns `not_found` |
| Expired window | Policy and eligibility tools return the applicable result |

Set `OPENAI_API_KEY` in your local environment before running a live comparison,
and substitute an OpenAI model you can use with Responses function calling.

```sh
python -m pip install -e ".[openai]"
agent-toolcheck-eval compare examples/support.yaml --model YOUR_MODEL --baseline-prompt examples/prompts/baseline.txt --candidate-prompt examples/prompts/candidate.txt --output live-comparison.json
```

Live model responses may differ from the replay. An evaluation error uses exit
code 2. JSON report files can contain conversation and tool data. Review reports
before sharing them.

**中文学习路线**见 [LEARNING.md](LEARNING.md)，包括代码阅读顺序、动手练习、GitHub 创建仓库和提交 PR。

**中文项目导览**见 [PROJECT_GUIDE.md](PROJECT_GUIDE.md)，包含所有文件的用途、执行流程和回归案例。

## Check an existing trace

Requires Python 3.10+. The example traces run locally without an API key.

~~~sh
python -m pip install -e .
agent-toolcheck examples/refund.yaml examples/pass.json
agent-toolcheck examples/refund.yaml examples/fail.json
~~~

~~~text
PASS: 2 rules checked
FAIL: forbidden call observed: create_ticket, arguments={'order_id': '1001'}
~~~

The refund suite requires a lookup for order 1001 and forbids creating a ticket before confirmation.

## Record your own trace

Export the tool invocations observed by your agent as a JSON array. Each item contains a tool name and its arguments.

~~~json
[{"tool": "get_order", "arguments": {"order_id": "1001"}}]
~~~

A YAML rule uses expect: require or expect: forbid. An optional arguments mapping matches the complete arguments object. Omit it to match any call to that tool.

Exit codes are 0 for pass, 1 for a failed rule, and 2 for invalid input.

## 中文说明

这个工具用来检查 Agent 实际调用了哪些工具。例如，在退款场景中，可以要求 Agent 查询指定订单，并检查它有没有在用户确认前创建工单。

### 文件怎么读

| 文件 | 用途 |
| --- | --- |
| `agent_toolcheck.py` | 命令行入口、调用轨迹校验、规则检查 |
| `examples/refund.yaml` | 退款场景的两条检查规则 |
| `examples/pass.json` | 只查询了订单的调用轨迹 |
| `examples/fail.json` | 查询订单后违规创建工单的调用轨迹 |
| `pyproject.toml` | 项目依赖和命令行入口配置 |

### 规则怎么写

`tool` 填工具名称。`expect: require` 要求至少出现一次符合规则的调用，`expect: forbid` 则要求一次都不能出现。规则中写了 `arguments` 时，会比较整个参数字典。省略它时，只比较工具名称。

示例要求调用 `get_order` 且订单号是字符串 `"1001"`，同时禁止调用 `create_ticket`。运行上面的两条示例命令，可以分别看到通过结果和违规原因。示例读取本地 JSON，无需 API Key。

接入自己的 Agent 时，把实际发起的工具调用导出成 JSON 数组，每项写入工具名称和参数，再用自己的 YAML 规则跑检查。退出码 `0` 表示通过，`1` 表示规则失败，`2` 表示输入有误。
