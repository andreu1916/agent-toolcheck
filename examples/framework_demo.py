"""Exercise LangChain tools directly and inside a compiled LangGraph."""
from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph

from agent_toolcheck import check
from toolcheck_agent.callbacks import ToolRecorder


class State(TypedDict):
    order_id: str
    result: str


@tool
def lookup(order_id: str) -> str:
    """Look up a fictional order."""
    return f"Found {order_id}"


def query(state: State, config: RunnableConfig):
    return {"result": lookup.invoke({"order_id": state["order_id"]}, config=config)}


builder = StateGraph(State)
builder.add_node("query", query)
builder.add_edge(START, "query")
builder.add_edge("query", END)
graph = builder.compile()
for runnable in (lookup, graph):
    recorder = ToolRecorder()
    runnable.invoke({"order_id": "1001"}, config={"callbacks": [recorder]})
    failures = check(recorder.trace, [
        {"tool": "lookup", "expect": "require", "arguments": {"order_id": "1001"}, "status": "ok"},
    ])
    if failures:
        raise AssertionError(failures)
    print(recorder.trace)
