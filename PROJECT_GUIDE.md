# Agent Toolcheck 项目梳理

项目检查 Agent 在哪一轮调用了哪个工具、传了什么参数，以及业务数据是否真的写入。示例使用模拟售后订单。离线回放和真实模型共用同一套业务工具与评测逻辑。

## 所有仓库文件

| 文件 | 用途 |
| --- | --- |
| [README.md](README.md) | 中文项目首页，包含安装、离线演示和真实模型运行命令。 |
| [LEARNING.md](LEARNING.md) | 中文学习清单，覆盖代码阅读、动手练习、GitHub 建仓、分支、PR 和合并。 |
| [PROJECT_GUIDE.md](PROJECT_GUIDE.md) | 当前导览，说明各文件的作用和执行流程。 |
| [pyproject.toml](pyproject.toml) | 打包配置，声明 PyYAML 依赖、可选的 OpenAI SDK 和两个命令行入口。 |
| [.gitignore](.gitignore) | 排除虚拟环境、缓存、环境变量文件和默认名称的运行报告。 |
| [agent_toolcheck.py](agent_toolcheck.py) | 检查已有调用轨迹。`read_trace()` 读 JSON，`check()` 按工具名、参数、轮次和结果状态检查 `require`、`forbid` 规则。完整评测也复用 `check()`。 |
| [toolcheck_agent/__init__.py](toolcheck_agent/__init__.py) | 把目录声明为可导入的 Python 包。 |
| [toolcheck_agent/cli.py](toolcheck_agent/cli.py) | 解析 `run` 和 `compare` 命令，接收场景文件、模型和报告路径，打印结果并返回退出码。 |
| [toolcheck_agent/evaluation.py](toolcheck_agent/evaluation.py) | 加载 YAML，为每次运行创建独立业务实例，运行并核对调用轨迹和工单数。比较两版结果并保存 JSON 报告。 |
| [toolcheck_agent/agent.py](toolcheck_agent/agent.py) | 管理多轮对话和工具循环。模型发出调用，Python 执行工具，将结果按 `call_id` 回传，并记录调用。内含离线回放和 OpenAI Responses 两种后端。 |
| [toolcheck_agent/refunds.py](toolcheck_agent/refunds.py) | 模拟订单和工单数据、定义模型可用的工具、检查 14 天退货规则和确认状态，并用 SQLite 唯一约束防止重复建单。 |
| [examples/refund.yaml](examples/refund.yaml) | 最小规则示例，要求查订单 `1001`，禁止创建工单。 |
| [examples/pass.json](examples/pass.json) | 最小示例的通过轨迹，只查订单。 |
| [examples/fail.json](examples/fail.json) | 最小示例的失败轨迹，查完订单还尝试创建工单。 |
| [examples/support.yaml](examples/support.yaml) | 六个完整场景，定义用户对话、断言、预期工单数和离线模型输出。候选回放模拟一次违规调用。 |
| [examples/prompts/baseline.txt](examples/prompts/baseline.txt) | 真实模型基线提示词，要求完成预览并取得确认后再创建工单。 |
| [examples/prompts/candidate.txt](examples/prompts/candidate.txt) | 真实模型候选提示词，故意要求预览后立即尝试建单，用来观察评测是否能捕获违规。 |
| [tests/test_evaluation.py](tests/test_evaluation.py) | 核心测试，覆盖基线对比、确认与幂等、轨迹筛选，以及模拟 OpenAI 客户端的工具结果回传。 |
| [.github/workflows/test.yml](.github/workflows/test.yml) | GitHub Actions 配置。push 或 PR 时在 Python 3.10 和 3.12 上安装项目、运行单元测试、离线基线、SDK 和框架集成示例。 |

`comparison.json` 是运行后生成的本地报告。评测用的是内存 SQLite，仓库中没有数据库文件。

## 新增的 SDK、模型和报告文件

| 文件 | 用途 |
| --- | --- |
| [README.zh-CN.md](README.zh-CN.md) | 中文安装、报告阅读和模型接入手册。 |
| [sdk.py](toolcheck_agent/sdk.py) | 用上下文变量隔离每次调用，为同步和异步函数提供 monitor 和 tool 装饰器。 |
| [callbacks.py](toolcheck_agent/callbacks.py) | 接收 LangChain / LangGraph 工具事件，按 run_id 关联结果和错误。 |
| [providers.py](toolcheck_agent/providers.py) | 连接 DeepSeek 和通义千问，将统一的工具调用轨迹转换成 Chat Completions 消息。OpenAI Responses 仍由 agent.py 处理。 |
| [report.py](toolcheck_agent/report.py) | 将运行结果渲染为独立的 HTML，转义工具输出，显示回归和每轮参数。 |
| [sdk_demo.py](examples/sdk_demo.py) | 给自定义 Python 函数加监控和规则检查。 |
| [framework_demo.py](examples/framework_demo.py) | 运行 LangChain 工具和编译后的 LangGraph 图，并检查回调轨迹。 |
| [test_extensions.py](tests/test_extensions.py) | 验证异步 SDK、报告内容和模拟的 Chat Completions 接口。 |
| [docs/README.md](docs/README.md) · [demo.gif](docs/demo.gif) · [comparison.html](docs/comparison.html) | 演示文件索引、离线轨迹动画和完整示例报告。 |

