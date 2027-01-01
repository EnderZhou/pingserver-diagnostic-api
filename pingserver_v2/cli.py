import argparse
import os
import sys
from .config import load
from .server import Server
from .fixtures import fixture, NAMES
from .neighbors import inspect
from .pipeline import diagnose
from .report import export
from .mcp_server import serve

def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    commands = parser.add_subparsers(dest="cmd",required=True)
    for name in ("serve","mcp","fixture","diagnose","lan-neighbors"):
        p = commands.add_parser(name)
        if name == "serve":
            p.add_argument("--bind",default="127.0.0.1")
            p.add_argument("--port",type=int,default=8765)
        elif name != "mcp":
            p.add_argument("value",choices=NAMES if name=="fixture" else None)
            p.add_argument("--format",choices=["md","json"],default="json")
            p.add_argument("--mask-ips",action="store_true")
            if name=="lan-neighbors":
                p.add_argument("--authorized",action="store_true")
    a = parser.parse_args()
    try:
        c = load(a.config)
        if a.cmd=="serve":
            with Server((a.bind,a.port),c,os.getenv("PING_API_KEY","")) as server:
                return server.serve_forever()
        if a.cmd=="mcp":
            return serve(c)
        if a.cmd=="fixture":
            r = fixture(a.value)
        elif a.cmd=="diagnose":
            r = diagnose(c,a.value)
        else:
            r = inspect(c,a.value,a.authorized)
        print(export(r,a.format,a.mask_ips))
    except (OSError,ValueError,TypeError):
        parser.error("Configuration or request rejected")

if __name__=="__main__":
    main()
