import json
import sys
from .pipeline import diagnose
from .fixtures import NAMES, fixture
from .neighbors import inspect
from .policy import Denied

def tool(name, properties, required):
    return dict(name=name, description=name.replace("_"," "), inputSchema=dict(
        type="object", properties=properties, required=required, additionalProperties=False))

TOOLS = [tool("diagnose_site", {"url":{"type":"string"}, "fixture":{"type":"string","enum":list(NAMES)}}, []),
         tool("inspect_lan_neighbors", {"cidr":{"type":"string"}, "authorized":{"type":"boolean"}}, ["cidr","authorized"]),
         tool("list_demo_fixtures", {}, [])]

def call(c, method, params):
    if method == "initialize":
        return dict(protocolVersion="2024-11-05", capabilities={"tools":{}},
                    serverInfo=dict(name="pingserver",version="2.0.0"))
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools":TOOLS}
    if method != "tools/call":
        raise LookupError()
    name, args = params.get("name"), params.get("arguments",{})
    if name == "diagnose_site":
        value = fixture(args["fixture"]) if set(args)=={"fixture"} else diagnose(c, **args)
    elif name == "inspect_lan_neighbors" and set(args) <= {"cidr","authorized"}:
        value = inspect(c, **args)
    elif name == "list_demo_fixtures" and not args:
        value = NAMES
    else:
        raise ValueError()
    return dict(content=[dict(type="text",text=json.dumps(value,ensure_ascii=False))])

def serve(c):
    while True:
        raw = sys.stdin.buffer.readline(16385)
        if not raw:
            break
        response = {"jsonrpc":"2.0","id":None}
        try:
            if len(raw)>16384:
                while raw and not raw.endswith(b"\n"):
                    raw = sys.stdin.buffer.readline(16385)
                raise ValueError()
            msg = json.loads(raw)
            if not isinstance(msg,dict) or msg.get("jsonrpc")!="2.0" or not isinstance(msg.get("method"),str):
                response["error"] = dict(code=-32600,message="Invalid request")
            elif "id" not in msg:
                continue
            else:
                if type(msg["id"]) not in (int, str):
                    raise ValueError()
                response["id"] = msg["id"]
                response["result"] = call(c,msg["method"],msg.get("params",{}))
        except json.JSONDecodeError:
            response["error"] = dict(code=-32700,message="Parse error")
        except Denied as exc:
            response["error"] = dict(code=-32602,message=str(exc))
        except LookupError:
            response["error"] = dict(code=-32601,message="Method not found")
        except Exception:
            response["error"] = dict(code=-32602,message="Invalid params")
        print(json.dumps(response),flush=True)