[错误与评测记录](docs/README.md) 包含上线前的试跑、三轮真实对比和问题复盘。`docs/runs/` 存放模拟订单的原始结果与复测提示词快照，`docs/chinese.html` 展示中文版实测结果。旧 JSON 中保留当时的模型原文与断言，便于逐条核对。

## 如何选择命令

| 命令 | 做什么 |
| --- | --- |
| `agent-toolcheck examples/refund.yaml examples/pass.json` | 根据规则检查一份已有的 JSON 轨迹。 |
| `agent-toolcheck-eval run examples/support.yaml` | 运行六个场景，执行工具并检查结果。 |
| `agent-toolcheck-eval compare examples/support.yaml --output comparison.json` | 跑基线和候选，将回归、改进和轨迹写入报告。 |

## 从命令到报告

```mermaid
flowchart TD
    A["cli.py 加载业务适配器"] --> B["evaluation.py 加载场景"]
    B --> C["agent.py 运行对话"]
    C <--> D["离线回放、DeepSeek、通义千问或 OpenAI"]
    C <--> E["Scenario 调用已注册的工具"]
    E <--> F[("售后数据库或其他模拟状态")]
    C --> G["agent_toolcheck.py 检查轨迹"]
    G --> H["evaluation.py 比较结果并写报告"]
    F --> H
```

以 `no-confirmation` 为例。用户说想退订单 `1001`，但没有确认。基线先查订单，再生成预览。候选也做了这两步，然后在第一轮尝试调用 `create_ticket`。`refunds.py` 返回 `confirmation_required`，工单数仍为 0。`agent.py` 把这次尝试和拒绝结果都写进轨迹，规则检查据此判定失败，比较命令将场景列入 `regressions`。

阅读时先用 `refund.yaml` 和两份 JSON 理解一条规则，再顺着 `support.yaml` → `evaluation.py` → `agent.py` → `refunds.py` 追这个场景。动手练习见 [LEARNING.md](LEARNING.md)。

## 发行版新增文件

| 文件 | 用途 |
| --- | --- |
| [许可证](LICENSE) · [英文首页](README.en.md) · [更新记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md) | 使用授权、英文说明、版本变化与发布方法。 |
| [问题模板](.github/ISSUE_TEMPLATE/bug.md) · [建议模板](.github/ISSUE_TEMPLATE/feature.md) | 向维护者描述可复现的问题或功能需求。 |
| [adapters.py](toolcheck_agent/adapters.py) | 业务工具注册、参数校验、实例生命周期和动态适配器加载。 |
| [rooms.py](toolcheck_agent/rooms.py) · [rooms.yaml](examples/rooms.yaml) | 会议室查询和预约案例。 |
| [源码包清单](MANIFEST.in) | 源码发行包中附带项目说明、示例和历史评测。 |
| [包内场景](toolcheck_agent/support.yaml) | 默认场景由 importlib.resources 读取，安装测试检查与 examples 目录内容一致。 |
| [privacy.py](toolcheck_agent/privacy.py) · [storage.py](toolcheck_agent/storage.py) | 统一脱敏、归档旧输出和串行保存同进程并发报告。 |
| [test_release.py](tests/test_release.py) | 安装资源、业务扩展、多数判定、非法输入、并发、回调及脱敏测试。 |
| [三次实测](docs/runs/rooms.json) · [可展开的报告](docs/rooms.html) | DeepSeek 会议室只读场景的每次执行。 |

场景命令依次经过业务适配器、模型或回放、业务断言、逐次统计、脱敏和报告存储。详情见 [使用手册](README.zh-CN.md)。

## v0.3.1 的调用与排错路径

- [场景运行器](toolcheck_agent/evaluation.py) 隔离每次执行。工具异常从 [智能体循环](toolcheck_agent/agent.py) 记录到轨迹，释放资源的异常追加到同一条结果。
- [模型参数](toolcheck_agent/providers.py) 校验温度和随机种子。[脱敏模块](toolcheck_agent/privacy.py) 生成订单别名。[回归测试](tests/test_resilience.py) 检查异常隔离、采样透传与脱敏。
- [温度实测](docs/runs/sampling.json) · [可视化报告](docs/sampling.html) · [PyPI 可信发布工作流](.github/workflows/publish.yml)
