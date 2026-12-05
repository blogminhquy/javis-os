"""The Google Maps card talks to Google's own Maps Grounding Lite MCP server with an API key.

    python tests/run.py google_maps_connector      (no network: the server is a stand-in behind httpx)

The server (https://mapstools.googleapis.com/mcp) takes the key in the X-Goog-Api-Key header. Its tools/list answers
WITHOUT a key, so a check that only lists tools is green on any key. Three places must make the card's real call
(`validate`) instead:
  - Connect and Test the connection (/connect/test),
  - Save and check after a key change (/connect/health/check),
  - the status light: a key the real call turned down stays red, and the 10-minute ping does not repaint it green
    while the key is the same.
The stand-in answers exactly as the live server did on 2026-12-05: tools/list to anyone, a call with a wrong key as
HTTP 400 carrying {"result": {"isError": true, "content": [{"text": "API key not valid..."}]}}.
Every tool Google serves there is read-only (fixture read from the live server), so the card works at Read only.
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

import httpx  # noqa: E402
import main  # noqa: E402
import connect_health  # noqa: E402
import localefmt  # noqa: E402
import mcp_catalog  # noqa: E402
import mcp_client  # noqa: E402
import mcp_store  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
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
check("starts at read-only", m.get("default_perm") == "readonly", m.get("default_perm"))
check("the icon is one the dashboard ships",
      '"' + m.get("icon", "") + '"' in (ROOT / "dashboard" / "icons.manifest.json").read_text(encoding="utf-8"), m.get("icon"))
# The connect dialog shows the wizard steps INSTEAD of the guide when there are steps, plus the risk box: what the owner
# must know has to sit there, not only in the guide.
steps = " ".join(s.get("text", "") for s in auth.get("steps") or [])
check("a wizard step says billing has to be on", "Billing" in steps)
check("a wizard step links straight to the API to enable",
      any("apis/library/mapstools.googleapis.com" in s.get("link", "") for s in auth.get("steps") or []))
check("a wizard step warns that a restricted key must include the API", "API restrictions" in steps and "từ chối" in steps)
check("a wizard step carries the gcloud fallback", "gcloud beta services mcp enable mapstools.googleapis.com" in steps)
check("the risk box (always shown) mentions cost and Experimental",
      "phí" in m.get("risk", "") and "Experimental" in m.get("risk", ""), m.get("risk"))

con = mcp_catalog.get("google-maps")
check("mcp_catalog loads the card", bool(con))
check("headers are built from the key", mcp_catalog.build_headers(con, {"api_key": "AIzaTEST"}) == {"X-Goog-Api-Key": "AIzaTEST"},
      mcp_catalog.build_headers(con, {"api_key": "AIzaTEST"}))

# ---- 2. every tool Google serves is classified on purpose
listed = set((con.get("tool_meta") or {}).get("read") or [])
check("tool_meta lists exactly the tools read live", listed == set(LIVE), sorted(listed ^ set(LIVE)))
for name, info in LIVE.items():
    check(f"{name}: Google marks it read-only, and it is read", info["read_only"] and mcp_catalog.classify(con, name) == "read",
          mcp_catalog.classify(con, name))
    check(f"{name} runs at Read only", mcp_catalog.allowed(con, "readonly", "full", name)[0])
check("CANARY: a tool with a write name is not read, so Read only blocks it",
      mcp_catalog.classify(con, "delete_place") != "read" and not mcp_catalog.allowed(con, "readonly", "full", "delete_place")[0])

val = con.get("validate") or {}
check("validate calls a read tool the server has", val.get("tool") in LIVE and mcp_catalog.classify(con, val.get("tool", "")) == "read",
      val.get("tool"))
need = (LIVE.get(val.get("tool")) or {}).get("required") or ["?"]
check("validate sends every required argument", all(k in (val.get("args") or {}) for k in need), need)
check("each query has the text resolve_names requires",
      all(isinstance(q, dict) and str(q.get("text", "")).strip() for q in (val.get("args") or {}).get("queries") or [None]))

# ---- 3. the real chain against a stand-in of the server
GOOD, BAD = "AIzaGOOD", "AIzaBAD"
seen = []           # (JSON-RPC method or tool name, key header)
billing = {"on": True}   # the project side the owner fixes without touching the key


def server(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content or b"{}")
    method, key = body.get("method"), request.headers.get("x-goog-api-key", "")
    if method == "initialize":
        return httpx.Response(200, json={"id": body["id"], "jsonrpc": "2.0", "result": {
            "capabilities": {"tools": {"listChanged": False}}, "protocolVersion": "2025-06-18",
            "serverInfo": {"name": "StatelessServer", "version": "x"}}})
    if "id" not in body:                       # notifications/initialized
        return httpx.Response(202)
    if method == "tools/list":
        seen.append(("tools/list", key))
        return httpx.Response(200, json={"id": body["id"], "jsonrpc": "2.0", "result": {"tools": [
            {"name": n, "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}} for n in LIVE]}})
    if method == "tools/call":
        tool = (body.get("params") or {}).get("name")
        seen.append((tool, key))
        if tool not in LIVE:
            return httpx.Response(200, json={"id": body["id"], "jsonrpc": "2.0", "error": {
                "code": -32602, "message": "Tools Call name is not found in the list of tools"}})
        if key != GOOD or not billing["on"]:
            return httpx.Response(400, json={"id": body["id"], "jsonrpc": "2.0", "result": {"content": [
                {"text": "API key not valid. Please pass a valid API key.", "type": "text"}], "isError": True}})
        return httpx.Response(200, json={"id": body["id"], "jsonrpc": "2.0", "result": {"content": [
            {"type": "text", "text": '{"results": [{"entity": {"displayName": "Hoan Kiem Lake"}}]}'}]}})
    return httpx.Response(400)


_real_init = mcp_client.McpHttpSession.__init__


def _init(self, url, headers=None):
    _real_init(self, url, headers)
    check("every session goes to the Maps address", url == URL, url)
    self._client = httpx.AsyncClient(transport=httpx.MockTransport(server), timeout=10)


mcp_client.McpHttpSession.__init__ = _init

client = TestClient(main.app, base_url="http://127.0.0.1:8080")
H = {"origin": "http://127.0.0.1:8080"}
good, _ = mcp_store.add_connection("google-maps", {"label": "good", "fields": {"api_key": GOOD}})
bad, _ = mcp_store.add_connection("google-maps", {"label": "bad", "fields": {"api_key": BAD}})
check("two connections are added from keys", bool(good and bad))


def post(path, cid):
    return client.post(path, json={"id": cid}, headers=H).json()


def light(cid):
    return connect_health.snapshot().get(cid) or {}


r = post("/connect/test", good)
check("a good key: Test is green", r.get("ok") is True, r)
check("a good key: all six tools are counted", r.get("tools") == 6, r.get("tools"))
check("the key header went out on tools/list AND on the call",
      ("tools/list", GOOD) in seen and (val["tool"], GOOD) in seen, seen)
check("a good key: the light is green", light(good).get("ok") is True, light(good))

r = post("/connect/test", bad)
check("a wrong key: Test is red although tools/list answered", r.get("ok") is False and ("tools/list", BAD) in seen, r)
check("a wrong key: the message names the key problem, not raw JSON",
      "API key" in r.get("error", "") and '{"id"' not in r.get("error", "") and "jsonrpc" not in r.get("error", ""),
      r.get("error"))
check("a wrong key: the message says where to fix it (Credentials page)", "Credentials" in r.get("error", ""), r.get("error"))


class _Resp:
    text = ""

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


summary = mcp_client.McpHttpSession._tom_tat_loi(_Resp({"id": 1, "jsonrpc": "2.0", "result": {"isError": True, "content": [
    {"type": "text", "text": "API key not valid. Please pass a valid API key."}]}}))
check("an HTTP error carrying a tool result is summed up by its sentence", summary == "API key not valid. Please pass a valid API key.",
      summary)
check("a JSON-RPC error still wins", mcp_client.McpHttpSession._tom_tat_loi(_Resp({"error": {"message": "boom"}})) == "boom")
check("a wrong key: the light turns red with it (Test no longer repaints it green)",
      light(bad).get("ok") is False and light(bad).get("kind") == "auth", light(bad))
check("the light's message is the same diagnosis", light(bad).get("message") == r.get("error"), light(bad))
check("the light carries no internal key signature", "key_failed" not in light(bad))

rec = asyncio.run(connect_health.check_by_id(bad))
check("the 10-minute ping keeps a turned-down key red", rec.get("ok") is False, rec)
connect_health.forget(bad)
rec = asyncio.run(connect_health.check_by_id(bad))
check("CANARY: without the real call, the ping alone is green on the wrong key", rec.get("ok") is True, rec)

# Save and check after a key change (the account menu's Reconnect / change key dialog).
r = post("/connect/health/check", bad)
check("Save and check with a wrong key: red, with the reason", r.get("ok") is False and "API key" in r.get("message", ""), r)
mcp_store.update_connection(bad, {"fields": {"api_key": GOOD}})
n_calls = sum(1 for s in seen if s[0] == val["tool"])
r = post("/connect/health/check", bad)
check("Save and check with the fixed key: green", r.get("ok") is True, r)
check("it made the real call with the new key", sum(1 for s in seen if s[0] == val["tool"]) == n_calls + 1, seen[-3:])
check("the light is green again", light(bad).get("ok") is True, light(bad))

# Same key, the fault was on the project side (billing off, API not enabled): once the owner fixes it there, Test turns
# the light green again. The key is unchanged, so only Test's pass can clear the red the sweep is told to keep.
billing["on"] = False
r = post("/connect/test", good)
check("same key, project side broken: Test is red", r.get("ok") is False and light(good).get("ok") is False, r)
check("and the sweep keeps it red", asyncio.run(connect_health.check_by_id(good)).get("ok") is False)
billing["on"] = True
r = post("/connect/test", good)
check("project side fixed, same key: Test is green", r.get("ok") is True, r)
check("and the light is green again", light(good).get("ok") is True, light(good))
check("and stays green on the next sweep", asyncio.run(connect_health.check_by_id(good)).get("ok") is True)

# The server renames the tool the card checks with: a good key must still connect, not be blamed.
saved = con["validate"]["tool"]
con["validate"]["tool"] = "resolve_names_renamed"
try:
    before = len(seen)
    r = post("/connect/test", good)
finally:
    con["validate"]["tool"] = saved
check("a renamed check tool does not block a good key", r.get("ok") is True, r)
check("and the missing tool is not called", not any(s[0] == "resolve_names_renamed" for s in seen[before:]), seen[before:])

mcp_client.McpHttpSession.__init__ = _real_init

# ---- 4. English
tok = localefmt.dat_ngon_ngu_yeu_cau("en")
try:
    pub = {c["id"]: c for c in mcp_catalog.public_catalog()}.get("google-maps") or {}
finally:
    localefmt.bo_ngon_ngu_yeu_cau(tok)
check("English: the description is translated", pub.get("description", "").startswith("Google Maps right in chat"),
      pub.get("description", "")[:60])
check("English: the risk box is translated", pub.get("risk", "").startswith("Every Maps tool"), pub.get("risk", "")[:60])
check("English: the field placeholder is translated", (pub.get("fields") or [{}])[0].get("placeholder") == "e.g. AIzaSy...")
check("English: every wizard step is translated", len(pub.get("steps") or []) == len(auth.get("steps") or [])
      and all(s.get("text") and s.get("link_label") and "gcloud" not in s.get("link_label", "") for s in pub.get("steps") or [])
      and "gcloud beta services mcp enable" in " ".join(s.get("text", "") for s in pub.get("steps") or []))

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nOK - test_google_maps_connector: all passed")
