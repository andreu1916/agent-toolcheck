"""在指定步数内运行模型或离线回放的工具调用循环。"""

import json
from pathlib import Path

from .adapters import resolve_adapter


class AgentError(Exception):
    """模型执行失败，场景提前中止。"""


class OpenAIBackend:
    schemas = ()

    def __init__(self, model, prompt, client=None, *, temperature=None):
        if temperature is not None and (type(temperature) not in (float, int) or not 0 <= temperature <= 2):
            raise ValueError("temperature 必须在 0 和 2 之间")
        if client is None:
            try:
                from openai import OpenAI
            except ImportError as error:
                raise AgentError("请安装 OpenAI 扩展依赖：pip install -e .[openai]") from error
            try:
                client = OpenAI(timeout=30, max_retries=1)
            except Exception as error:
                raise AgentError("无法配置 OpenAI，请检查 OPENAI_API_KEY。") from error
        self.tokens = 0
        self.sampling = {} if temperature is None else {"temperature": temperature}
        self.client = client
        self.model = model
        self.prompt = prompt

    def respond(self, history):
        try:
            response = self.client.responses.create(
                model=self.model, instructions=self.prompt, input=history, tools=self.schemas,
                parallel_tool_calls=False, store=False, max_output_tokens=1500,
                include=["reasoning.encrypted_content"], **self.sampling,
            )
        except Exception as error:
            raise AgentError(f"OpenAI 请求失败 ({type(error).__name__})") from error
        if getattr(response, "usage", None):
            self.tokens += response.usage.total_tokens
        if response.status != "completed":
            raise AgentError(f"OpenAI 响应状态为 {response.status}")
        return [item.model_dump(mode="json", exclude_none=True) for item in response.output]


class ReplayBackend:
    """按脚本回放工具选择并实际执行业务函数。"""

    def __init__(self, turns):
        self.turns = iter(turns)
        self.pending = iter(())

    def respond(self, history):
        if history[-1].get("role") == "user":
            try:
                self.pending = iter(next(self.turns))
            except StopIteration as error:
                raise AgentError("回放轮数少于场景要求") from error

        for index, call in enumerate(self.pending, 1):
            return [{
                "type": "function_call", "call_id": f"replay-{len(history)}-{index}",
                "name": call["tool"], "arguments": json.dumps(call.get("arguments", {})),
            }]
        return [{
            "type": "message", "role": "assistant",
            "content": [{"type": "output_text", "text": "[simulated response]"}],
        }]


class Agent:
    def __init__(self, backend, tools, max_steps=8):
        self.backend = backend
        if hasattr(backend, "schemas"):
            self.backend.schemas = tools.schemas
        self.tools = tools
        self.max_steps = max_steps
        self.history = []
        self.trace = []
        self.answers = []
        self.turn = 0

    def send(self, message):
        self.turn += 1
        self.tools.begin_turn(message)
        self.history.append({"role": "user", "content": message})
        for _ in range(self.max_steps):
            output = self.backend.respond(self.history)
            self.history.extend(output)
            calls = [item for item in output if item["type"] == "function_call"]
            if not calls:
                answer = "\n".join(
                    content["text"]
                    for item in output if item["type"] == "message"
                    for content in item["content"] if content["type"] == "output_text"
                )
                if not answer:
                    raise AgentError("模型结束时没有返回文本")
                self.answers.append(answer)
                return answer
            # 调用结果通过 call_id 回传。同一条轨迹记录尝试与执行结果。
            for call in calls:
                try:
                    arguments = json.loads(call["arguments"])
                except (ValueError, TypeError):
                    arguments = None
                entry = {
                    "turn": self.turn, "tool": call["name"],
                    "arguments": arguments if isinstance(arguments, dict) else {},
                }
                self.trace.append(entry)
                try:
                    if isinstance(arguments, dict):
                        result = self.tools.call(call["name"], arguments)
                    else:
                        result = {"status": "invalid_arguments"}
                    encoded = json.dumps(result, allow_nan=False)
                except Exception as exc:
                    kind = type(exc).__name__
                    entry["result"] = {"status": "error", "type": kind}
                    raise AgentError(f"第 {self.turn} 轮工具调用异常 · {kind}") from exc
                entry["result"] = result
                self.history.append({
                    "type": "function_call_output", "call_id": call["call_id"],
                    "output": encoded,
                })
        raise AgentError(f"第 {self.turn} 轮的工具调用超过 {self.max_steps} 步")


def load_prompt(path: Path | None, adapter=None):
    return (adapter or resolve_adapter("refunds")).prompt if path is None else path.read_text(encoding="utf-8")
