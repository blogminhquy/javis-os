"""Sign-in addresses from an MCP server's metadata are used only when they are web addresses (2026-12-22).

    python tests/run.py oauth_endpoint_scheme      (no network)

The dashboard opens `authorization_endpoint` in the owner's browser and the server posts the grant to `token_endpoint`.
Both come from the service being connected, so `oauth_mcp._discover` takes https only, plain http for this machine or
for an MCP the owner typed as http, and nothing else; a bad `registration_endpoint` is left out.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
from unittest.mock import patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-oauth-scheme-")

import oauth_mcp  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(extra)[:300]}]"))
    if not cond:
        _fails.append(name)


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body, self.headers = status, body or {}, {}

    def json(self):
        return dict(self._body)


def discover(meta, url="https://mcp.example/mcp"):
    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            return Resp(200, {})

        async def get(self, u, **k):
            return Resp(200, meta) if u.endswith("/.well-known/oauth-authorization-server") else Resp(404)
    with patch.object(oauth_mcp.httpx, "AsyncClient", Client):
        return asyncio.run(oauth_mcp._discover(url))


GOOD = {"authorization_endpoint": "https://login.example/authorize", "token_endpoint": "https://login.example/token",
        "registration_endpoint": "https://login.example/register"}
md = discover(GOOD)
check("https endpoints are used as given", md and all(md[k] == v for k, v in GOOD.items()), md)
for bad in ("javascript:void(0)", " JavaScript:void(0)", "data:text/html,x", "file:///etc/hosts", "http://login.example/x",
            "//login.example/x", "/authorize", "https:", "", None, 7):
    check(f"authorization_endpoint {bad!r} is refused", discover(dict(GOOD, authorization_endpoint=bad)) is None)
    check(f"token_endpoint {bad!r} is refused", discover(dict(GOOD, token_endpoint=bad)) is None)
    md = discover(dict(GOOD, registration_endpoint=bad))
    check(f"registration_endpoint {bad!r} is left out, sign-in goes on", md and "registration_endpoint" not in md, md)
LOCAL = {"authorization_endpoint": "http://localhost:9000/authorize", "token_endpoint": "http://127.0.0.1:9000/token"}
check("plain http on this machine is allowed", discover(LOCAL) is not None)
LAN = {"authorization_endpoint": "http://nas.lan/authorize", "token_endpoint": "http://nas.lan/token"}
check("plain http is allowed when the owner typed the MCP as http", discover(LAN, "http://nas.lan/mcp") is not None)
check("a script address is refused there too",
      discover(dict(LAN, authorization_endpoint="javascript:void(0)"), "http://nas.lan/mcp") is None)

# The dashboard refuses it again before it opens anything.
apps = (ROOT / "dashboard" / "console-apps.js").read_text(encoding="utf-8")
starts = apps.count('postJson("/connect/oauth/start"')
check("every sign-in start of the Apps page goes through webSignIn", starts > 0 and apps.count(".then(webSignIn)") == starts,
      (starts, apps.count(".then(webSignIn)")))

print()
print(f"{len(_fails)} failed" if _fails else "all passed")
sys.exit(1 if _fails else 0)
