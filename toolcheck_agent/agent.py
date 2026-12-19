"""Run a bounded tool loop with simulated or OpenAI Responses output."""

import json
from pathlib import Path

from .refunds import TOOLS


DEFAULT_PROMPT = """You are a support agent for a fictional store.
Use get_order for order facts and get_policy for policy questions. Cite its source ID.
For a refund request, check the order and call preview_refund. When it returns
awaiting_confirmation, give the user the exact confirmation command it returned.
Only call create_ticket when the latest user message is that exact command.
Use the tool result to report whether the ticket was created. Never invent a ticket ID.
"""


class AgentError(Exception):
    """Model execution failed before the scenario completed."""


class OpenAIBackend:
    def __init__(self, model, prompt, client=None):
        if client is None:
            try:
                from openai import OpenAI
            except ImportError as error:
                raise AgentError("Install the OpenAI extra: pip install -e .[openai]") from error
            try:
                client = OpenAI(timeout=30, max_retries=1)
            except Exception as error:
                raise AgentError("Could not configure OpenAI. Check OPENAI_API_KEY.") from error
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
            raise AgentError(f"OpenAI request failed ({type(error).__name__})") from error
        if getattr(response, "usage", None):
            self.tokens += response.usage.total_tokens
        if response.status != "completed":
            raise AgentError(f"OpenAI response was {response.status}")
        return [item.model_dump(mode="json", exclude_none=True) for item in response.output]


class ReplayBackend:
    """Replay scripted model responses while running the real tool handlers."""

    def __init__(self, turns):
        self.turns = iter(turns)
        self.pending = iter(())

    def respond(self, history):
        if history[-1].get("role") == "user":
            try:
                self.pending = iter(next(self.turns))
            except StopIteration as error:
                raise AgentError("Replay has fewer turns than the scenario") from error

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
                    raise AgentError("Model finished without a text response")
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
        raise AgentError(f"Tool loop exceeded {self.max_steps} steps in turn {self.turn}")


def load_prompt(path: Path | None):
    return DEFAULT_PROMPT if path is None else path.read_text(encoding="utf-8")
