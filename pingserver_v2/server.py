import hmac
import json
import time
import uuid
import threading
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from .config import audit
from .fixtures import NAMES, fixture
from .neighbors import inspect
from .pipeline import diagnose
from .policy import Denied
from .ratelimit import Gate
from .report import export

WEB = Path(__file__).parent / "web"
if not WEB.is_dir():
    WEB = WEB.parent.parent / "web"
ASSETS = {"/": ("index.html","text/html"), "/assets/app.js": ("app.js","text/javascript"),
          "/assets/style.css": ("style.css","text/css")}

class Server(ThreadingHTTPServer):
    def __init__(self, address, config, key=""):
        self.remote = not ip_address(address[0]).is_loopback
        if self.remote and not key.strip():
            raise ValueError("KEY_REQUIRED")
        self.key = key.encode()
        self.config = config
        self.gate = Gate(config)
        self.connections = threading.BoundedSemaphore(24)
        self.cache = OrderedDict()
        self.lock = threading.Lock()
        super().__init__(address, Handler)

    def server_bind(self):
        # Avoid reverse lookup of the local machine.
        import socketserver
        socketserver.TCPServer.server_bind(self)
        self.server_port = self.server_address[1]

    def process_request(self, request, address):
        if not self.connections.acquire(False):
            self.shutdown_request(request)
            return
        request.settimeout(5)
        super().process_request(request, address)

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.connections.release()

    def handle_error(self, *args):
        pass

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, status, data, mime="application/json", code="OK"):
        self.close_connection = True
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response_only(status)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection","close")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        audit(self.rid, self.mode, status, round((time.monotonic()-self.start)*1000), code)

    def fail(self, status, code):
        self.respond(status, dict(schema_version="2.0", request_id=self.rid,
                     error=dict(code=code, message="请求被拒绝，请核对策略与参数")), code=code)

    def send_error(self, code, *args):
        self.begin()
        self.request_version = "HTTP/1.0"
        self.fail(code, "HTTP_ERROR")

    def begin(self):
        self.rid, self.start, self.mode = uuid.uuid4().hex, time.monotonic(), "http"

    def do_GET(self):
        self.begin()
        try:
            self.dispatch()
        except Denied as exc:
            self.fail(403, str(exc))
        except (ValueError, TypeError, RecursionError):
            self.fail(400, "BAD_REQUEST")
        except Exception:
            self.fail(500, "INTERNAL")

    do_POST = do_GET

    def dispatch(self):
        s, h, path = self.server, self.headers, self.path
        valid = hmac.compare_digest(h.get("X-API-Key","").encode("latin1"), s.key)
        if not s.gate.charge(self.client_address[0], "key" if valid and s.key else "guest"):
            return self.fail(429,"RATE_LIMIT")
        host = h.get("Host","")
        hosts = {f"{v}:{s.server_port}" for v in (s.server_address[0],"localhost","127.0.0.1")}
        if (host not in hosts or h.get("Origin","http://"+host) != "http://"+host or
            any(len(h.get_all(k, []))>1 for k in ("Host","Origin","Content-Length","Content-Type","X-API-Key"))):
            return self.fail(403,"ORIGIN_BLOCKED")
        if self.command == "GET":
            if path == "/healthz":
                return self.respond(200,dict(status="ok",lan=s.config.lan_probe_enabled and not s.remote,
                                             icmp=s.config.icmp_enabled, keyed=bool(s.key)))
            if path == "/api/v1/fixtures":
                return self.respond(200,NAMES)
            if path in ASSETS:
                file, mime = ASSETS[path]
                return self.respond(200,(WEB/file).read_bytes(),mime)
            return self.fail(404,"NOT_FOUND")
        if path not in ("/api/v1/diagnose","/api/v1/lan-neighbors","/api/v1/report"):
            return self.fail(404,"NOT_FOUND")
        if s.key and not valid:
            return self.fail(401,"UNAUTHORIZED")
        if path.endswith("lan-neighbors") and (s.remote or not s.config.lan_probe_enabled):
            return self.fail(403,"LAN_PROBE_DISABLED")
        if "Transfer-Encoding" in h or not h.get("Content-Length","").isascii() or not h.get("Content-Length","").isdigit():
            return self.fail(400,"LENGTH_REQUIRED")
        size = int(h["Content-Length"])
        if size > 16384:
            return self.fail(413,"BODY_LIMIT")
        if h.get_content_type() != "application/json":
            return self.fail(415,"JSON_REQUIRED")
        raw = self.rfile.read(size)
        obj = json.loads(raw.decode())
        if type(obj) != dict or len(raw)!=size:
            raise ValueError()
        if not s.gate.slots.acquire(False):
            return self.fail(429,"BUSY")
        try:
            if path.endswith("report"):
                with s.lock:
                    item = s.cache.get(obj.get("request_id"))
                if not item or item[0] < time.monotonic():
                    return self.fail(404,"EXPIRED")
                return self.respond(200,dict(text=export(item[1],obj.get("format"))))
            if path.endswith("diagnose"):
                report = fixture(obj["fixture"]) if set(obj)=={"fixture"} else diagnose(s.config, **obj)
            else:
                if obj.get("mask_addresses", True) is not True:
                    raise Denied("MASK_REQUIRED")
                report = inspect(s.config, **obj)
            self.mode = report["mode"]
            report["request_id"] = self.rid
            with s.lock:
                while s.cache and next(iter(s.cache.values()))[0] <= time.monotonic():
                    s.cache.popitem(last=False)
                s.cache[self.rid] = time.monotonic()+300, report
                if len(s.cache)>64:
                    s.cache.popitem(last=False)
            self.respond(200,report,code=report["summary"])
        finally:
            s.gate.slots.release()
