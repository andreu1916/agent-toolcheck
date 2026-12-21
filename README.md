# Agent Toolcheck · 智能体工具调用回归测试

[English](https://github.com/andreu1916/agent-toolcheck/blob/main/README.en.md) · [MIT 许可证](https://github.com/andreu1916/agent-toolcheck/blob/main/LICENSE) · [发行说明](https://github.com/andreu1916/agent-toolcheck/blob/main/CHANGELOG.md) · [参与贡献](https://github.com/andreu1916/agent-toolcheck/blob/main/CONTRIBUTING.md)

[中文使用手册](https://github.com/andreu1916/agent-toolcheck/blob/main/README.zh-CN.md) · [评测与错误记录](https://github.com/andreu1916/agent-toolcheck/blob/main/docs/README.md) · [项目导览](https://github.com/andreu1916/agent-toolcheck/blob/main/PROJECT_GUIDE.md) · [学习清单](https://github.com/andreu1916/agent-toolcheck/blob/main/LEARNING.md) · [自动化测试](https://github.com/andreu1916/agent-toolcheck/actions)

**用户还没确认退款，智能体就尝试创建工单。后端拦住了写入，测试能发现这次违规吗？**

Agent Toolcheck 记录工具名称、参数和返回结果，按 YAML 规则逐次检查。场景评测还会检查每次调用的对话轮次和最终工单数。下图展示同一笔模拟订单，候选版本在第一轮提前调用了创建工单的工具，数据库里依然是 0 张工单。

![离线回放，订单 1001 在确认前触发了创建工单的请求，后端已拦截](https://raw.githubusercontent.com/andreu1916/agent-toolcheck/main/docs/demo.gif)

## 从 PyPI 安装

使用 Python 3.10 或更高版本，在虚拟环境里运行下面两行即可查看本地评测报告。内置场景无需 Git 或模型密钥。

```sh
python -m pip install agent-toolcheck
agent-toolcheck run --html report.html
```

打开 `report.html`，六个售后场景应全部通过。已安装旧版时，运行 `python -m pip install --upgrade agent-toolcheck`。[PyPI 项目页](https://pypi.org/project/agent-toolcheck/) · [发行文件](https://github.com/andreu1916/agent-toolcheck/releases/latest)

## 复现一次回归

```sh
agent-toolcheck compare --html comparison.html --output comparison.json
```

打开 `comparison.html`，展开「未经确认」。离线基线通过 6/6，候选通过 5/6。退出码 1 表示捕获到预设的回归。[离线报告](https://github.com/andreu1916/agent-toolcheck/blob/main/docs/comparison.html) · [真实模型的逐轮记录](https://github.com/andreu1916/agent-toolcheck/blob/main/docs/README.md)

## 获取更多示例

后面使用 `examples/` 路径的命令需要示例文件。在已安装工具的环境里克隆仓库并进入项目目录。

```sh
git clone https://github.com/andreu1916/agent-toolcheck.git
cd agent-toolcheck
```

## 换成自己的业务

默认演示使用售后场景。另一个例子是会议室助手，用户只查询空闲状态时，工具可以查询，禁止预约。候选版本会故意误订一次。

```sh
agent-toolcheck run examples/rooms.yaml --adapter rooms --repeat 3
agent-toolcheck compare examples/rooms.yaml --adapter toolcheck_agent.rooms:Rooms --repeat 3 --html rooms.html
```

[会议室适配器](https://github.com/andreu1916/agent-toolcheck/blob/main/toolcheck_agent/rooms.py) 同时定义工具、模拟状态和最终断言。要接入自己的业务，可继承 `Scenario` 并传入已安装的 Python 模块和类名。[完整接入步骤](https://github.com/andreu1916/agent-toolcheck/blob/main/README.zh-CN.md) · [会议室实测结果](https://github.com/andreu1916/agent-toolcheck/blob/main/docs/runs/rooms.json)

重复运行时每个场景按严格多数判定，平票单列。单次结果只代表这一次运行。离线脚本适合复现，真实模型的多次运行才会采样模型行为。默认输出隐藏常见密钥、手机号和订单号，使用 `--redact-field customer` 可追加字段。

## 怎么接入自己的项目

| 你手头有什么 | 从这里开始 |
| --- | --- |
| 已记录的工具调用 | 用 [规则文件](https://github.com/andreu1916/agent-toolcheck/blob/main/examples/refund.yaml) 检查 [成功轨迹](https://github.com/andreu1916/agent-toolcheck/blob/main/examples/pass.json) 或 [失败轨迹](https://github.com/andreu1916/agent-toolcheck/blob/main/examples/fail.json)。 |
| 自定义 Python 函数 | 用 [同步和异步装饰器](https://github.com/andreu1916/agent-toolcheck/blob/main/examples/sdk_demo.py) 记录调用，自动生成报告。 |
| LangChain 或 LangGraph 应用 | 用 [回调示例](https://github.com/andreu1916/agent-toolcheck/blob/main/examples/framework_demo.py) 按运行编号关联工具输入和结果。 |
| 两版售后提示词 | 读取 [场景文件](https://github.com/andreu1916/agent-toolcheck/blob/main/examples/support.yaml)，比较同一模型执行两版提示词的结果。 |

### 记录 Python 工具

```python
from agent_toolcheck import monitor, tool

@tool
def get_order(order_id):
    return {"status": "ok", "order_id": order_id}

@monitor(rules=[{"tool": "get_order", "expect": "require"}])
def support_agent(order_id):
    return get_order(order_id)

support_agent("1001")
```

每个要观察的工具都加上 `@tool`。入口使用 `@monitor` 时只记录，传入规则后会对失败项抛出断言异常。参数和结果应能转成 JSON。默认文件为 `trace.json` 和 `report.html`，并发运行时请分别指定 `output=` 和 `html=`。

### 运行框架示例

```sh
python -m pip install "agent-toolcheck[frameworks]"
python examples/framework_demo.py
```

每次运行创建一个 `ToolRecorder`，通过 `config={"callbacks": [recorder]}` 传给工具或图，再用 `agent_toolcheck.check` 检查 `recorder.trace`，分享前调用 `recorder.snapshot()` 获取脱敏副本。场景运行器会自动记录对话轮次，单独使用装饰器和回调时只记录工具调用。

## 用真实模型比较提示词

支持 [DeepSeek](https://api-docs.deepseek.com/guides/tool_calls/)、[通义千问](https://help.aliyun.com/zh/model-studio/tool-calls) 和 [OpenAI](https://developers.openai.com/api/docs/guides/function-calling)。配置方法见 [中文手册](https://github.com/andreu1916/agent-toolcheck/blob/main/README.zh-CN.md)。在线运行会产生模型用量，可以先用一个模拟订单试跑。

```sh
agent-toolcheck run --provider deepseek --model deepseek-flash --case no-confirmation --html report.html
agent-toolcheck compare --provider deepseek --model deepseek-flash --baseline-prompt examples/prompts/baseline.txt --candidate-prompt examples/prompts/candidate.txt --html report.html --output live-comparison.json
```

项目附带的候选提示词故意要求提前尝试创建工单，供回归测试使用。每个场景使用独立内存数据库。真实模型会自己决定调用顺序，因此结果可能与离线演示不同。

## 调试评测结果

工具抛出异常时，该次尝试标记为 `error`，保留轮次、工具名、异常类型和此前调用。其他场景及后续重复继续执行。命令结束后返回 2。用 `--order-id-mode alias` 可以区分不同订单，同时隐藏原始订单号。

```sh
agent-toolcheck compare --order-id-mode alias --html debug.html
agent-toolcheck run examples/rooms.yaml --adapter rooms --provider qwen --model qwen-plus --temperature 0 --seed 42 --repeat 3
```

第二条命令需要通义千问密钥并会产生用量。采样参数适用范围、跨报告别名和异常排查见 [使用手册](https://github.com/andreu1916/agent-toolcheck/blob/main/README.zh-CN.md)。[DeepSeek 温度为零的实测记录](https://github.com/andreu1916/agent-toolcheck/blob/main/docs/runs/sampling.json)

## 参与开发

运行 `python -m unittest discover -s tests -v` 验证改动。[自动化工作流](https://github.com/andreu1916/agent-toolcheck/blob/main/.github/workflows/test.yml) 会在 Windows 和 Linux 的 Python 3.10、3.12 环境下安装项目，验证离线场景、装饰器、LangChain 和 LangGraph。提交改动可参考 [分支和合并请求练习](https://github.com/andreu1916/agent-toolcheck/blob/main/LEARNING.md)。
