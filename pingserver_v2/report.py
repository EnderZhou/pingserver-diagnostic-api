import json
import re
import uuid

NAMES = ("dns", "tcp", "tls", "http", "icmp")
TIPS = {
    "DNS_FAILED": "核对域名拼写与解析记录",
    "ADDRESS_BLOCKED": "检查全部解析结果，排除私网及云元数据地址",
    "URL_BLOCKED": "核对白名单、端口与协议",
    "TLS_EXPIRING": "检查证书续签与自动部署",
    "TLS_FAILED": "核对证书链、有效期与域名",
    "HTTP_SLOW": "对照服务端日志定位首字节延迟",
    "HTTP_STATUS": "检查状态码与跳转配置",
    "ICMP_WARN": "HTTPS 可用时，单独丢包不足以判定离线",
    "ICMP_UNAVAILABLE": "未启用或缺少工具，参考 HTTP 结果",
    "ICMP_UNKNOWN": "没有可靠回显证据",
    "TIMEOUT": "核查超时阶段后再试",
    "TCP_FAILED": "核查端口监听与防火墙",
    "HTTP_FAILED": "核查 Web 服务与协议",
    "UPSTREAM": "先解决上游失败",
    "TABLE_UNAVAILABLE": "无法读取本机邻居表，检查工具与权限",
    "READ_ONLY": "缓存条目仅供参考，缺失不代表离线",
}

def stage(name, status, ms, reason, **evidence):
    return dict(name=name, status=status, duration_ms=round(ms, 2), reason_code=reason,
                evidence=evidence, next_step=TIPS.get(reason, "无需操作"))

def result(stages, config, source="live", mode="site_diagnose"):
    if mode == "site_diagnose":
        stages.extend(stage(n, "skipped", 0, "UPSTREAM") for n in NAMES[len(stages):])
    summary = next((s["reason_code"] for s in stages if s["status"] in ("fail", "warn") or s["reason_code"] == "TABLE_UNAVAILABLE"), "OK")
    return dict(schema_version="2.0", request_id=uuid.uuid4().hex, mode=mode,
                measurement_origin="executor", data_source=source, stages=stages, summary=summary,
                limits=dict(seconds=config.timeout, bytes=config.max_bytes, targets=32 if mode=="lan_neighbors" else 1))

def mask(value):
    return re.sub(r"(?<![\d.])((?:\d{1,3}\.){3})\d{1,3}\b", r"\1*", value)

def neighbor_rows(addresses, labels=None):
    rows = []
    for number, address in enumerate(addresses, 1):
        role, state = labels[number-1] if labels else ("设备", "cached")
        rows.append(dict(index=number, role=role, address=mask(address),
                         state=state, source="neighbor_table"))
    return rows

def export(report, fmt="json", masked=True):
    # Only accept internally constructed records. No caller-supplied evidence.
    if fmt == "md":
        lines = ["# PingServer · " + report["data_source"], report["mode"] + " / " + report["summary"]]
        for s in report["stages"]:
            rows = s["evidence"].get("neighbors")
            if rows is not None:
                lines.append("## 只读邻居表 · " + s["reason_code"])
                lines.extend("- #{index} {role} · {address} · {state} · {source}".format(**row)
                             for row in rows)
                lines.append(s["next_step"])
                continue
            lines.extend(["## {name} · {status} · {duration_ms} ms · {reason_code}".format(**s),
                          json.dumps(s["evidence"], ensure_ascii=False), s["next_step"]])
        text = "\n\n".join(lines)
    else:
        text = json.dumps(report, ensure_ascii=False, indent=2)
    return mask(text) if masked else text
