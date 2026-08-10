# PingServer Diagnostic API

[![Tests](https://github.com/EnderZhou/pingserver-diagnostic-api/actions/workflows/test.yml/badge.svg)](https://github.com/EnderZhou/pingserver-diagnostic-api/actions/workflows/test.yml)

[简体中文](README.md) | English

PingServer is a lightweight HTTP API for on-demand ICMP diagnostics in private networks, automation workflows, and AI agents.

Its distinguishing feature is bounded neighbor evidence: when an IPv4 target is unreachable, PingServer progressively probes a limited number of addresses in the same subnet. It stops submitting new probes after finding a configurable number of reachable references. This helps distinguish a target-specific failure from broader loss of connectivity without scanning the entire subnet.

## Highlights

- Stable `POST /ping` JSON API.
- IPv4 and IPv6 target validation; hostnames are intentionally rejected.
- Bounded, progressive IPv4 neighbor checks only after target failure.
- CIDR allowlist, optional API key, per-source rate limiting, concurrency limits, caching, and rotating logs.
- Windows and Linux ping-output parsing.
- PyInstaller support for a single-file Windows executable.
- Tests use mocks and do not probe real networks.

## Safe quick start

Python 3.9+ is required.

```bash
python -m venv .venv
# Activate the virtual environment for your platform.
python -m pip install -r requirements.txt
cp config.example.json config.json
python ping_server.py
```

The example binds to `127.0.0.1` and permits only RFC 5737 and RFC 3849 documentation networks. Replace `allowed_target_cidrs` with the smallest network ranges you are authorized to test. Configure a strong API key before binding to a non-loopback interface.

```bash
curl -X POST http://127.0.0.1:5555/ping \
  -H 'Content-Type: application/json' \
  -d '{"ip":"192.0.2.10","count":4}'
```

See the [Chinese README](README.md) for full configuration, response examples, Windows build instructions, and diagnostic interpretation.

## Contributing and support

Use GitHub Issues for actionable bugs, Discussions for questions and design ideas, and pull requests for reviewed changes. Read [CONTRIBUTING.md](CONTRIBUTING.md) and report vulnerabilities according to [SECURITY.md](SECURITY.md).

Maintainer: [EnderZhou](https://github.com/EnderZhou). Public project email: [job@aroc.fun](mailto:job@aroc.fun). Please prefer GitHub private vulnerability reporting for security issues.

## License

Apache License 2.0. See [LICENSE](LICENSE).
