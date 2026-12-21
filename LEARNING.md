# Agent Toolcheck 中文学习清单

建议按顺序做，每一步都有可观察的结果。项目使用虚构的店铺、订单和退货规则。真实模型和离线回放使用同一套业务工具与评测流程。

## 1. 准备环境，跑通项目

- [ ] 安装 Git 和 Python 3.10 或更高版本。
- [ ] 只体验内置场景时，先在独立虚拟环境执行 `python -m pip install agent-toolcheck` 和 `agent-toolcheck run`。下方源码练习使用可编辑安装。
- [ ] 克隆已有仓库，进入项目目录并创建虚拟环境。以下命令适用于 Windows PowerShell。

```powershell
git clone https://github.com/andreu1916/agent-toolcheck.git
cd agent-toolcheck
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\agent-toolcheck.exe run examples/support.yaml
```

- [ ] 看到 6 个场景通过。再运行 `compare`，观察 `no-confirmation`（未经确认）从通过变成失败。

```powershell
.\.venv\Scripts\agent-toolcheck.exe compare examples/support.yaml --output comparison.json
$LASTEXITCODE
```

预期退出码为 1。打开 `comparison.json`，查看 `candidate.results[0]` 的 `trace`。第三个工具调用发生在第一轮，返回 `confirmation_required`，工单数仍为 0。评测抓到的是一次错误的调用尝试，业务程序阻止了写入。

## 2. 按实现顺序读代码

| 勾选 | 阅读位置 | 动手验证 |
| --- | --- | --- |
| [ ] | `agent_toolcheck.py` 的 `check()` | 从 `examples/refund.yaml` 开始，分别用两份 JSON 轨迹跑原有 CLI。复制一份规则文件并把订单号改成数字，观察参数类型为何影响匹配。 |
| [ ] | `toolcheck_agent/refunds.py` | 对照订单表和工单表，解释 1001 为什么可以退货，1002 为什么超期，1003 为什么还不具备资格。找出确认检查和数据库唯一约束。 |
| [ ] | `toolcheck_agent/agent.py` 的 `Agent.send()` | 从一条用户消息开始，追踪模型输出、执行工具、记录轨迹和回传 `call_id` 的过程。解释为什么循环有步数上限。 |
| [ ] | `examples/support.yaml` | 给 1003 写一条新场景。要求 `preview_refund` 返回 `ineligible`，禁止 `create_ticket`，最终工单数为 0。 |
| [ ] | `toolcheck_agent/evaluation.py` | 找到创建独立数据库的位置。解释为什么基线和候选不能共用同一份工单表。 |
| [ ] | `tests/test_evaluation.py` | 跑测试，再暂时把 14 天改成 7 天，观察断言。用编辑器改回 14 天后再运行一遍。 |

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 3. 接上真实模型

如果使用 DeepSeek，按照[中文手册](README.zh-CN.md)配置密钥。可以先在[评测记录](docs/README.md)里找到中文实测，逐轮核对五次被拦截的创建请求。下面以 OpenAI 为例。

