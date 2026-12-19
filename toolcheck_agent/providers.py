"""Chat Completions adapters for DeepSeek and DashScope (Beijing)."""
import json
import os
import urllib.request

from .agent import AgentError
from .refunds import TOOLS

PROVIDERS = {
    "deepseek": ("https://api.deepseek.com/chat/completions", "DEEPSEEK_API_KEY"),
    "qwen": ("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions", "DASHSCOPE_API_KEY"),
}


def chat_messages(prompt, history):
    messages = [{"role": "system", "content": prompt}]
    for item in history:
        kind = item.get("type")
        if kind == "function_call":
            if "tool_calls" not in messages[-1]:
                messages.append({"role": "assistant", "content": None, "tool_calls": []})
            messages[-1]["tool_calls"].append({
                "type": "function", "id": item["call_id"],
                "function": {"name": item["name"], "arguments": item["arguments"]},
            })
        elif kind == "function_call_output":
            messages.append({"role": "tool", "tool_call_id": item["call_id"], "content": item["output"]})
        elif kind == "message":
            messages.append({"role": "assistant", "content": item["content"][0]["text"]})
        else:
            messages.append(item)
    return messages


class ChatBackend:
    def __init__(self, provider, model, prompt):
        self.tokens = 0
        self.provider = provider
        self.model = model
        self.prompt = prompt
        self.url, key = PROVIDERS[provider]
        self.token = os.getenv(key)
        if not self.token:
            raise AgentError(f"Set {key} to run {provider}")

    def respond(self, history):
        tools = [
            {"type": "function", "function": {k: tool[k] for k in ("name", "description", "parameters")}}
            for tool in TOOLS
        ]
        payload = {
            "model": self.model, "messages": chat_messages(self.prompt, history),
            "tools": tools, "max_tokens": 1024,
        }
        if self.provider == "deepseek":
            payload["thinking"] = {"type": "disabled"}
        else:
            payload["enable_thinking"] = False
        request = urllib.request.Request(
            self.url, data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                data = json.load(response)
            self.tokens += data.get("usage", {}).get("total_tokens", 0)
            choice = data["choices"][0]
            message = choice["message"]
            if choice.get("finish_reason") in ("length", "content_filter"):
                raise AgentError("Model response was interrupted")
            if message.get("tool_calls"):
                return [{
                    "type": "function_call", "call_id": call["id"],
                    "name": call["function"]["name"], "arguments": call["function"]["arguments"],
                } for call in message["tool_calls"]]
            return [{"type": "message", "role": "assistant",
                     "content": [{"type": "output_text", "text": message["content"] or ""}]}]
        except (OSError, KeyError, TypeError, ValueError, IndexError) as exc:
            status = getattr(exc, "code", type(exc).__name__)
            raise AgentError(f"{self.provider} request failed ({status})") from exc
