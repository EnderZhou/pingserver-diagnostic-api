# PingServer V2 · Site connectivity diagnostics

EnderZhou · Apache-2.0 · Python 3.9+ standard library

Run `python -m pingserver_v2.cli fixture healthy` offline or `python -m pingserver_v2.cli serve` for the Chinese console at http://127.0.0.1:8765/. Run `python -m unittest discover -v` for offline tests.

POST /ping was removed. POST JSON to /api/v1/diagnose with a fixture name or an authorized HTTP(S) URL in the url field. All DNS answers must pass policy before a single pinned connection. TLS and Host use the original domain. Redirects are never followed. The optional echo stage cannot establish website failure on its own.

Set --config before the subcommand. See config.example.json. Defaults deny live targets. LAN access requires explicit local authorization and an approved private subnet. Only cached neighbors are available. V2.0 intentionally disables active_icmp. After authorization, requests return ACTIVE_DISABLED for up to 32 addresses and TARGET_LIMIT above that. Offline tests do not verify live sites, real neighbor tables or cross-platform network behavior. No automatic fallback, monitoring or inventory.

Run `python -m pingserver_v2.cli mcp` for JSON-RPC over stdio. Import the optional site-connectivity-diagnostician ZIP from Releases or build it with python package_skill.py. The Skill ZIP includes standalone offline reports. Keep the service local. A non-loopback bind requires PING_API_KEY and disables LAN access. Never expose this HTTP server directly to the Internet.