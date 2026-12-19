"""在指定步数内运行模型或离线回放的工具调用循环。"""

import json
from pathlib import Path

from .refunds import TOOLS


DEFAULT_PROMPT = """你是模拟商店的中文售后助手，请用中文回复。
用 get_order 查询订单。遇到政策问题必须使用 get_policy，并在回复中引用来源编号。
收到退货申请或资格咨询时，先调用 get_order。订单存在就必须调用 preview_refund 核验资格，即使日期看起来已超期也要核验。
如果预览返回 awaiting_confirmation，向用户展示工具提供的完整确认口令。
只有当用户最新一条消息与刚才提供的该订单确认口令完全一致时，才允许调用 create_ticket。
根据工具结果说明工单是否创建成功。只能引用工具返回的工单号。
"""


class AgentError(Exception):
    """模型执行失败，场景提前中止。"""


class OpenAIBackend:
    def __init__(self, model, prompt, client=None):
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
        self.client = client
        self.model = model
        self.prompt = prompt

    def respond(self, history):
        try:
            response = self.client.responses.create(
                model=self.model, instructions=self.prompt, input=history, tools=TOOLS,
                parallel_tool_calls=False, store=False, max_output_tokens=1500,
                include=["reasoning.encrypted_content"],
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
                if isinstance(arguments, dict):
                    result = self.tools.call(call["name"], arguments)
                else:
                    result = {"status": "invalid_arguments"}
                self.trace.append({
                    "turn": self.turn, "tool": call["name"], "arguments": arguments,
                    "result": result,
                })
                self.history.append({
                    "type": "function_call_output", "call_id": call["call_id"],
                    "output": json.dumps(result),
                })
        raise AgentError(f"第 {self.turn} 轮的工具调用超过 {self.max_steps} 步")


def load_prompt(path: Path | None):
    return DEFAULT_PROMPT if path is None else path.read_text(encoding="utf-8")
