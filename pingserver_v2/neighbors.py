import platform
import subprocess
import re
from ipaddress import IPv4Address
from .icmp import decode
from .policy import Policy, Denied
from .report import mask, stage, result, neighbor_rows
from time import monotonic

def entries(text, policy, net, masked=True):
    found = []
    for line in text.splitlines():
        m = re.match(r"^\s*(?:\?\s+\()?([0-9.]+)\)?\s+", line)
        if not m or not re.search(r"\b(?:[a-fA-F0-9]{2}[:-]){5}[a-fA-F0-9]{2}\b", line):
            continue
        try:
            ip = IPv4Address(m[1])
            policy.assert_lan_target_allowed(str(ip))
        except ValueError:
            continue
        if ip in net and (net.prefixlen >= 31 or ip not in (net.network_address, net.broadcast_address)):
            found.append(mask(str(ip)) if masked else str(ip))
        if len(found) == 32:
            break
    return found

def inspect(c, cidr=None, authorized=False, method="neighbor_table", mask_addresses=True):
    start = monotonic()
    policy = Policy(c)
    net = policy.lan(cidr, authorized)
    if method != "neighbor_table":
        raise Denied("TARGET_LIMIT" if net.num_addresses > 32 else "ACTIVE_DISABLED")
    if type(mask_addresses) is not bool:
        raise ValueError()
    args = {"Windows": [r"C:\Windows\System32\ARP.EXE", "-a"],
            "Linux": ["/usr/sbin/ip", "neigh", "show"], "Darwin": ["/usr/sbin/arp", "-an"]}
    try:
        raw = subprocess.run(args[platform.system()], timeout=c.timeout, check=True,
                             capture_output=True).stdout
        rows = entries(decode(raw), policy, net, mask_addresses)
        s = stage("neighbors", "ok", (monotonic()-start)*1000, "READ_ONLY", neighbors=neighbor_rows(rows))
    except (KeyError, OSError, subprocess.SubprocessError):
        s = stage("neighbors", "unavailable", (monotonic()-start)*1000, "TABLE_UNAVAILABLE")
    return result([s], c, mode="lan_neighbors")
