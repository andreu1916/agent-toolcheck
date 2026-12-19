"""业务工具注册、场景生命周期和可选的状态断言。"""
from importlib import import_module


class Scenario:
    """每次运行使用一个新实例。在 __init__ 注册工具，close 释放资源。"""

    prompt = "请调用提供的工具完成用户请求，以工具返回结果为准。"

    def __init__(self):
        self.registry = {}

    def register(self, function, description, **fields):
        """字段名对应工具参数，字段值是 JSON 类型名，所有参数必填。"""
        name = function.__name__
        if name in self.registry:
            raise ValueError(f"重复的工具名 {name}")
        types = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}
        if not set(fields.values()) <= types.keys():
            raise ValueError("工具字段类型不受支持")
        schema = {
            "type": "function", "name": name, "description": description, "strict": True,
            "parameters": {
                "type": "object", "additionalProperties": False,
                "properties": {key: {"type": value} for key, value in fields.items()},
                "required": list(fields),
            },
        }
        self.registry[name] = (function, {k: types[v] for k, v in fields.items()}, schema)

    @property
    def schemas(self):
        return [entry[2] for entry in self.registry.values()]

    def call(self, tool, arguments):
        if tool not in self.registry:
            return {"status": "unknown_tool"}
        function, fields, _ = self.registry[tool]
        if not isinstance(arguments, dict) or arguments.keys() != fields.keys():
            return {"status": "invalid_arguments"}
        for key, kind in fields.items():
            value = arguments[key]
            if type(value) is not kind or (kind is str and not value.strip()):
                return {"status": "invalid_arguments"}
        return function(**arguments)

    @classmethod
    def validate(cls, case):
        """在模型请求前检查业务专属配置。"""

    def begin_turn(self, message):
        """可在此处理确认、取消或其他对话状态。"""

    def evaluate(self, case, trace, failures):
        """可追加断言失败的原因，并返回独立的业务状态字典。"""
        return {}

    def close(self):
        """释放本轮使用的资源。"""


def resolve_adapter(spec):
    if spec == "refunds":
        from .refunds import RefundTools
        return RefundTools
    if spec == "rooms":
        from .rooms import Rooms
        return Rooms
    module, separator, name = spec.partition(":")
    if not (module and separator and name):
        raise ValueError("业务适配器应为 refunds、rooms 或 模块名:类名")
    adapter = getattr(import_module(module), name, None)
    if not isinstance(adapter, type) or not issubclass(adapter, Scenario):
        raise ValueError("业务适配器必须继承 Scenario")
    return adapter
