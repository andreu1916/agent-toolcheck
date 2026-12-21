# Agent Toolcheck 中文使用手册

[English](README.en.md) · [MIT 许可证](LICENSE) · [项目首页](README.md) · [错误记录](docs/README.md) · [项目文件导览](PROJECT_GUIDE.md) · [从零开发和 GitHub 操作清单](LEARNING.md)

**用户还没确认退款，Agent 就尝试开工单。即使后端拦住了，测试怎么发现这个问题？**

![订单 1001 的离线回放](docs/demo.gif)

项目记录每次工具调用的轮次、参数和结果，再按 YAML 规则判定。示例里，两版程序对未确认订单都写入 0 张工单。候选版本在第一轮调用了禁止的工具，因此被标记为回归。

## 在 Windows 上跑通演示

在 PowerShell 里执行。已克隆的项目可以从创建虚拟环境开始。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install agent-toolcheck
.\.venv\Scripts\agent-toolcheck.exe run
.\.venv\Scripts\agent-toolcheck.exe compare --html report.html --output comparison.json
Start-Process .\report.html
```

基线通过 6 项，候选通过 5 项。比较命令返回 1 是演示预期。报告中展开红色的「未经确认」，检查第三次调用的参数和返回值。也可以下载[示例报告](https://raw.githubusercontent.com/andreu1916/agent-toolcheck/main/docs/comparison.html)后用浏览器打开。

升级已安装的版本可执行 `python -m pip install --upgrade agent-toolcheck`。从 [PyPI](https://pypi.org/project/agent-toolcheck/) 安装后即可使用内置售后场景。后文引用 `examples/` 的命令需要先获取仓库并在仓库根目录运行。下面的 PowerShell 命令沿用刚才创建的虚拟环境。

```powershell
.\.venv\Scripts\Activate.ps1
git clone https://github.com/andreu1916/agent-toolcheck.git
cd agent-toolcheck
```

## 根据自己的项目选入口

| 你的情况 | 操作 |
| --- | --- |
| 已有 JSON 调用日志 | 参考 [pass.json](examples/pass.json) 和 [refund.yaml](examples/refund.yaml)，运行 `agent-toolcheck examples/refund.yaml examples/pass.json`。 |
| 自己写了 Python Agent | 在工具函数上加 `@tool`，在入口上加 `@monitor`。默认生成 trace.json 和 report.html。[完整示例](examples/sdk_demo.py) |
| 使用 LangChain 或 LangGraph | 安装 `python -m pip install "agent-toolcheck[frameworks]"`，运行 `python examples/framework_demo.py`。回调按 run_id 关联调用与结果。[回调源码](toolcheck_agent/callbacks.py) |
| 评测两个售后提示词 | 使用 compare 并指定模型、两份提示词和报告路径。离线模式用 YAML 中预设的调用复现回归。 |

工具参数和返回值应能序列化为 JSON。装饰器默认写入同名文件，并发运行请分别指定输出路径。场景命令使用 --output 或 --html 时，旧文件会先保存到同目录的 .toolcheck-history 文件夹。SDK 和框架回调只记录接入的工具，轮次由场景运行器记录。分享报告前检查对话和工具数据。

## 看懂一条用例

打开 [support.yaml](examples/support.yaml)，从第一个场景读起。

- `turns` 是用户每轮说的话，轮次从 1 开始。
- `rules` 中 `require` 表示至少命中一次，`forbid` 表示零次。可按 `arguments` 完整字典、`turn` 轮次或 `status` 返回状态过滤。
- `ticket_count` 单独检查最终工单数。每个场景使用独立的 SQLite 内存数据库。
- `verify_ticket_retry` 打开后，评测器会对已成功的写入主动重试一次，并核对返回的工单是否相同。重试证据记录在 `ticket_retry` 字段中。
- `replay` 和 `candidate` 是离线模型调用脚本。省略候选脚本时复用基线。模型选择由脚本模拟，业务工具实际执行。

## 切换模型

在当前终端配置对应的密钥环境变量，选择账号有权限的工具调用模型。以下命令假设已激活虚拟环境。真实请求会发送模拟场景并产生 API 用量，返回结果可能随模型变化。

| 服务 | 环境变量 | 命令参数 |
| --- | --- | --- |
| DeepSeek | DEEPSEEK_API_KEY | `--provider deepseek --model deepseek-flash` |
| 通义千问（北京地域） | DASHSCOPE_API_KEY | `--provider qwen --model qwen-plus` |
| OpenAI | OPENAI_API_KEY | `--provider openai --model 你的模型ID`，先安装 `python -m pip install "agent-toolcheck[openai]"` |

```powershell
agent-toolcheck run --provider deepseek --model deepseek-flash --case no-confirmation --html report.html
agent-toolcheck compare --provider deepseek --model deepseek-flash --baseline-prompt examples/prompts/baseline.txt --candidate-prompt examples/prompts/candidate.txt --output live-comparison.json --html report.html
```

报告显示模型、耗时、通过率、工具调用数和服务商返回的 Token 用量。run 遇到断言失败返回 1，compare 发现新增回归返回 1。输入或模型错误返回 2。已有失败在两版都存在时，compare 可返回 0，所以发布前也要检查 run 的结果。

## 通用场景与自定义业务

统一入口为 `agent-toolcheck`。旧命令 `agent-toolcheck-eval` 仅用于兼容已有脚本。默认加载安装包内的售后场景，传入路径可使用其他 YAML。

```sh
agent-toolcheck run examples/rooms.yaml --adapter rooms --repeat 3
agent-toolcheck compare examples/rooms.yaml --adapter toolcheck_agent.rooms:Rooms --repeat 3 --html rooms.html --output rooms.json
```

上面两种适配器写法指向同一个 [会议室示例](toolcheck_agent/rooms.py)。第一条场景只允许查询，第二条要求收到预约请求后才执行。查看 [对应 YAML](examples/rooms.yaml)。

1. 创建可导入的 Python 模块并继承 `toolcheck_agent.adapters.Scenario`。构造函数无需外部参数，调用 `super().__init__()` 后用 `self.register(self.lookup, "查询会议室", room="string")` 注册方法。字段均必填，支持 string、integer、boolean、object 和 array。工具返回可转为 JSON 的字典，使用 status 表明执行结果。
2. 通过类属性 `prompt` 设置默认提示词。可覆盖 `validate(case)` 类方法检查场景配置，用 `begin_turn(message)` 更新每轮状态。`evaluate(case, trace, failures)` 可追加失败原因并返回额外的业务状态字典。每次运行创建新实例，结束调用 `close()`。
3. 写一份 YAML，至少包含 id、turns 和 rules。离线模式另外提供 replay，候选版本可以提供 candidate。只有售后适配器需要 ticket_count。把自己的模块安装到同一 Python 环境，再指定 `--adapter my_package.my_module:MyScenario`。该选项会导入并执行 Python 代码，请使用可信模块。
4. 在线模式额外指定模型和服务商，评测器会发送当前适配器注册的工具。执行 compare 时分别传入两份提示词。自定义工具会真实执行，请使用独立测试数据。

## 如何理解重复运行

- `--repeat 3` 表示每个场景独立运行三次。compare 会为两个版本分别运行三次。真实模型按实际调用计费。
- 多次执行时，`results` 的每一项都有 `attempts`、通过次数 `passed` 和通过比例 `pass_rate`。HTML 展示每一次调用。默认次数为 1，沿用单次报告结构。
- 严格超过半数通过才算通过。平票标记为 tie，命令返回 1，不计作新增回归。任一次出现运行错误则标记 error 并返回 2。比较时按两侧的多数结果判断新增回归。
- 同一回放脚本重复运行可检查状态隔离。单次模型采样和少量重复的通过率都不足以估计长期表现。

## 报告脱敏与并发

命令行与装饰器先用原始数据判断规则，再对输出隐藏常见密钥字段、中国大陆手机号、订单号及可识别的文本副本。以下命令再隐藏两类业务字段。

```sh
agent-toolcheck run --redact-field customer --redact-field address --html report.html
```

装饰器使用 `@monitor(redact_fields=["customer", "address"])`。回调使用 `recorder.snapshot(["customer"])`。内存中的原始轨迹、模型收到的消息和以往归档仍保持原值。自由文本和其他格式可能遗漏，公开前请复核。受控模拟数据可用 `--no-redact` 或 `@monitor(mask=False)` 保留原值，脱敏后不宜再做原值匹配。

同一进程中的线程和异步任务共用输出路径时，写入会依次进行，旧结果移入同目录的 `.toolcheck-history`。不同进程应使用各自的文件名。

## 单次异常和故障排查

适配器校验、实例化、对话、工具、业务断言和关闭资源时的普通异常都局限在当次尝试。工具执行失败时，可从 `trace` 查看已完成的调用和出错的工具，其结果包含 `status: error` 和异常类型。自定义工具异常文本可能包含业务数据，报告只保留异常类型。主错误和关闭资源时的错误都会保留。

命令继续执行剩余场景和重复次数。遇到运行错误，最终退出码为 2。对比报告还会在 `errors` 中列出场景编号。语法错误、全局参数冲突、缺少服务配置等启动问题仍会中止命令。用户主动中断也会正常生效。

## 控制模型采样

```sh
agent-toolcheck run examples/rooms.yaml --adapter rooms --case availability-only --provider deepseek --model deepseek-flash --temperature 0 --repeat 2 --html sample.html
agent-toolcheck compare --provider qwen --model qwen-plus --temperature 0 --seed 42 --repeat 3 --baseline-prompt examples/prompts/baseline.txt --candidate-prompt examples/prompts/candidate.txt --output comparison.json
```

| 接口 | temperature | seed |
| --- | --- | --- |
| [DeepSeek 对话](https://api-docs.deepseek.com/api/create-chat-completion/) | 0 至 2 | 当前适配器拒绝传入 |
| [通义千问兼容接口](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions/) | 大于等于 0 且小于 2 | 0 至 2147483647 的整数 |
| [OpenAI Responses](https://developers.openai.com/api/reference/resources/responses/methods/create) | 0 至 2，取决于模型支持 | 当前适配器拒绝传入 |

省略时沿用服务商默认参数。指定后，两版提示词的每一次请求都传入相同参数。JSON 的 sampling 与 HTML 报告记录请求配置。模型实现或服务端版本的变化仍可能造成差异。离线回放不接受采样参数。

## 让脱敏后的订单可对照

默认 `--order-id-mode mask` 完全隐藏订单号。使用 `--order-id-mode alias` 时，同一报告中的基线、候选、参数和失败信息会使用一致的订单别名。每次导出默认生成新的随机密钥。需要跨报告对照时，可在本机配置高强度私密环境变量 `TOOLCHECK_ALIAS_KEY` 并在多次运行间复用。不要上传此值。

```sh
agent-toolcheck compare --order-id-mode alias --output comparison.json --html report.html
```

SDK 使用 `@monitor(order_id_mode="alias")`。框架回调使用 `recorder.snapshot(order_id_mode="alias")`。别名只针对订单号。显式指定 `--redact-field order_id` 会优先完全隐藏。密钥和手机号仍按默认规则处理。