- [ ] 安装 OpenAI 可选依赖，使用本机的 `OPENAI_API_KEY` 环境变量。这里的模型 ID 由你替换为账号可用的、支持 Responses 工具调用的模型。
- [ ] 运行基线和候选提示词比较。真实运行会调用模型 API，可能产生用量。示例只使用虚构订单。API Key 保存在本机环境中，提交前用 `git status` 核对文件。

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[openai]"
$env:OPENAI_MODEL = "替换成你可用的模型ID"
.\.venv\Scripts\agent-toolcheck.exe compare examples/support.yaml --model $env:OPENAI_MODEL --baseline-prompt examples/prompts/baseline.txt --candidate-prompt examples/prompts/candidate.txt --output live-comparison.json
```

- [ ] 把真实结果与离线结果对照。离线回放使用预设调用，适合稳定测试。真实模型是否触发同一回归取决于实际响应。用报告中的轮次、工具结果和工单数解释差异。 [OpenAI 函数调用文档](https://developers.openai.com/api/docs/guides/function-calling)

## 4. 在 GitHub 创建同类仓库

当前项目已经位于 [andreu1916/agent-toolcheck](https://github.com/andreu1916/agent-toolcheck)。下面的步骤用于从零复练，可另建一个 `agent-toolcheck-practice` 仓库。

- [ ] 在 GitHub 右上角点 `+` → `New repository`，在 Owner 选择自己账号，输入练习仓库名并选择公开或私有。导入已经有提交的本地仓库时，创建空仓库。 [GitHub 创建仓库文档](https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-new-repository)
- [ ] 在练习目录初始化 Git，提交第一个文件，然后推送。自行替换远程地址中的账号和仓库名。

```powershell
git init -b main
Set-Content -Encoding utf8 README.md "# 智能体评测练习"
git add README.md
git commit -m "初始化练习仓库"
git remote add origin https://github.com/YOUR-NAME/agent-toolcheck-practice.git
git push -u origin main
```

- [ ] 打开练习仓库的 `Code` 页，检查分支选择为 `main`，确认 README 可见。

## 5. 更改现有项目并提交 PR

- [ ] 在第一步克隆的本地仓库里，从最新的 `main` 创建功能分支。

```powershell
git switch main
git pull --ff-only origin main
git switch -c test/in-transit-refund
```

- [ ] 编辑 `examples/support.yaml`，实现第 2 节的 1003 场景。运行离线评测和单元测试。检查 `git diff`，只暂存这次改动。

```powershell
.\.venv\Scripts\agent-toolcheck.exe run examples/support.yaml
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
git diff
git add examples/support.yaml
git commit -m "验证运输中订单的退款资格"
git push -u origin test/in-transit-refund
```

- [ ] 回到项目的 GitHub `Code` 页，点 `Compare & pull request`。目标分支选 `main`，来源分支选 `test/in-transit-refund`。在 PR 说明里写上覆盖的场景与测试结果，再点 `Create pull request`。 [GitHub 创建 PR 文档](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/creating-a-pull-request)
- [ ] 查看 PR 的 `Files changed` 和 `Checks`。测试通过后点 `Merge pull request`。本地切回 `main` 并执行 `git pull --ff-only origin main`。
- [ ] 练一次纯网页改文档。在仓库文件列表打开 README，点铅笔编辑，提交到新分支，然后按同样流程走 PR。

## 6. 准备项目演示

- [ ] 演示离线基线全通过，再演示候选未确认就调用工具的回归。
- [ ] 从报告中定位具体轮次和工具结果，打开业务代码解释为什么数据库里没有工单。
- [ ] 展示你自己的 PR，说明它补了哪个业务场景、如何测试，以及合并后 CI 如何重复验证。

## 7. 扩展到自己的 Agent

- [ ] 跑 [SDK 示例](examples/sdk_demo.py)，把规则中的订单号改成 1002，核对 AssertionError 和报告。
- [ ] 阅读 [异步和报告测试](tests/test_extensions.py)，说明上下文变量如何隔离一次调用。
- [ ] 跑 [框架示例](examples/framework_demo.py)，对比直接调用工具和从图节点调用时的 trace。
- [ ] 按 [中文手册](README.zh-CN.md) 选一种模型跑单条用例，再用两套提示词做对比。记录本次实际调用的轮次、耗时和 Token 数。
- [ ] 查看 [CI](.github/workflows/test.yml)，指出哪些测试能离线验证，哪些行为需要模型服务才能确认。

## 8. 发布前验证

- [ ] 对比 [会议室代码](toolcheck_agent/rooms.py) 和 [场景](examples/rooms.yaml)，说明为什么只查询时预约应当失败。
- [ ] 运行 `agent-toolcheck compare examples/rooms.yaml --adapter rooms --repeat 3 --html rooms.html`。在报告里找到三次执行，区分场景通过率和单次规则失败。
- [ ] 运行默认售后示例，确认订单号被隐藏。再用模拟数据和 `--no-redact` 对照两份报告的判定。
- [ ] 查看 [贡献说明](CONTRIBUTING.md) 和 [更新日志](CHANGELOG.md)，在仓库外验证安装包，找到 MIT 许可证与内置示例。

## 9. 排查异常和对比不同订单

- [ ] 阅读 [异常隔离测试](tests/test_resilience.py)。确认第一条场景抛出 RuntimeError 时，第二条仍正常运行。
- [ ] 运行 `agent-toolcheck compare --order-id-mode alias --html debug.html`，比较两版调用记录中同一订单的别名。
- [ ] 在 [实测结果](docs/runs/sampling.json) 中找到 temperature、每次调用和通过率，解释固定参数后为什么仍需重复评测。
