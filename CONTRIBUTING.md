# 贡献指南

感谢你帮助改进 PingServer。项目欢迎代码、测试、文档、跨平台兼容样本和安全建议。

## 开始之前

- 搜索现有 Issues 和 Discussions，避免重复。
- 明确区分 Bug、功能请求和使用问题。
- 不要在 Issue、PR、测试数据或日志中提交真实内网地址、主机名、域名、用户名、密钥、工号或组织信息。
- 安全漏洞请按 [SECURITY.md](SECURITY.md) 私下报告。

## 开发环境

要求 Python 3.9 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item config.example.json config.json
```

运行测试：

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
python -m unittest -v
```

测试必须使用 Mock 或 RFC 5737 文档地址，不得默认探测真实网络。

## 提交 Pull Request

1. 从 `main` 创建范围明确的分支。
2. 每个 PR 只解决一个主要问题。
3. 为行为变化增加或更新自动化测试。
4. 保持旧版五字段响应兼容；如果无法兼容，必须在 PR 中说明迁移方式。
5. 更新相关 README、配置示例、Roadmap 或 Changelog。
6. 确认没有提交 `config.json`、日志、构建产物或敏感数据。
7. 运行测试并在 PR 模板中记录结果。

## 适合首次贡献的方向

- 增加不同语言 Windows Ping 输出的脱敏测试样本。
- 改善错误消息和文档。
- 增加 Linux/macOS 兼容测试。
- 为配置边界增加单元测试。
- 改善 GitHub Actions、构建说明和安全检查。

## 设计原则

- 安全默认值优先。
- 网络探测必须有明确上限和超时。
- 不新增无边界扫描能力。
- 诊断事实和推断必须分开表达。
- 兼容既有 API 的同时，优先增加可选结构化字段。
- 新依赖应有明确价值，避免把轻量服务变成大型平台。

## 许可证

除非明确说明，通过 Issue、Pull Request 或其他项目渠道主动提交并被合并的贡献，将按 Apache License 2.0 提供，不附加额外条款。
