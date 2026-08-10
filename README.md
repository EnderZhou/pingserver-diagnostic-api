# PingServer Diagnostic API

[![Tests](https://github.com/EnderZhou/pingserver-diagnostic-api/actions/workflows/test.yml/badge.svg)](https://github.com/EnderZhou/pingserver-diagnostic-api/actions/workflows/test.yml)

[English](README.en.md) | 简体中文

一个适合企业内网、自动化工作流和 AI Agent 调用的轻量级 HTTP Ping 诊断服务。

它不仅回答“目标 IP 能否从探针服务器 Ping 通”，还会在目标 IPv4 不可达时，对同一网段执行有严格边界的参考地址检查，为后续故障定位提供可引用的网络证据。

## 为什么不是普通 Ping API

- 使用稳定的 `POST /ping` JSON 接口，便于接入机器人、工作流和 AI Agent。
- 目标不可达时才执行同网段参考检查。
- 默认最多尝试 100 个地址、最多并发 20 个，找到 3 个可达地址后停止继续提交。
- 返回“目标失败但同网段其他地址可达”的诊断证据，而不是只返回成功或失败。
- 保留中文结构化字段，兼容已有的中文自动化场景。
- 内置 CIDR 白名单、可选 API Key、来源限流、并发限制、扫描缓存和轮转日志。
- 支持源码运行，也可以在 Windows 上通过 PyInstaller 构建单文件 EXE。

## 安全提示

这是一个具备网络探测能力的服务。不要把它以无认证、无限制目标网段的方式暴露到互联网。

示例配置采用安全默认值：

- 仅监听 `127.0.0.1`；
- 仅允许 RFC 5737（IPv4）和 RFC 3849（IPv6）文档保留网段；
- 不包含真实服务器地址、内部网段、日志或密钥。

部署前必须按自己的网络环境设置 `allowed_target_cidrs`，远程访问时还应配置强 API Key、来源防火墙规则和 HTTPS 反向代理。

## 快速开始

要求 Python 3.9 或更高版本，并确保操作系统提供 `ping` 命令。

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item config.example.json config.json
python ping_server.py
```

### Linux/macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp config.example.json config.json
python ping_server.py
```

默认访问地址：`http://127.0.0.1:5555/ping`。

也可以通过环境变量指定其他配置文件：

```powershell
$env:PING_SERVER_CONFIG = "D:\PingServer\config.json"
python ping_server.py
```

## 配置自己的目标网段

示例中的文档保留网段不能代表你的真实网络。将其替换为经过授权的最小业务范围：

```json
"allowed_target_cidrs": [
  "198.51.100.0/24"
]
```

如果需要从其他主机访问，把 `host` 从 `127.0.0.1` 改为 `0.0.0.0`，并同时设置 API Key：

```json
"host": "0.0.0.0",
"api_key": "replace-with-a-long-random-secret"
```

配置在程序启动时读取，修改后需要重启。

## 调用接口

```http
POST /ping
Content-Type: application/json
```

```json
{
  "ip": "192.0.2.10",
  "count": 4
}
```

- `ip`：必填，只接受 IPv4 或 IPv6 字面量，不接受域名。
- `count`：可选，默认 4，最大值由 `max_ping_count` 控制。

PowerShell 示例：

```powershell
$body = @{ ip = "192.0.2.10"; count = 4 } | ConvertTo-Json
Invoke-RestMethod `
  -Uri "http://127.0.0.1:5555/ping" `
  -Method Post `
  -ContentType "application/json; charset=utf-8" `
  -Body $body
```

启用 API Key 后，可使用以下任一请求头：

```http
X-API-Key: your-api-key
Authorization: Bearer your-api-key
```

## 返回示例

目标可达：

```json
{
  "测试服务器名称": "PingServer：probe-host",
  "测试服务器IP": "192.0.2.2",
  "Ping包目标IP": "192.0.2.10",
  "是否可达": "是",
  "消息": "IP: 192.0.2.10 可以ping通，丢包率: 0%，ping次数: 4，最小延迟: 1，最大延迟: 3，平均延迟: 2"
}
```

目标不可达但同网段存在可达地址：

```json
{
  "测试服务器名称": "PingServer：probe-host",
  "测试服务器IP": "192.0.2.2",
  "Ping包目标IP": "192.0.2.10",
  "是否可达": "否",
  "消息": "IP: 192.0.2.10 无法ping通，同一网段的以下IP可以ping通：192.0.2.1, 192.0.2.20, 192.0.2.30（共检查20个地址）"
}
```

诊断结果使用 HTTP 200；调用方应读取 `是否可达`，不要仅根据 HTTP 状态码判断目标是否可达。非法请求使用 400，认证失败使用 401，目标不在白名单使用 403，限流或服务繁忙使用 429。

## 同网段检查的边界

默认逻辑为渐进式提交：初始最多提交 20 个任务，完成后按需补充，最多尝试 100 个地址；找到 3 个可达参考地址后停止补充。它不会一次性把整个 `/24` 全部放入线程池。

参考地址可达只能证明“从 PingServer 到这些参考地址存在 ICMP 连通性”，不能证明调用者本地设备或目标业务端口正常。IPv6 目标不进行邻居枚举。

## 测试

自动化测试不会访问真实网络：

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
python -m unittest -v
```

## 构建 Windows EXE

```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller --clean --noconfirm ping_server.spec
Copy-Item config.example.json dist\config.example.json
```

运行时将配置复制为 `config.json`，并放在 `ping_server.exe` 同一目录。

## 项目边界与路线图

本项目定位为轻量的“按请求诊断 API”，不是长期指标存储、告警平台或完整网络扫描器。计划中的改进见 [ROADMAP.md](ROADMAP.md)。与其他项目的差异和开源价值分析见 [OPEN_SOURCE_ASSESSMENT.md](OPEN_SOURCE_ASSESSMENT.md)。

## 参与贡献

- Bug 和明确的改进任务：GitHub Issues。
- 使用问题、方案讨论和新想法：GitHub Discussions。
- 代码修改：Fork 后提交 Pull Request。
- 安全问题：按 [SECURITY.md](SECURITY.md) 私下报告，不要公开漏洞细节。

首次贡献前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)、[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) 和 [GOVERNANCE.md](GOVERNANCE.md)。Issue 和 PR 模板会提示需要提供的测试信息。

## 联系方式

为了让问题和结论可被其他用户检索，常规联系优先使用 GitHub Issues 和 Discussions。

- 维护者：[EnderZhou](https://github.com/EnderZhou)
- 公开工作邮箱：[job@aroc.fun](mailto:job@aroc.fun)

该邮箱可用于不适合公开讨论的项目事务和协作联系。安全漏洞仍应优先使用 GitHub Private vulnerability reporting。项目不公开工号、企业微信、内部邮箱或个人手机号。

## 许可证

本项目采用 [Apache License 2.0](LICENSE)。该协议允许商业使用、修改和再分发，并包含明确的专利授权及免责声明。提交贡献即表示同意按本项目许可证提供该贡献。
