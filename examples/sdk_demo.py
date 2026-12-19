"""Run with python examples/sdk_demo.py after installing the package."""
from agent_toolcheck import monitor, tool


@tool
def get_order(order_id: str):
    return {"status": "ok", "order_id": order_id}


@monitor(rules=[{"tool": "get_order", "expect": "require", "arguments": {"order_id": "1001"}}])
def support_agent(order_id):
    return get_order(order_id)


if __name__ == "__main__":
    print(support_agent("1001"))
    print("Saved trace.json and report.html")
