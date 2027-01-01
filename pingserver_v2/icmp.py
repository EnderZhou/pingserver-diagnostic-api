import platform
import re
import subprocess
from pathlib import Path
from .policy import public

def decode(raw):
    for encoding in ("utf8", "gb18030", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeError:
            pass
    return ""

def parse(raw):
    text = decode(raw)
    loss = re.search(r"(\d+(?:\.\d+)?)%\s*(?:packet loss|loss|丢失|遗失)", text, re.I)
    rtt = re.search(r"(?:time|时间)\s*([=<])\s*(\d+(?:\.\d+)?)\s*(?:ms|毫秒)", text, re.I)
    info = {}
    if loss:
        info["loss_pct"] = float(loss[1])
    if rtt:
        info["rtt_ms"] = rtt[1] + rtt[2]
    return ("warn" if info.get("loss_pct") else "ok" if rtt else "unknown"), info

def command(system, ip):
    ip = public(ip)
    if system == "windows":
        return [r"C:\Windows\System32\PING.EXE", "-n", "1", "-w", "800", ip]
    if system == "linux":
        return ["/usr/bin/ping", "-c", "1", "-W", "1", ip]
    if system == "darwin" and ":" not in ip:
        return ["/sbin/ping", "-c", "1", "-W", "800", ip]
    return []

def probe(ip, enabled, budget):
    if enabled is True:
        args = command(platform.system().lower(), ip)
        if args and Path(args[0]).is_file():
            try:
                return parse(subprocess.run(args, capture_output=True, timeout=min(1.3, budget)).stdout)
            except subprocess.TimeoutExpired:
                return "unknown", {}
            except OSError:
                pass
    return "unavailable", {}
