import os
import socket
import ssl
import time
import unittest
from unittest.mock import patch
from pingserver_v2 import pipeline, icmp
from pingserver_v2.config import Config
from pingserver_v2.policy import Policy, Denied, public
from pingserver_v2.neighbors import inspect, entries
from pingserver_v2.ratelimit import Gate
from pingserver_v2.fixtures import fixture, NAMES
from pingserver_v2.report import export

SITE = Config(allowed_hosts=["example.com"])
URL = "https://example.com"
LAN = Config(lan_probe_enabled=True,allowed_lan_cidrs=["192.168.1.0/24"])
CIDR = LAN.allowed_lan_cidrs[0]

class Safety(unittest.TestCase):
    def test_config(self):
        for kw in (dict(timeout=True),dict(timeout=8.1),dict(ports=[False]),dict(max_bytes=65537),
                   dict(concurrency=5),dict(rate=121),dict(capacity=0),dict(icmp_enabled=1)):
            with self.assertRaises(ValueError):
                Config(**kw)
        with self.assertRaises(AttributeError):
            SITE.rate = 5

    def test_empty(self):
        with patch("socket.getaddrinfo") as dns, patch("subprocess.Popen") as proc:
            self.assertEqual(pipeline.diagnose(Config(),URL)["summary"],"URL_BLOCKED")
            dns.assert_not_called()
            proc.assert_not_called()

    def test_urls(self):
        for u in ("ftp://example.com","http://@example.com",URL+":8080",URL+":0",
                  "https://[fe80::1%25a]",URL+"\r\n",URL+".example.com",URL+"/#x"):
            with self.assertRaises(ValueError):
                Policy(SITE).site(u)

    def test_plain_http_loopback(self):
        # A socket pair exercises the real HTTP parser without any routed connection.
        client, peer = socket.socketpair()
        class LocalTransport:
            def __enter__(self):
                return self
            def __exit__(self,*args):
                client.close()
            def connect(self, address):
                if address != ("192.0.2.1",80):
                    raise AssertionError()
            def __getattr__(self,name):
                return getattr(client,name)
        with peer, patch.object(Policy,"resolve",return_value="192.0.2.1"), patch(
                "socket.socket",return_value=LocalTransport()):
            peer.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nsensitive")
            r = pipeline.diagnose(Config(allowed_hosts=SITE.allowed_hosts,max_bytes=4),"http://example.com")
            self.assertEqual(r["stages"][3]["evidence"]["bytes"],4)
            self.assertNotIn("sensitive",export(r))

    def test_special(self):
        for ip in ("127.0.0.1","10.0.0.1","172.16.0.1","192.168.1.1","169.254.169.254",
                   "224.0.0.1","240.0.0.1","::1","fc00::1","fe80::1%a","::ffff:192.0.2.1",
                   "ff02::1","::","2001:db8::1","192.0.2.1","198.51.100.2"):
            with self.assertRaises(ValueError):
                public(ip)

    def test_mixed(self):
        with patch("socket.getaddrinfo",return_value=[(0,0,0,0,(v,80)) for v in ("192.0.2.1","::1")]),                 patch("socket.socket") as sock,patch("subprocess.Popen") as proc:
            with patch("pingserver_v2.policy.public",side_effect=lambda v:v if v=="192.0.2.1" else public(v)):
                self.assertEqual(pipeline.diagnose(SITE,URL)["summary"],"ADDRESS_BLOCKED")
            sock.assert_not_called()
            proc.assert_not_called()

    def test_lan_config(self):
        for n in ("127.0.0.0/8","192.0.2.0/24","169.254.0.0/16","224.0.0.0/4","::1/128","0.0.0.0/0"):
            with self.assertRaises(ValueError):
                Config(allowed_lan_cidrs=[n])

    def test_lan_gates(self):
        for c,n,a in ((Config(),CIDR,True),(LAN,CIDR,1),(LAN,CIDR,False),
                      (LAN,"192.168.0.0/23",True),(LAN,"192.0.2.0/24",True),
                      (Config(lan_probe_enabled=True),CIDR,True)):
            with self.assertRaises(Denied):
                inspect(c,n,a)

    def test_active_disabled_by_default(self):
        with patch("subprocess.Popen") as process:
            for cfg, approved in ((Config(),True),(LAN,False),(LAN,1)):
                with self.assertRaisesRegex(Denied,"LAN_PROBE_DISABLED"):
                    inspect(cfg,CIDR,approved,"active_icmp")
            process.assert_not_called()

    def test_active_rejects_special_ranges(self):
        with patch("subprocess.Popen") as process:
            for network in ("127.0.0.0/28","169.254.169.254/32","224.0.0.0/28",
                            "192.0.2.0/28","::1/128","192.168.0.0/23"):
                with self.assertRaises(ValueError):
                    inspect(LAN,network,True,"active_icmp")
            process.assert_not_called()

    def test_demo_rows(self):
        report = fixture("lan_neighbors_demo")
        rows = report["stages"][0]["evidence"]["neighbors"]
        self.assertEqual([r["index"] for r in rows],[1,2,3])
        self.assertEqual([r["state"] for r in rows],["reachable","stale","reachable"])
        self.assertIn("#2 主机 · 192.168.1.*",export(report,"md"))

    def test_read_only_rows(self):
        with patch("platform.system",return_value="Windows"), patch("subprocess.run") as run:
            run.return_value.stdout = b"192.168.1.2 02-00-00-00-00-02 dynamic"
            r = inspect(LAN,CIDR,True)
            row = r["stages"][0]["evidence"]["neighbors"][0]
            self.assertEqual(row,dict(index=1,role="设备",state="cached",
                                      address="192.168.1.*",source="neighbor_table"))
            self.assertNotIn("02-00",export(r))

    def test_modes_separate(self):
        with patch("pingserver_v2.neighbors.inspect") as read, patch("subprocess.Popen") as proc:
            self.assertEqual(pipeline.diagnose(LAN,URL)["summary"],"URL_BLOCKED")
            read.assert_not_called()
            proc.assert_not_called()

    def test_no_active(self):
        with patch("subprocess.Popen") as proc:
            for n,reason in ((CIDR,"TARGET_LIMIT"),("192.168.1.0/27","ACTIVE_DISABLED")):
                with self.assertRaisesRegex(Denied,reason):
                    inspect(LAN,n,True,"active_icmp")
            proc.assert_not_called()

    def test_cache_samples(self):
        p = Policy(LAN)
        net = p.lan(CIDR,True)
        lines = """  192.168.1.2  02-00-00-00-00-02 dynamic
192.168.1.3 dev eth0 lladdr 02:00:00:00:00:03 STALE
? (192.168.1.4) at 02:00:00:00:00:04
192.0.2.1 dev eth0 lladdr 02:00:00:00:00:05"""
        with patch.object(p,"assert_lan_target_allowed",wraps=p.assert_lan_target_allowed) as check:
            self.assertEqual(entries(lines,p,net),["192.168.1.*"]*3)
            self.assertEqual(check.call_count,4)
        self.assertEqual(len(entries((lines+"\n")*20,p,net)),32)

    def test_rate(self):
        g = Gate(Config(rate=1,capacity=2))
        with patch("pingserver_v2.ratelimit.monotonic",return_value=1) as clock:
            self.assertTrue(g.charge("a","guest"))
            self.assertFalse(g.charge("a","guest"))
            g.charge("b","guest")
            g.charge("c","guest")
            self.assertEqual(len(g.entries),2)
            self.assertNotIn(("a","guest"),g.entries)
            clock.return_value=62
            self.assertTrue(g.charge("c","guest"))
            self.assertEqual(len(g.entries),1)

