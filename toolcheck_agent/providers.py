"""适配 DeepSeek 和阿里云百炼北京地域的对话接口。"""
import json
import os
import urllib.request

from .agent import AgentError

PROVIDERS = {
    "deepseek": ("https://api.deepseek.com/chat/completions", "DEEPSEEK_API_KEY"),
    "qwen": ("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions", "DASHSCOPE_API_KEY"),
}


def sampling_options(provider, temperature, seed):
    options = {}
    if temperature is not None:
        if type(temperature) not in (float, int) or not 0 <= temperature <= 2:
            raise ValueError("temperature 必须在 0 和 2 之间")
        if provider == "qwen" and temperature == 2:
            raise ValueError("通义千问要求 temperature 小于 2")
        options["temperature"] = temperature
    if seed is not None:
        if provider != "qwen":
            raise ValueError(f"当前 {provider} 接口未提供 seed，请改用 --temperature 或切换到 qwen")
        if type(seed) is not int or not 0 <= seed < 2**31:
            raise ValueError("seed 必须是 0 至 2147483647 之间的整数")
        options["seed"] = seed
    return options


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
    def __init__(self, provider, model, prompt, *, temperature=None, seed=None):
        self.sampling = sampling_options(provider, temperature, seed)
        self.tokens = 0
        self.provider = provider
        self.model = model
        self.prompt = prompt
        self.url, key = PROVIDERS[provider]
        self.token = os.getenv(key)
        if not self.token:
            raise AgentError(f"使用 {provider} 前请设置 {key}")

    schemas = ()

    def respond(self, history):
        tools = [
            {"type": "function", "function": {k: tool[k] for k in ("name", "description", "parameters")}}
            for tool in self.schemas
        ]
        payload = {
            "model": self.model, "messages": chat_messages(self.prompt, history),
            "tools": tools, "max_tokens": 1024, **self.sampling,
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
                raise AgentError("模型响应被中断")
            if message.get("tool_calls"):
                return [{
                    "type": "function_call", "call_id": call["id"],
                    "name": call["function"]["name"], "arguments": call["function"]["arguments"],
                } for call in message["tool_calls"]]
            return [{"type": "message", "role": "assistant",
                     "content": [{"type": "output_text", "text": message["content"] or ""}]}]
        except (OSError, KeyError, TypeError, ValueError, IndexError) as exc:
            status = getattr(exc, "code", type(exc).__name__)
            raise AgentError(f"{self.provider} 请求失败 ({status})") from exc
