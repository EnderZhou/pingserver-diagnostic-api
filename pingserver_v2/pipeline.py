import http.client
import socket
import ssl
import threading
import time
from contextlib import ExitStack
from queue import Queue, Empty
from .policy import Policy, Denied
from .report import stage, result, NAMES
from .icmp import probe

# getaddrinfo cannot be interrupted portably. Bound outstanding resolver calls.
resolvers = threading.BoundedSemaphore(4)

def resolve(policy, host, port, timeout):
    if not resolvers.acquire(False):
        raise TimeoutError()
    q = Queue()
    def run():
        try:
            q.put(policy.resolve(host, port))
        except Exception as exc:
            q.put(exc)
        finally:
            resolvers.release()
    threading.Thread(target=run, daemon=True).start()
    try:
        value = q.get(timeout=timeout)
    except Empty:
        raise TimeoutError()
    if isinstance(value, Exception):
        raise value
    return value

def diagnose(c, url):
    policy = Policy(c)
    end = time.monotonic() + c.timeout
    stages = []
    def left():
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        return remaining
    def elapsed():
        return (time.monotonic()-start)*1000
    def abort():
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    with ExitStack() as stack:
        for name in NAMES:
            start = time.monotonic()
            status, code, info = "ok", "OK", {}
            try:
                if name == "dns":
                    u, port = policy.site(url)
                    ip = resolve(policy, u.hostname, port, left())
                    info = dict(pinned=True, family="IPv6" if ":" in ip else "IPv4")
                elif name == "tcp":
                    sock = stack.enter_context(socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET))
                    sock.settimeout(left())
                    sock.connect((ip, port))
                    info = dict(port=port)
                    timer = threading.Timer(left(), abort)
                    timer.start()
                    stack.callback(timer.cancel)
                elif name == "tls":
                    if u.scheme == "https":
                        sock.settimeout(left())
                        sock = stack.enter_context(ssl.create_default_context().wrap_socket(
                            sock, server_hostname=u.hostname, do_handshake_on_connect=False))
                        sock.settimeout(left())
                        sock.do_handshake()
                        days = int((ssl.cert_time_to_seconds(sock.getpeercert()["notAfter"])-time.time())//86400)
                        info = dict(days_left=days)
                        if days <= 14:
                            status, code = "warn", "TLS_EXPIRING"
                    else:
                        status, code = "skipped", "PLAIN_HTTP"
                elif name == "http":
                    path = (u.path or "/") + (("?" + u.query) if u.query else "")
                    sock.settimeout(left())
                    sock.sendall(f"GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\nConnection: close\r\n\r\n".encode("ascii"))
                    response = stack.enter_context(http.client.HTTPResponse(sock))
                    response.fp.peek(1)
                    first = elapsed()
                    response.begin()
                    body = response.read(min(c.max_bytes, response.length if response.length is not None else c.max_bytes))
                    info = dict(http_status=response.status, ttfb_ms=round(first, 2), bytes=len(body),
                                at_limit=len(body)==c.max_bytes)
                    location = response.getheader("Location")
                    if location:
                        scheme = location.split(":",1)[0].lower()
                        info["location"] = (scheme + "://[redacted]" if scheme in ("http", "https")
                                            else "[redacted]")
                    if response.status >= 300:
                        status, code = "warn", "HTTP_STATUS"
                    elif first >= 1000:
                        status, code = "warn", "HTTP_SLOW"
                else:
                    status, info = probe(ip, c.icmp_enabled, left())
                    code = "ICMP_" + status.upper()
                left()
            except Denied as exc:
                status, code = "fail", str(exc)
            except (ValueError, OSError, http.client.HTTPException, KeyError, OverflowError) as exc:
                status = "fail"
                code = "TIMEOUT" if isinstance(exc, (TimeoutError, socket.timeout)) or time.monotonic() >= end else name.upper()+"_FAILED"
            stages.append(stage(name, status, elapsed(), code, **info))
            if status == "fail":
                break
    return result(stages, c)
