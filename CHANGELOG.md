# 2.0.0 · 2027-01-01 · 待发布

基于 523f8ca 重写。移除 Flask 运行依赖与旧路由，加入分阶段诊断、只读邻居缓存、离线演示、Web、MCP 与可选 Skill。主动内网回显未提供。

### 邻居报告格式

只读邻居证据从 addresses 变更为 neighbors 结构化数组，Web 与 Markdown 按序号分行。离线样例展示虚拟角色和状态。active_icmp 仍禁用，测试未执行真实扫描。

## V1 → V2 迁移

| V1 | V2.0 |
|---|---|
| POST /ping，ip 与 count | POST /api/v1/diagnose，url 为已授权完整 URL，旧路由返回 404 |
| 依赖 ping 回显 | DNS、TCP、TLS、HTTP 阶段证据，可选一次 ICMP 旁证 |
| 旧响应字段 | schema_version、request_id、summary、stages、limits |
| 旧密钥或 Bearer | PING_API_KEY 环境变量，HTTP 请求使用 X-API-Key |
| 无独立内网缓存模式 | POST /api/v1/lan-neighbors，需另行授权，仅限本机只读 |