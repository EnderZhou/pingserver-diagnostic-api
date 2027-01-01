import argparse
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
if sys.argv[1:2] == ["fixture"]:
    p = argparse.ArgumentParser()
    p.add_argument("command")
    p.add_argument("name")
    p.add_argument("--format", choices=["md","json"], default="json")
    p.add_argument("--mask-ips", action="store_true")
    args = p.parse_args()
    records = json.loads((root/"references"/"demos.json").read_text(encoding="utf8"))
    if args.name not in records:
        p.error("Unknown fixture")
    print(records[args.name][args.format])
elif sys.argv[1:2] in (["diagnose"], ["lan-neighbors"]):
    if root.parent.name == "skill" and (root.parent.parent/"pingserver_v2"/"cli.py").is_file():
        sys.path.insert(0, str(root.parent.parent))
    try:
        from pingserver_v2.cli import main
    except ImportError:
        sys.exit("Install PingServer V2 for live mode")
    main()
else:
    sys.exit("Choose fixture, diagnose or lan-neighbors")