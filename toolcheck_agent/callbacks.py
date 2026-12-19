"""在 LangChain 或 LangGraph 的 callbacks 列表中传入 ToolRecorder。"""
import json
from threading import Lock
from copy import deepcopy

from .privacy import redact

from langchain_core.callbacks import BaseCallbackHandler


class ToolRecorder(BaseCallbackHandler):
    def __init__(self):
        self.trace = []
        self.pending = {}
        self.lock = Lock()
        self.seen = set()
        self.issues = []

    def snapshot(self, extra=(), *, order_id_mode="mask"):
        with self.lock:
            return redact(deepcopy(self.trace), extra, order_id_mode=order_id_mode)

    def on_tool_start(self, serialized, input_str, *, run_id, inputs=None, **kwargs):
        arguments = inputs
        if arguments is None:
            try:
                arguments = json.loads(input_str)
            except (TypeError, ValueError):
                arguments = input_str
        if not isinstance(arguments, dict):
            arguments = {"input": arguments}
        call = {"tool": (serialized or {}).get("name") or kwargs.get("name", "unknown"),
                "arguments": arguments, "result": {"status": "pending"}}
        with self.lock:
            if run_id in self.seen:
                self.issues.append("忽略重复的工具开始事件")
                return
            self.seen.add(run_id)
            self.trace.append(call)
            self.pending[run_id] = call

    def _finish(self, run_id, result):
        with self.lock:
            call = self.pending.pop(run_id, None)
            if call is None:
                self.issues.append("结束事件没有匹配的开始事件")
                return
            call["result"] = result

    def on_tool_end(self, output, *, run_id, **kwargs):
        self._finish(run_id, {"status": getattr(output, "status", "ok"),
                              "value": getattr(output, "content", output)})

    def on_tool_error(self, error, *, run_id, **kwargs):
        self._finish(run_id, {"status": "error", "type": type(error).__name__})
