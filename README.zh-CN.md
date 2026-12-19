# Agent Toolcheck 中文使用手册

[项目首页](README.md) · [错误记录](docs/README.md) · [项目文件导览](PROJECT_GUIDE.md) · [从零开发和 GitHub 操作清单](LEARNING.md)

**用户还没确认退款，Agent 就尝试开工单。即使后端拦住了，测试怎么发现这个问题？**

![订单 1001 的离线回放](docs/demo.gif)

项目记录每次工具调用的轮次、参数和结果，再按 YAML 规则判定。示例里，两版程序对未确认订单都写入 0 张工单。候选版本在第一轮调用了禁止的工具，因此被标记为回归。

## 在 Windows 上跑通演示

在 PowerShell 里执行。已克隆的项目可以从创建虚拟环境开始。

```powershell
git clone https://github.com/andreu1916/agent-toolcheck.git
cd agent-toolcheck
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\agent-toolcheck.exe run
.\.venv\Scripts\agent-toolcheck.exe compare --html report.html --output comparison.json
Start-Process .\report.html
```

基线通过 6 项，候选通过 5 项。比较命令返回 1 是演示预期。报告中展开红色的 **no-confirmation**，检查第三次调用的参数和返回值。也可以下载[示例报告](https://raw.githubusercontent.com/andreu1916/agent-toolcheck/main/docs/comparison.html)后用浏览器打开。

## 根据自己的项目选入口

| 你的情况 | 操作 |
| --- | --- |
| 已有 JSON 调用日志 | 参考 [pass.json](examples/pass.json) 和 [refund.yaml](examples/refund.yaml)，运行 `agent-toolcheck examples/refund.yaml examples/pass.json`。 |
| 自己写了 Python Agent | 在工具函数上加 `@tool`，在入口上加 `@monitor`。默认生成 trace.json 和 report.html。[完整示例](examples/sdk_demo.py) |
| 使用 LangChain 或 LangGraph | 安装 `python -m pip install -e ".[frameworks]"`，运行 `python examples/framework_demo.py`。回调按 run_id 关联调用与结果。[回调源码](toolcheck_agent/callbacks.py) |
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
| OpenAI | OPENAI_API_KEY | `--provider openai --model 你的模型ID`，先安装 `python -m pip install -e ".[openai]"` |

```powershell
agent-toolcheck run --provider deepseek --model deepseek-flash --case no-confirmation --html report.html
agent-toolcheck compare --provider deepseek --model deepseek-flash --baseline-prompt examples/prompts/baseline.txt --candidate-prompt examples/prompts/candidate.txt --output live-comparison.json --html report.html
```

报告显示模型、耗时、通过率、工具调用数和服务商返回的 Token 用量。run 遇到断言失败返回 1，compare 发现新增回归返回 1。输入或模型错误返回 2。已有失败在两版都存在时，compare 可返回 0，所以发布前也要检查 run 的结果。
