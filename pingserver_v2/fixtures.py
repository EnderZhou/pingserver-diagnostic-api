from .config import Config
from .report import stage, result, neighbor_rows

NAMES = ("healthy", "dns_fail", "tls_expiring", "http_slow", "icmp_blocked_https_ok",
         "ssrf_blocked", "lan_neighbors_demo")

def fixture(name):
    if name not in NAMES:
        raise ValueError()
    c = Config()
    if name == NAMES[-1]:
        return result([stage("neighbors", "ok", 3, "READ_ONLY",
                             neighbors=neighbor_rows(["192.168.1.*"]*3, [
                                 ("网关","reachable"), ("主机","stale"), ("设备","reachable")]))],
                      c, "fixture", "lan_neighbors")
    if name in ("dns_fail", "ssrf_blocked"):
        blocked = name == "ssrf_blocked"
        return result([stage("dns", "fail", 1 if blocked else 55,
                             "ADDRESS_BLOCKED" if blocked else "DNS_FAILED",
                             **({"policy":"云元数据地址", "connections":0} if blocked else {"answer":"NXDOMAIN"}))], c, "fixture")
    stages = [stage("dns", "ok", 18, "OK", host="example.com", ip="192.0.2.1"),
              stage("tcp", "ok", 34, "OK", port=443),
              stage("tls", "ok", 65, "OK", days_left=84),
              stage("http", "ok", 117, "OK", http_status=200, ttfb_ms=93),
              stage("icmp", "ok", 29, "OK", rtt_ms=28.6)]
    if name == "tls_expiring":
        stages[2] = stage("tls", "warn", 65, "TLS_EXPIRING", days_left=3)
    if name == "http_slow":
        stages[3] = stage("http", "warn", 1920, "HTTP_SLOW", http_status=200, ttfb_ms=1800)
    if name == "icmp_blocked_https_ok":
        stages[4] = stage("icmp", "warn", 800, "ICMP_WARN", loss_pct=100)
    return result(stages, c, "fixture")
