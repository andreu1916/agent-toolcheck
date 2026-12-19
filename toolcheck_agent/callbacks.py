"""Pass ToolRecorder in the callbacks list of a LangChain or LangGraph invocation."""
import json
from threading import Lock

from langchain_core.callbacks import BaseCallbackHandler


class ToolRecorder(BaseCallbackHandler):
    def __init__(self):
        self.trace = []
        self.pending = {}
        self.lock = Lock()

    def on_tool_start(self, serialized, input_str, *, run_id, inputs=None, **kwargs):
        arguments = inputs
        if arguments is None:
            try:
                arguments = json.loads(input_str)
            except ValueError:
                arguments = input_str
        if not isinstance(arguments, dict):
            arguments = {"input": arguments}
        call = {"tool": (serialized or {}).get("name") or kwargs.get("name", "unknown"),
                "arguments": arguments, "result": {"status": "pending"}}
        with self.lock:
            self.trace.append(call)
            self.pending[run_id] = call

    def _finish(self, run_id, result):
        with self.lock:
            self.pending.pop(run_id)["result"] = result

    def on_tool_end(self, output, *, run_id, **kwargs):
        self._finish(run_id, {"status": getattr(output, "status", "ok"),
                              "value": getattr(output, "content", output)})

    def on_tool_error(self, error, *, run_id, **kwargs):
        self._finish(run_id, {"status": "error", "type": type(error).__name__})
