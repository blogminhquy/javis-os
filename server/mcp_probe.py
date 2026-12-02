"""Probe an MCP URL before it is saved: does it open freely, want an OAuth sign-in, or want an API key?

One function for both ways a connection is added, the "Add MCP" form (`/mcp/probe`) and `javis_add_mcp` in chat, so the
two always reach the same verdict. Other platforms ask for a URL and sort out the sign-in themselves; Javis used to save
first, then show a red "saved but could not connect" line, and only then offer the sign-in button.

Verdicts (`kind`):
  open     the server answered `initialize`: save it and it works.
  oauth    401/403 and the server publishes OAuth metadata: open the sign-in page.
  key      401/403 with no OAuth: ask for one API key, sent as `Authorization: Bearer <key>`.
  unknown  anything else (an SSE endpoint that refuses POST, a 404, a timeout): save and test the old way.
"""
from __future__ import annotations

import json
import urllib.parse

import httpx

import localefmt
import oauth_mcp

_TIMEOUT = 15
_INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "javis-os", "version": "1.0"}}}
_HOST_PREFIXES = ("www.", "mcp.", "api.")


def bearer_value(key) -> str:
    """`Bearer <key>` whether the owner pasted the bare key or the whole `Bearer xxx`. "" for an empty key."""
    k = str(key or "").strip()
    if k.lower().startswith("bearer "):
        k = k[7:].strip()
    return "Bearer " + k if k else ""


def name_from_url(url) -> str:
    """A readable default name from the host: `https://mcp.context7.com/mcp` gives `context7.com`."""
    try:
        host = (urllib.parse.urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""
    for p in _HOST_PREFIXES:
        if host.startswith(p) and host.count(".") > 1:
            host = host[len(p):]
            break
    return host


def _server_name(resp) -> str:
    """serverInfo.title or .name from an `initialize` answer, plain JSON or one SSE `data:` line."""
    text = resp.text or ""
    bodies = [text]
    if "text/event-stream" in (resp.headers.get("content-type") or ""):
        bodies = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
    for b in bodies:
        try:
            info = ((json.loads(b) or {}).get("result") or {}).get("serverInfo") or {}
        except (ValueError, AttributeError):
            continue
        name = str(info.get("title") or info.get("name") or "").strip()
        if name:
            return name[:80]
    return ""


async def probe_mcp(url, key="") -> dict:
    """{ok, kind, name, status, error}. `ok` False only for a URL that is not http(s). Never raises."""
    url = str(url or "").strip()
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return {"ok": False, "kind": "unknown", "name": "", "status": 0,
                "error": localefmt.chu("Link MCP phải bắt đầu bằng http:// hoặc https://",
                                       "An MCP link must start with http:// or https://")}
    out = {"ok": True, "kind": "unknown", "name": name_from_url(url), "status": 0, "error": ""}
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if bearer_value(key):
        headers["Authorization"] = bearer_value(key)
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as client:
            r = await client.post(url, json=_INIT, headers=headers)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
        return out
    out["status"] = r.status_code
    if 200 <= r.status_code < 300:
        out["kind"] = "open"
        out["name"] = _server_name(r) or out["name"]
        return out
    if r.status_code not in (401, 403):
        out["error"] = f"HTTP {r.status_code}"
        return out
    if key:
        # A key was given and the server still refuses it: say so, do not send the owner to a sign-in page.
        out["kind"] = "key"
        out["error"] = localefmt.chu("Máy chủ từ chối API key này.", "The server refused this API key.")
        return out
    out["kind"] = "oauth" if await oauth_mcp.offers_sign_in(url) else "key"
    return out