class Echo(unittest.TestCase):
    def test_windows(self):
        self.assertEqual(icmp.parse("时间<1ms (0% 丢失)".encode("gbk"))[1]["rtt_ms"],"<1")
        self.assertEqual(icmp.parse(b"Lost = 1 (100% loss)")[0],"warn")

    def test_unix(self):
        for value in (b"time=2.46 ms",b"time=0.041 ms"):
            self.assertEqual(icmp.parse(value)[0],"ok")
        self.assertEqual(icmp.parse(b"100.0% packet loss")[0],"warn")

    def test_unknown(self):
        self.assertEqual(icmp.parse(b"?")[0],"unknown")
        self.assertEqual(icmp.probe("",False,1)[0],"unavailable")
        with patch.object(icmp,"command",return_value=[]):
            self.assertEqual(icmp.probe("",True,1)[0],"unavailable")

    def test_commands(self):
        for bad in ("-n","fe80::1%4"):
            with self.assertRaises(ValueError):
                icmp.command("linux",bad)
        with patch.object(icmp,"public",side_effect=lambda x:x):
            for system,wait in (("windows","800"),("linux","1"),("darwin","800")):
                self.assertEqual(icmp.command(system,"192.0.2.1")[-2],wait)

class Pipeline(unittest.TestCase):
    def setUp(self):
        def mock(name,**kw):
            p = patch(name,**kw)
            self.addCleanup(p.stop)
            return p.start()
        self.dns = mock("socket.getaddrinfo",return_value=[(0,0,0,0,("192.0.2.1",443))])
        mock("pingserver_v2.policy.public",side_effect=lambda ip:ip)
        self.socket = mock("socket.socket").return_value
        self.sock = self.socket.__enter__.return_value
        self.wrap = mock("ssl.create_default_context").return_value.wrap_socket
        self.tls = self.wrap.return_value.__enter__.return_value
        self.tls.getpeercert.return_value={"notAfter":"Jan  1 00:00:00 2037 GMT"}
        self.http = mock("http.client.HTTPResponse").return_value.__enter__.return_value
        self.http.status = 200
        self.http.length = None
        self.http.getheader.return_value = None
        self.http.read.return_value = b"body"
        self.proc = mock("subprocess.Popen")

    def test_pin_sni_host(self):
        with patch.dict(os.environ,HTTPS_PROXY="http://192.0.2.1"):
            r = pipeline.diagnose(SITE,URL+"/private?q=hidden")
        self.dns.assert_called_once()
        self.sock.connect.assert_called_once_with(("192.0.2.1",443))
        self.assertEqual(self.wrap.call_args.kwargs["server_hostname"],"example.com")
        self.assertIn(b"Host: example.com",self.tls.sendall.call_args.args[0])
        self.assertEqual(r["summary"],"OK")
        self.assertEqual(r["stages"][-1]["status"],"unavailable")
        self.assertNotIn("hidden",export(r))
        self.proc.assert_not_called()

    def test_dns_fail(self):
        self.dns.side_effect=socket.gaierror()
        r = pipeline.diagnose(SITE,URL)
        self.assertEqual([s["status"] for s in r["stages"]],["fail"]+["skipped"]*4)
        self.sock.connect.assert_not_called()
        self.proc.assert_not_called()

    def test_tls_expired(self):
        self.tls.do_handshake.side_effect=ssl.SSLCertVerificationError()
        self.assertEqual(pipeline.diagnose(SITE,URL)["summary"],"TLS_FAILED")
        self.http.begin.assert_not_called()

    def test_redirect_limit(self):
        self.http.status=302
        self.http.getheader.return_value="https://example.com/private"
        self.http.read.return_value=b"x"*65536
        r = pipeline.diagnose(SITE,URL)
        self.assertTrue(r["stages"][3]["evidence"]["at_limit"])
        self.http.read.assert_called_once_with(65536)
        self.dns.assert_called_once()
        self.assertNotIn("private",export(r))

    def test_timeout(self):
        self.http.read.side_effect=socket.timeout()
        self.assertEqual(pipeline.diagnose(SITE,URL)["summary"],"TIMEOUT")
        self.socket.__exit__.assert_called_once()
        self.wrap.return_value.__exit__.assert_called_once()

    def test_slow(self):
        self.http.fp.peek.side_effect=lambda n:time.sleep(1.02)
        self.assertEqual(pipeline.diagnose(SITE,URL)["summary"],"HTTP_SLOW")

    def test_dns_deadline(self):
        self.dns.side_effect = lambda *a, **kw: time.sleep(.25)
        result = pipeline.diagnose(Config(allowed_hosts=SITE.allowed_hosts,timeout=.1),URL)
        self.assertEqual(result["summary"],"TIMEOUT")
        self.sock.connect.assert_not_called()

    def test_socket_budget(self):
        self.http.read.side_effect = lambda n: time.sleep(.16) or b""
        r = pipeline.diagnose(Config(allowed_hosts=SITE.allowed_hosts,timeout=.1),URL)
        self.tls.shutdown.assert_called_once()
        self.assertEqual(r["summary"],"TIMEOUT")

    def test_fixtures(self):
        with patch("socket.socket") as sock:
            for n in NAMES:
                r = fixture(n)
                self.assertIn("fixture",export(r,"md"))
                self.assertEqual(r["schema_version"],"2.0")
                for s in r["stages"]:
                    self.assertEqual(set(s),set("name status duration_ms reason_code evidence next_step".split()))
            sock.assert_not_called()
            self.dns.assert_not_called()
            self.proc.assert_not_called()
