# 站点连通性诊断助手（PingServer V2）

EnderZhou · 2.0.0 · Apache-2.0 · Python 3.9+ · 运行仅需标准库

为个人站长、开发者和 IT 排障提供单次执行端观测。离线测试未验证公网、真实邻居表或跨平台实网行为。

## 离线启动

在项目根目录执行以下命令。Windows 中文输出建议保留 -X utf8。

```sh
python -X utf8 -m pingserver_v2.cli fixture healthy --format md
python -X utf8 -m unittest discover -v
python -X utf8 -m pingserver_v2.cli --config config.example.json serve
```

打开 http://127.0.0.1:8765/ 。初始界面只用夹具。Ctrl+C 停止。也可在具备构建工具的环境运行 `pip install .` 后使用 pingserver 命令。生产环境请使用仍获安全维护的 Python。

## 数据流与观测边界

```mermaid
flowchart LR
  UI[Web] --> API[HTTP 身份与限流]
  API --> P{显式模式}
  CLI --> P
  MCP --> P
  P -->|A| DNS[授权域名与全部地址校验]
  DNS --> TCP[固定 IP 连接]
  TCP --> TLS[原域名证书验证]
  TLS --> HTTP[TTFB 与有界读取]
  HTTP --> I[可选单次回显]
  P -->|B| L[三重授权与只读缓存]
  P -->|fixture| F[七个离线场景]
  I --> R[脱敏报告]
  F --> R
  L --> R
```

- A 仅接受管理员白名单里的 ASCII 域名，http 或 https，默认端口 80/443。全部解析结果通过后固定第一个地址，不使用代理，不跟随跳转。HTTP 时长截至读完最多 64 KiB，at_limit 表示触达上限。TTFB 从发送请求计时。证书剩余不超过 14 天、首字节达到 1 秒或 HTTP 状态码至少 300 时提示关注。ICMP 不可用不影响 HTTPS 证据。
- B 默认关闭。需 lan_probe_enabled、authorized 布尔真以及完整包含请求范围的 allowed_lan_cidrs。只接受 RFC1918，最宽 /24。neighbor_table 只读本机缓存，逐条复核，最多显示 32 条，不返回 MAC。V2.0 有意关闭 active_icmp。通过授权后，最多 32 个地址的请求返回 ACTIVE_DISABLED，更大范围返回 TARGET_LIMIT。缓存缺失不能推断离线。报告以本次序号区分相同掩码的条目。实测统一标记设备及 cached，演示角色和状态均为虚构。离线回归不扫描真实网络。A 失败不会调用 B。
- data_source 为 fixture 或 live。夹具与实测完全分离，measurement_origin 为 executor。优先看首个 fail，再看 warn。skipped 无测量证据，unknown 和 unavailable 不表示故障。summary 为 OK 时仍需检查可选阶段。

## 接口

GET /healthz 查看开关，GET /api/v1/fixtures 枚举场景。POST 使用 application/json，最大 16 KiB。以下均为请求体示例。

| 路径 | 输入 |
|---|---|
| /api/v1/diagnose | `{"fixture":"icmp_blocked_https_ok"}` 或 `{"url":"https://example.com"}` |
| /api/v1/lan-neighbors | `{"cidr":"192.168.1.0/24","authorized":true,"method":"neighbor_table","mask_addresses":true}` |
| /api/v1/report | 传入前次 request_id 和 format（json 或 md），返回 text |

夹具通过 diagnose 入口读取，含离线 lan_neighbors_demo，不访问本机缓存。错误响应包含 schema_version、request_id 和 error.code/message。实测 URL 未授权时返回阶段失败。Web 报告强制内网掩码，进程内最多 64 份，5 分钟后禁止读取。CLI 用 diagnose URL、lan-neighbors CIDR --authorized、fixture NAME，支持 --mask-ips 及 --format md。

## 配置与集成

复制 config.example.json 至 config.json，仅为已获授权的域名设置 allowed_hosts。全局 --config 放在子命令前，PING_CONFIG 以 JSON 对象覆盖指定字段。timeout 为 0.1 至 8 秒，concurrency 为 1 至 4，rate 为每分钟 1 至 120 次，capacity 为 1 至 4096 个来源与身份组合。默认禁用 LAN 和 ICMP。

MCP 客户端以项目为工作目录启动 `python -m pingserver_v2.cli mcp`，经 stdio 按行交换 JSON-RPC 2.0，协议 2024-11-05。工具为 diagnose_site、inspect_lan_neighbors、list_demo_fixtures。可选 Skill 为 site-connectivity-diagnostician。将 Release 中的 Skill ZIP 导入支持 Agent Skills 的环境，离线样例无需安装核心。运行 `python package_skill.py` 可重建。

Compose 需通过安全环境注入 PING_API_KEY。容器仅映射回环端口，丢弃所有能力，禁写根文件系统。Dockerfile 单独运行也需显式 --cap-drop ALL。详见 [安全说明](SECURITY.md)。

## V1 → V2 迁移

| V1 | V2.0 |
|---|---|
| POST /ping，ip 与 count | POST /api/v1/diagnose，url 为已授权完整 URL，旧路由返回 404 |
| 依赖 ping 回显 | DNS、TCP、TLS、HTTP 阶段证据，可选一次 ICMP 旁证 |
| 旧响应字段 | schema_version、request_id、summary、stages、limits |
| 旧密钥或 Bearer | PING_API_KEY 环境变量，HTTP 请求使用 X-API-Key |
| 无独立内网缓存模式 | POST /api/v1/lan-neighbors，需另行授权，仅限本机只读 |