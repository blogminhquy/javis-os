"""The Google Maps card talks to Google's own Maps Grounding Lite MCP server with an API key.

    python tests/run.py google_maps_connector      (no network)

The server (https://mapstools.googleapis.com/mcp) takes the key in the X-Goog-Api-Key header. Its tools/list answers
WITHOUT a key, so a Test that only listed tools would turn green on any key: the card declares one real call
(`validate`) and a wrong key must come back red. Every tool Google serves there is read-only (fixture read from the
live server), so the card starts and stays useful at Read only.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-maps-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import localefmt  # noqa: E402
import mcp_catalog  # noqa: E402
import mcp_client  # noqa: E402
import mcp_hub  # noqa: E402
import mcp_store  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


URL = "https://mapstools.googleapis.com/mcp"
LIVE = json.loads((ROOT / "tests" / "python" / "fixtures" / "google_maps_tools.json").read_text(encoding="utf-8"))["tools"]

# ---- 1. the catalog card
cat = {c["id"]: c for c in json.loads((ROOT / "system" / "mcp-catalog.json").read_text(encoding="utf-8"))["connectors"]}
m = cat.get("google-maps") or {}
auth = m.get("auth") or {}
check("the catalog has a Google Maps card", bool(m))
check("it points at Google's own server over HTTP", m.get("url") == URL and m.get("transport") == "http", m.get("url"))
check("an API key, one field", auth.get("type") == "apikey" and [f.get("key") for f in auth.get("fields") or []] == ["api_key"])
check("the key travels in the X-Goog-Api-Key header",
      (auth.get("fields") or [{}])[0].get("header") == "X-Goog-Api-Key: {api_key}")
check("the key never goes into the url", "key=" not in m.get("url", "").lower())
check("starts at read-only", m.get("default_perm") == "readonly", m.get("default_perm"))
check("the icon is one the dashboard ships",
      '"' + m.get("icon", "") + '"' in (ROOT / "dashboard" / "icons.manifest.json").read_text(encoding="utf-8"), m.get("icon"))
check("the guide says billing has to be on", "Billing" in auth.get("guide", ""))
check("the guide names the API to enable", "Maps Grounding Lite API" in auth.get("guide", ""))
check("a wizard step links straight to that API",
      any("apis/library/mapstools.googleapis.com" in s.get("link", "") for s in auth.get("steps") or []))

con = mcp_catalog.get("google-maps")
check("mcp_catalog loads the card", bool(con))
check("headers are built from the key", mcp_catalog.build_headers(con, {"api_key": "AIzaTEST"}) == {"X-Goog-Api-Key": "AIzaTEST"},
      mcp_catalog.build_headers(con, {"api_key": "AIzaTEST"}))

# ---- 2. every tool Google serves is classified on purpose
listed = set((con.get("tool_meta") or {}).get("read") or [])
check("the fixture holds the six tools read live", len(LIVE) == 6, sorted(LIVE))
check("tool_meta lists exactly the live tools", listed == set(LIVE), sorted(listed ^ set(LIVE)))
for name, info in LIVE.items():
    check(f"{name}: Google marks it read-only", info["read_only"])
    check(f"{name} is read", mcp_catalog.classify(con, name) == "read", mcp_catalog.classify(con, name))
    check(f"{name} runs at Read only", mcp_catalog.allowed(con, "readonly", "full", name)[0])
check("CANARY: a tool with a write name is not read", mcp_catalog.classify(con, "delete_place") != "read",
      mcp_catalog.classify(con, "delete_place"))
check("CANARY: so Read only blocks it", not mcp_catalog.allowed(con, "readonly", "full", "delete_place")[0])

# ---- 3. the Test button makes a real call, with what the tool requires
val = con.get("validate") or {}
check("the card declares a validate call", bool(val.get("tool")))
check("validate calls a tool the server has", val.get("tool") in LIVE, val.get("tool"))
check("validate calls a read tool", mcp_catalog.classify(con, val.get("tool", "")) == "read")
need = (LIVE.get(val.get("tool")) or {}).get("required") or ["?"]
check("validate sends every required argument", all(k in (val.get("args") or {}) for k in need), need)
q = ((val.get("args") or {}).get("queries") or [{}])[0]
check("the one query is a concrete address (resolve_names refuses 'restaurants' or chain names)",
      isinstance(q, dict) and "," in str(q.get("text", "")), q)


class Pool:
    """Stands in for the server: tools/list works with no key, a call needs a good one."""
    def __init__(self, call_answer):
        self.call_answer, self.calls, self.listed = call_answer, [], []

    async def list_tools(self, spec, fresh=False):
        self.listed.append(dict(spec.get("headers") or {}))
        return [{"name": n} for n in LIVE]

    async def call_tool(self, spec, tool, arguments):
        self.calls.append((dict(spec.get("headers") or {}), tool, arguments))
        return self.call_answer


cid, err = mcp_store.add_connection("google-maps", {"fields": {"api_key": "AIzaTEST"}})
check("a connection is added from the key", bool(cid) and not err, err)

real_pool = mcp_client.pool
try:
    ok_pool = Pool('{"results": [{"entity": {"displayName": "Hoan Kiem Lake"}}]}')
    mcp_client.pool = ok_pool
    res = asyncio.run(mcp_hub.validate_connection(cid))
    check("a good key: Test is green", res.get("ok") is True, res)
    check("a good key: all six tools are counted", res.get("tools") == 6, res.get("tools"))
    check("the call carries the key header", ok_pool.calls and ok_pool.calls[0][0].get("X-Goog-Api-Key") == "AIzaTEST",
          ok_pool.calls[:1])
    check("the call is the declared one", ok_pool.calls and ok_pool.calls[0][1:] == (val["tool"], val["args"]), ok_pool.calls[:1])

    bad_pool = Pool("ERROR: gọi tool lỗi: McpHttpError: HTTP 400: API key not valid. Please pass a valid API key.")
    mcp_client.pool = bad_pool
    tok = localefmt.dat_ngon_ngu_yeu_cau("vi")
    try:
        res = asyncio.run(mcp_hub.validate_connection(cid))
    finally:
        localefmt.bo_ngon_ngu_yeu_cau(tok)
    check("a wrong key: Test is red although tools/list answered", res.get("ok") is False and bad_pool.listed, res)
    check("a wrong key: the message says the key", "Key" in res.get("error", "") and "API key not valid" in res.get("error", ""),
          res.get("error"))

    # CANARY: without the validate call the same wrong key would have passed. Proves step 3 is what turns it red.
    saved = con.pop("validate")
    try:
        res = asyncio.run(mcp_hub.validate_connection(cid))
    finally:
        con["validate"] = saved
    check("CANARY: listing tools alone passes a wrong key", res.get("ok") is True, res)
finally:
    mcp_client.pool = real_pool

# ---- 4. English
tok = localefmt.dat_ngon_ngu_yeu_cau("en")
try:
    pub = {c["id"]: c for c in mcp_catalog.public_catalog()}.get("google-maps") or {}
finally:
    localefmt.bo_ngon_ngu_yeu_cau(tok)
check("English: the description is translated", pub.get("description", "").startswith("Google Maps right in chat"),
      pub.get("description", "")[:60])
check("English: the field placeholder is translated", (pub.get("fields") or [{}])[0].get("placeholder") == "e.g. AIzaSy...")
check("English: every wizard step is translated", len(pub.get("steps") or []) == 4
      and all(s.get("text") and s.get("link_label") for s in pub.get("steps") or []))

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nOK - test_google_maps_connector: all passed")
