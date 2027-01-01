import socket
from ipaddress import ip_address, IPv4Network, ip_network
from urllib.parse import urlsplit

class Denied(ValueError):
    pass

SPECIAL = tuple(map(ip_network, ("192.0.0.0/24", "192.88.99.0/24", "2001::/23",
                                 "2002::/16", "3fff::/20", "168.63.129.16/32")))

def public(value):
    if "%" in value:
        raise Denied("ADDRESS_BLOCKED")
    ip = ip_address(value)
    if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
            or ip.is_link_local or any(ip in n for n in SPECIAL)
            or ip.version == 6 and (ip.ipv4_mapped or ip not in ip_network("2000::/3"))):
        raise Denied("ADDRESS_BLOCKED")
    return str(ip)

class Policy:
    def __init__(self, config):
        self.c = config

    def site(self, url):
        if not isinstance(url, str) or len(url) > 2048 or any(
                not 33 <= ord(ch) <= 126 or ch in "\\#" for ch in url):
            raise Denied("URL_BLOCKED")
        u = urlsplit(url)
        port = u.port if u.port is not None else (443 if u.scheme == "https" else 80)
        if (u.scheme not in ("http", "https") or u.username is not None
                or u.hostname not in self.c.allowed_hosts or "%" in u.netloc
                or u.netloc.endswith(":") or port not in self.c.ports):
            raise Denied("URL_BLOCKED")
        return u, port

    def resolve(self, host, port):
        results = socket.getaddrinfo(host + ".", port, type=socket.SOCK_STREAM)
        if not results:
            raise socket.gaierror()
        return [public(row[4][0]) for row in results][0]

    def lan(self, cidr, authorized):
        if not self.c.lan_probe_enabled or authorized is not True:
            raise Denied("LAN_PROBE_DISABLED")
        if not isinstance(cidr, str) or "/" not in cidr:
            raise Denied("CIDR_BLOCKED")
        net = IPv4Network(cidr)
        if net.prefixlen < 24 or not any(net.subnet_of(IPv4Network(n)) for n in self.c.allowed_lan_cidrs):
            raise Denied("CIDR_BLOCKED")
        return net

    def assert_lan_target_allowed(self, ip):
        if not self.c.lan_probe_enabled or not any(ip_address(ip) in IPv4Network(n)
                                                  for n in self.c.allowed_lan_cidrs):
            raise Denied("ADDRESS_BLOCKED")
