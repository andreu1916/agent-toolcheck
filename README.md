# Agent Toolcheck

YAML regression checks for tool calls made by Python agents. Catch side effects before a user confirms them.

## Quick start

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
