import json
import logging
import os
import re
from dataclasses import dataclass
from ipaddress import IPv4Network
from pathlib import Path

PRIVATE = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
HOST = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}")

@dataclass(frozen=True)
class Config:
    allowed_hosts: tuple = ()
    ports: tuple = (80, 443)
    allowed_lan_cidrs: tuple = ()
    lan_probe_enabled: bool = False
    icmp_enabled: bool = False
    timeout: float = 6
    max_bytes: int = 65536
    concurrency: int = 4
    rate: int = 30
    capacity: int = 1024

    def __post_init__(self):
        for key in ("allowed_hosts", "ports", "allowed_lan_cidrs"):
            value = getattr(self, key)
            if type(value) not in (list, tuple) or len(value) > 256:
                raise ValueError(key)
            object.__setattr__(self, key, tuple(value))
        for host in self.allowed_hosts:
            if not isinstance(host, str) or not HOST.fullmatch(host):
                raise ValueError("host")
        for cidr in self.allowed_lan_cidrs:
            if not isinstance(cidr, str) or "/" not in cidr or not any(
                    IPv4Network(cidr).subnet_of(n) for n in PRIVATE):
                raise ValueError("cidr")
        for flag in (self.lan_probe_enabled, self.icmp_enabled):
            if type(flag) is not bool:
                raise ValueError("flag")
        for value, cap in [(self.max_bytes, 65536), (self.rate, 120),
                           (self.capacity, 4096), (self.concurrency, 4)] + [(p, 65535) for p in self.ports]:
            if type(value) is not int or not 1 <= value <= cap:
                raise ValueError("limit")
        if type(self.timeout) not in (float, int) or not .1 <= self.timeout <= 8:
            raise ValueError("timeout")

def load(path=None):
    data = json.loads(Path(path).read_text(encoding="utf8")) if path else {}
    return Config(**{**data, **json.loads(os.getenv("PING_CONFIG", "{}"))})

logger = logging.Logger("pingserver")
logger.addHandler(logging.StreamHandler())

def audit(request_id, mode, status, duration_ms, reason_code):
    record = {k: re.sub("[^a-zA-Z0-9_.-]", "", str(v))[:48] for k, v in locals().items()}
    logger.info(json.dumps(record))
