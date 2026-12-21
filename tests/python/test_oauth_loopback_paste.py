"""A sign-in server that refuses Javis's public callback still signs in through the loopback one (#2289).

    python tests/run.py oauth_loopback_paste      (no network)

Field report 12/12/2026, Javis on a VPS: the Webcake Landing web sign-in (a third-party MCP server) answered DCR with
invalid_redirect_uri for https://<domain>/connect/oauth/callback: "redirect_uris must be a known MCP client callback
(claude.ai, chatgpt.com, gemini.google.com, ...) or an http loopback URI". Javis then told the owner that Meta Ads was
rolling out its beta, for a Webcake card. Checks:
  1. a refused public callback is registered again as http://127.0.0.1:<port>, and the sign-in asks for a paste;
  2. the next try reuses that client and its loopback callback, without registering again;
  3. the pasted address of the page that did not load finishes the sign-in with the same callback and PKCE;
  4. a pasted address is only accepted for a pending loopback sign-in, and a bare or broken one is turned down;
  5. a server that refuses the loopback too, or turns DCR off, is reported for what it is: no Meta wording outside
     Meta, and the other card of the same service (the JWT one) is named;
  6. CANARY: a server that accepts the public callback signs in as before, with no paste step.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import re
import sys
import tempfile
import urllib.parse
from unittest.mock import patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-oauth-loop-")
os.environ["JAVIS_PORT"] = "7788"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import mcp_catalog  # noqa: E402
import mcp_store  # noqa: E402
import oauth_mcp  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


MCP = "https://mcp.webcake-tool.example/mcp"
PUBLIC = "https://javis.example/connect/oauth/callback"
LOOP = "http://127.0.0.1:7788/connect/oauth/callback"
REFUSED = {"error": "invalid_redirect_uri",
           "error_description": "redirect_uris must be a known MCP client callback (claude.ai, chatgpt.com, "
                                "gemini.google.com, ...) or an http loopback URI"}
MD = {"authorization_endpoint": "https://id.example/authorize", "token_endpoint": "https://id.example/token",
      "registration_endpoint": "https://id.example/register"}


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body, self.headers = status, body, {}

    def json(self):
        return self._body


SENT = []


def server(accept):
    """A fake authorization server. `accept(redirect) -> bool` decides each registration."""
    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, data=None, headers=None, **k):
            SENT.append((url, json, data))
            if url.endswith("/register"):
                uri = (json or {}).get("redirect_uris", [""])[0]
                if accept(uri):
                    return Resp(201, {"client_id": "cid-" + ("loop" if oauth_mcp.is_loopback(uri) else "pub")})
                return Resp(400, REFUSED)
            if url.endswith("/token"):
                return Resp(200, {"access_token": "at", "refresh_token": "rt", "expires_in": 3600})
            return Resp(404)
    return Client


async def no_md(url):
    return dict(MD)


def q_of(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))


def registrations():
    return [j["redirect_uris"][0] for (u, j, d) in SENT if u.endswith("/register")]


check("loopback: localhost, 127.0.0.1 and [::1]", all(oauth_mcp.is_loopback(u) for u in (
    "http://localhost:7777/x", "http://127.0.0.1/x", "http://[::1]:7777/x")))
check("loopback: a public address is not", not oauth_mcp.is_loopback(PUBLIC)
      and not oauth_mcp.is_loopback("http://127.0.0.1.evil.example/x"))
check("the loopback callback uses this server's port", oauth_mcp.loopback_redirect() == LOOP, oauth_mcp.loopback_redirect())
for url in (LOOP + "?code=c1&state=s1", "code=c1&state=s1", "?state=s1&code=c1",
            "  http://127.0.0.1:7788/connect/oauth/callback?state=s1&code=c1&iss=x  "):
    st, code, err, _ = oauth_mcp.parse_return_address(url)
    check(f"parse: {url.strip()[:40]}", st == "s1" and code == "c1" and not err, (st, code, err))
check("parse: a provider error is read", oauth_mcp.parse_return_address(
    LOOP + "?error=access_denied&error_description=no&state=s9")[2:] == ("access_denied", "no"))

real_load = mcp_catalog.load


async def flow():
    short = "http://127.0.0.1:7788/callback"
    sid, err = mcp_store.add_connection("custom", {"label": "Local", "url": MCP + "/short", "auth": "oauth"})
    assert not err, err
    SENT.clear()
    with patch.dict(os.environ, {"JAVIS_MCP_SHORT_CALLBACK_HOSTS": "mcp.webcake-tool.example"}), \
            patch.object(oauth_mcp, "_discover", no_md), \
            patch.object(oauth_mcp.httpx, "AsyncClient", server(lambda uri: uri == short)):
        started = await oauth_mcp.start_auth(sid, LOOP)
        query = q_of(started.get("url", ""))
        assert registrations() == [short] and query["redirect_uri"] == short
        state = query["state"]
        assert oauth_mcp.short_callback_allowed(state, "127.0.0.1", {"host": "127.0.0.1:7788"})
        for ip, headers in [("192.0.2.1", {"host": "127.0.0.1:7788"}), ("127.0.0.1", {"host": "example.test"}),
                            ("127.0.0.1", {"host": "127.0.0.1:7788", "forwarded": "host=example.test"})]:
            assert not oauth_mcp.short_callback_allowed(state, ip, headers)
        assert (await oauth_mcp.handle_callback(state, "code"))["ok"]
        assert not oauth_mcp.short_callback_allowed(state, "127.0.0.1", {"host": "127.0.0.1:7788"})
        token = next(d for u, j, d in SENT if u.endswith("/token"))
        assert token["redirect_uri"] == short and token["code_verifier"] and query["code_challenge"]

    # ---- 1. refused public callback -> loopback
    cid, err = mcp_store.add_connection("custom", {"label": "Webcake", "url": MCP, "auth": "oauth"})
    assert not err, err
    SENT.clear()
    with patch.object(oauth_mcp, "_discover", no_md), \
            patch.object(oauth_mcp.httpx, "AsyncClient", server(oauth_mcp.is_loopback)):
        r = await oauth_mcp.start_auth(cid, PUBLIC)
    q = q_of(r.get("url", ""))
    check("refused public callback: registered again on the loopback address", registrations() == [PUBLIC, LOOP],
          registrations())
    check("the sign-in opens with the loopback client and callback", r.get("ok") and q.get("client_id") == "cid-loop"
          and q.get("redirect_uri") == LOOP, (r, q))
    check("the dialog is told to ask for the pasted address", r.get("paste") is True, r)
    check("the loopback callback is remembered with the client",
          (oauth_mcp._load().get(cid) or {}).get("loopback_redirect") == LOOP)

    # ---- 2. the next try reuses it
    SENT.clear()
    with patch.object(oauth_mcp, "_discover", no_md), \
            patch.object(oauth_mcp.httpx, "AsyncClient", server(oauth_mcp.is_loopback)):
        r2 = await oauth_mcp.start_auth(cid, PUBLIC)
    q2 = q_of(r2.get("url", ""))
    check("next try: no new registration, same client and callback, paste again",
          registrations() == [] and q2.get("client_id") == "cid-loop" and q2.get("redirect_uri") == LOOP
          and r2.get("paste") is True, (registrations(), q2, r2))
    with patch.object(oauth_mcp, "_discover", no_md), \
            patch.object(oauth_mcp.httpx, "AsyncClient", server(oauth_mcp.is_loopback)):
        r3 = await oauth_mcp.start_auth(cid, "http://localhost:7788/connect/oauth/callback")
    check("a browser on the Javis machine itself needs no paste (the callback reaches Javis)",
          r3.get("ok") and not r3.get("paste") and q_of(r3["url"]).get("redirect_uri") == LOOP, r3)
    with patch.object(oauth_mcp, "_discover", no_md), \
            patch.object(oauth_mcp.httpx, "AsyncClient", server(oauth_mcp.is_loopback)):
        r4 = await oauth_mcp.start_auth(cid, "http://localhost:8080/connect/oauth/callback")
    check("a dashboard tunnelled to another local port still gets the paste box (nothing answers on 7788 there)",
          r4.get("ok") and r4.get("paste") is True and q_of(r4["url"]).get("redirect_uri") == LOOP, r4)

    # ---- 3/4. the pasted address finishes it
    check("a pending loopback sign-in awaits a paste", oauth_mcp.awaits_paste(q2["state"]))
    check("an unknown state does not", not oauth_mcp.awaits_paste("nope"))
    SENT.clear()
    with patch.object(oauth_mcp.httpx, "AsyncClient", server(oauth_mcp.is_loopback)):
        st, code, _, _ = oauth_mcp.parse_return_address(LOOP + "?code=the-code&state=" + q2["state"])
        cb = await oauth_mcp.handle_callback(st, code)
    tok = [d for (u, j, d) in SENT if u.endswith("/token")]
    check("the pasted code is exchanged", cb.get("ok") and oauth_mcp.status(cid).get("connected"), cb)
    check("the exchange names the same loopback callback and the PKCE verifier",
          tok and tok[0].get("redirect_uri") == LOOP and tok[0].get("code") == "the-code" and tok[0].get("code_verifier"),
          tok)
    check("a finished sign-in no longer awaits a paste", not oauth_mcp.awaits_paste(q2["state"]))

    # ---- 5. refused even on the loopback / DCR off
    mcp_catalog.load = lambda: {
        "webcake-landing-web": {"id": "webcake-landing-web", "name": "Webcake Landing (web)", "group": "webcake",
                                "auth": {"type": "oauth"}},
        "webcake-landing": {"id": "webcake-landing", "name": "Webcake Landing", "group": "webcake",
                            "auth": {"type": "apikey"}},
        "other": {"id": "other", "name": "Other", "group": "x", "auth": {"type": "apikey"}}}
    try:
        conn = {"connector_id": "webcake-landing-web",
                "connector": {"id": "webcake-landing-web", "group": "webcake", "auth": {"type": "oauth"}}}
        msg = oauth_mcp._sign_in_refused(conn, PUBLIC, True, REFUSED["error_description"])
        check("refused callback: says the address is refused, not that DCR is off",
              "địa chỉ quay về" in msg or "return address" in msg, msg)
        check("refused callback: no Meta Ads wording for Webcake", "Meta" not in msg, msg)
        check("refused callback: names the JWT card of the same service", "Webcake Landing" in msg
              and "(web)" not in msg and "Other" not in msg, msg)
        check("refused callback: keeps the server's own words", REFUSED["error_description"] in msg, msg)
        off = oauth_mcp._sign_in_refused({"connector_id": "custom", "connector": {}}, PUBLIC, False, "")
        check("DCR off: no Meta wording for another connector", "Meta" not in off and "DCR" in off, off)
        meta = oauth_mcp._sign_in_refused({"connector_id": "meta-ads", "connector": {}}, PUBLIC, False, "")
        check("DCR off on Meta Ads: the beta note stays", "Meta Ads" in meta, meta)
        for text in (msg, off, meta):
            check("no em dash or en dash", "\u2014" not in text and "\u2013" not in text, text)
    finally:
        mcp_catalog.load = real_load

    cid4, _ = mcp_store.add_connection("custom", {"label": "Strict", "url": MCP, "auth": "oauth"})
    SENT.clear()
    with patch.object(oauth_mcp, "_discover", no_md), \
            patch.object(oauth_mcp.httpx, "AsyncClient", server(lambda u: False)):
        r4 = await oauth_mcp.start_auth(cid4, PUBLIC)
    check("refused on both addresses: an honest error, no sign-in page",
          r4.get("ok") is False and not r4.get("url") and registrations() == [PUBLIC, LOOP], (r4, registrations()))
    check("refused on both: no client is remembered", not (oauth_mcp._load().get(cid4) or {}).get("client_id"))

    # ---- 6. CANARY
    cid5, _ = mcp_store.add_connection("custom", {"label": "Open", "url": MCP, "auth": "oauth"})
    SENT.clear()
    with patch.object(oauth_mcp, "_discover", no_md), \
            patch.object(oauth_mcp.httpx, "AsyncClient", server(lambda u: True)):
        r5 = await oauth_mcp.start_auth(cid5, PUBLIC)
    check("CANARY: an accepted public callback signs in as before, no paste",
          r5.get("ok") and not r5.get("paste") and q_of(r5["url"]).get("redirect_uri") == PUBLIC
          and registrations() == [PUBLIC], (r5, registrations()))

asyncio.run(flow())

# ---- the endpoint and the dialog
src = open(os.path.join(SERVER, "main.py"), encoding="utf-8").read()
ep = src[src.index('@app.post("/connect/oauth/paste")'):]
ep = ep[:ep.index("\n\n\n")]
check("the paste endpoint only accepts a pending loopback sign-in", "oauth_mcp.awaits_paste(state)" in ep)
check("the paste endpoint shares the callback's follow-up", "await _finish_oauth(state, code, error, desc)" in ep)
check("the paste endpoint is not open without a password (not in the public list)",
      '"/connect/oauth/paste"' not in src[:src.index("@app.")])
# 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
js = open(os.path.join(ROOT, "dashboard", "console-apps.js"), encoding="utf-8").read()
calls = js.count("openOauthPaste(el, r)") - js.count("function openOauthPaste(el, r)")
check("every dashboard sign-in start offers the paste box", js.count('postJson("/connect/oauth/start"') == calls,
      (js.count('postJson("/connect/oauth/start"'), calls))
box = open(os.path.join(ROOT, "dashboard", "oauth-paste.js"), encoding="utf-8").read()
html = open(os.path.join(ROOT, "dashboard", "index.html"), encoding="utf-8").read()
lazy = json.loads(re.search(r'<script id="javis-lazy" type="application/json">(.*?)</script>', html, re.S).group(1))
check("the paste box loads on demand (lazy group oauthpaste), not at start-up",
      any(u.startswith("/static/oauth-paste.js?v=") for u in lazy.get("oauthpaste", []))
      and "oauth-paste.js" not in re.sub(r'<script id="javis-lazy".*?</script>', "", html, flags=re.S)
      and 'window.JavisNapCham.goi("oauthpaste", () => window.JavisOauthPaste.open(' in js)
check("the paste box posts the pasted address and keeps the long explanation behind (i)",
      'post("/connect/oauth/paste", { url: url })' in box
      and 'window.JavisInfo.pair(esc(tw("cs.cn_paste_why"))' in box)
for lang in ("vi", "en"):
    d = json.load(open(os.path.join(ROOT, "dashboard", "i18n", lang + ".json"), encoding="utf-8"))
    keys = set(re.findall(r'tw\("(cs\.cn_paste_\w+)"\)', box))
    check(f"every paste box string exists in {lang}.json", keys and all(d.get(k) for k in keys),
          sorted(k for k in keys if not d.get(k)))

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    sys.exit(1)
print("all ok")
