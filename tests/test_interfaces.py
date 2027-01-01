import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
import zipfile
from pathlib import Path
from pingserver_v2.config import Config, logger
from pingserver_v2.server import Server

ROUTE = "/api/v1/diagnose"

class HTTP(unittest.TestCase):
    def setUp(self):
        self.s = Server(("127.0.0.1",0),Config())
        thread = threading.Thread(target=self.s.serve_forever,args=(.02,))
        thread.start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.s.shutdown)

    def post(self,path=ROUTE,body=b'{"fixture":"healthy"}',**headers):
        conn = http.client.HTTPConnection(*self.s.server_address,timeout=3)
        try:
            conn.request("POST",path,body,{"Content-Type":"application/json",**headers})
            r = conn.getresponse()
            data = json.loads(r.read())
            if r.status>=400:
                self.assertEqual(set(data),{"error","schema_version","request_id"})
            return r.status,data
        finally:
            conn.close()

    def test_old(self):
        self.assertEqual(self.post("/ping")[0],404)

    def test_origin(self):
        for h in ({"Host":"example.com"},{"Origin":"https://example.com"}):
            self.assertEqual(self.post(**h)[0],403)

    def test_body(self):
        self.assertEqual(self.post(body=b"x"*16385)[0],413)
        self.assertEqual(self.post(body=b"[")[0],400)
        self.assertEqual(self.post(**{"Content-Type":"text/plain"})[0],415)

    def test_active_http_closed(self):
        status,body = self.post("/api/v1/lan-neighbors",b'{"source":"active_icmp","authorized":true}')
        self.assertEqual((status,body["error"]["code"]),(403,"LAN_PROBE_DISABLED"))

    def test_remote(self):
        with self.assertRaises(ValueError):
            Server(("0.0.0.0",0),Config()," ")
        self.s.remote = True
        self.s.config = Config(lan_probe_enabled=True)
        self.assertEqual(self.post("/api/v1/lan-neighbors")[1]["error"]["code"],"LAN_PROBE_DISABLED")

    def test_utf8(self):
        self.s.key = ("测"+uuid.uuid4().hex).encode()
        self.assertEqual(self.post()[0],401)
        self.assertEqual(self.post(**{"X-API-Key":self.s.key})[0],200)

    def test_logs(self):
        with self.assertLogs(logger,level="INFO") as logs:
            self.post(body=b'{"url":"https://example.com/personal"}')
            self.s.shutdown()
        self.assertNotIn("personal",str(logs.output))
        self.assertEqual(set(json.loads(logs.records[0].message)),set("request_id mode status duration_ms reason_code".split()))

    def test_no_html(self):
        conn = http.client.HTTPConnection(*self.s.server_address,timeout=2)
        conn.request("DELETE","/ping")
        r = conn.getresponse()
        self.assertEqual(json.loads(r.read())["error"]["code"],"HTTP_ERROR")
        conn.close()

    def test_slots(self):
        for _ in range(self.s.config.concurrency):
            self.s.gate.slots.acquire()
        self.assertEqual(self.post()[0],429)

    def test_export(self):
        rid = self.post()[1]["request_id"]
        data = self.post("/api/v1/report",json.dumps(dict(request_id=rid,format="md",text="ignored")))[1]
        self.assertIn("fixture",data["text"])
        self.assertNotIn("ignored",data["text"])

    def test_rate_failure(self):
        self.s.gate.c = Config(rate=1)
        self.assertEqual(self.post("/ping")[0],404)
        self.assertEqual(self.post()[0],429)

def cli(*args,stdin="",cwd=None):
    env = {k:v for k,v in os.environ.items() if not k.startswith("PING_")}
    return subprocess.run([sys.executable,"-B","-X","utf8",*args],input=stdin,
                          timeout=8,encoding="utf8",capture_output=True,check=True,cwd=cwd,env=env).stdout

class Interfaces(unittest.TestCase):
    def test_cli(self):
        self.assertIn("fixture",cli("-m","pingserver_v2.cli","fixture","healthy","--format","md"))

    def test_rpc(self):
        methods = ["initialize","notifications/initialized","ping","tools/list","tools/call","tools/call","tools/call"]
        frames = []
        for i,m in enumerate(methods):
            frame = dict(jsonrpc="2.0",method=m)
            if i!=1:
                frame["id"]=i
            if i>=4:
                frame["params"]=[dict(name="diagnose_site",arguments=dict(fixture="healthy")),
                                  dict(name="inspect_lan_neighbors"),dict(name="list_demo_fixtures")][i-4]
            frames.append(json.dumps(frame))
        raw = cli("-m","pingserver_v2.cli","mcp",stdin="\n".join(frames)+"\n")
        rows = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual([r["id"] for r in rows],[0,2,3,4,5,6])
        self.assertEqual(len(rows[2]["result"]["tools"]),3)
        self.assertIn("fixture",rows[3]["result"]["content"][0]["text"])
        self.assertEqual(rows[4]["error"]["message"],"LAN_PROBE_DISABLED")
        self.assertEqual(len(json.loads(rows[5]["result"]["content"][0]["text"])),7)

    def test_skill(self):
        name = "site-connectivity-diagnostician"
        from package_skill import package
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        temp = folder.name
        archive = Path(temp) / "skill.zip"
        package(archive)
        with zipfile.ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()),8)
            for path in z.namelist():
                self.assertTrue(path.startswith(name+"/"))
                self.assertEqual(z.read(path),(Path("skill")/path).read_bytes())
            z.extractall(temp)
            self.assertIn("fixture",cli(name+"/scripts/run_diagnose.py","fixture","healthy",cwd=temp))
            demo = cli(name+"/scripts/run_diagnose.py","fixture","lan_neighbors_demo",cwd=temp)
            self.assertEqual(len(json.loads(demo)["stages"][0]["evidence"]["neighbors"]),3)
