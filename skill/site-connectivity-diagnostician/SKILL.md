---
name: site-connectivity-diagnostician
description: 为站长或开发者排查已授权单站打不开、证书到期、网页慢或回显异常，按需查看已授权本机邻居缓存。支持离线演示，拒绝网段扫描、资产盘点和持续监控。
metadata:
  raccoon_adaptation: "商汤小浣熊 · Python 3.9+ · JSON 输入语义与 Markdown 输出 · 无网络时使用 fixture"
---
# 站点连通性诊断助手

1. 确认用户要演示还是实测。无本地 Python 执行权限时说明限制，不编造结果。先读 [授权边界](references/security-policy.md)。
2. 在本技能目录执行 `python -X utf8 scripts/run_diagnose.py fixture healthy --format md`。可选 dns_fail、tls_expiring、http_slow、icmp_blocked_https_ok、ssrf_blocked、lan_neighbors_demo。注明数据为离线夹具。
3. 实测需已有受信的 PingServer V2 安装和管理员策略。用参数数组调用脚本，子命令为 diagnose，单独传入已授权 URL。拒绝凭据、敏感查询、用户指定配置文件和额外命令行选项。禁止替用户放宽策略。
4. 仅在用户单独明确授权且管理员已开启时，使用 lan-neighbors、授权 CIDR、--authorized 和 --mask-ips 只读查询。不可从诊断失败自动切换。禁止主动扫描。active_icmp 不可用。按本次编号分行解读同掩码记录，不依据掩码合并条目或猜测身份。演示未执行真实扫描。
5. 依 [原因码](references/error-codes.md) 和 [报告模板](references/report-template.md) 回答，强调观测来自执行端。不得将 ICMP 失败等同于网站离线。