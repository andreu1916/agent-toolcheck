# 参与开发

欢迎提交小型可复现案例、业务适配器或错误修复。项目采用 [MIT 许可证](LICENSE)。

## 本地开发

准备 Python 3.10 或以上版本。克隆仓库后，在虚拟环境里运行以下命令。

```sh
git switch -c fix/describe-change
python -m pip install -e ".[frameworks,openai]"
python -m unittest discover -s tests -v
agent-toolcheck run
agent-toolcheck run examples/rooms.yaml --adapter rooms --repeat 3
agent-toolcheck compare --html report.html
```

最后一条演示预设回归，预期退出码为 1。框架测试依赖可选组件，缺少组件时会跳过两项。持续集成环境会安装完整依赖。

## 提交前

- 用虚构数据编写可复现用例。涉及模型调用时尽量提供离线脚本。
- 修改默认场景时，同步修改 `toolcheck_agent/support.yaml` 与 `examples/support.yaml`。自动化测试检查两份内容是否一致。
- 在分支中提交对应代码、测试与文档。提交前用 `git diff --cached` 确认不含真实密钥、私人对话、客户数据或本地历史报告。
- 推送分支并创建合并请求，写明影响范围、验证命令与实际结果。收到问题反馈时附上脱敏后的最小示例。

## 构建发行包

PyPI 使用构建时打包的 README。首页的文档链接使用完整 GitHub 地址，图片使用 raw.githubusercontent.com 的绝对地址。变更后更新版本号并重新构建，发布后从空目录执行 `python -m pip install agent-toolcheck` 和 `agent-toolcheck run`，同时核对 PyPI 页面中的图片与文档入口。

```sh
python -m pip install build
python -m build
```

在新虚拟环境中安装生成的 wheel，并从仓库外运行 `agent-toolcheck run`。核对许可证、版本和内置场景。由维护者在自动化测试通过后给同一提交打版本标签，发布 wheel 与源码包。

## PyPI 首次发布与重试

在 PyPI 的可信发布设置中登记项目名 agent-toolcheck、用户 andreu1916、仓库 agent-toolcheck、工作流 publish.yml、环境 pypi。GitHub 正式发行后，[发布工作流](.github/workflows/publish.yml) 会下载该标签的 wheel 与源码包，使用短期身份凭据上传。后续任务从 PyPI 安装同一版本并执行内置场景。

如果首次发布缺少授权，维护者完成授权后可在 GitHub Actions 的“发布到 PyPI”页面手动运行工作流，输入已经发布的标签。核对安装验证成功后，再把该版本的 PyPI 安装命令标为可用。[可信发布配置说明](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
