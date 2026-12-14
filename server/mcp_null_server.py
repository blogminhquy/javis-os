"""An MCP server with no tools (stdio, one JSON-RPC message per line).

Issue #2314: a customer bot's turn on Antigravity CLI (agy_acp.py) passes this server under the name of every MCP
server in agy's shared HOME config. A server passed on the session is the one agy uses when HOME names the same one
(measured for "javis" on agy 1.5.15), so the owner's own servers answer with an empty tool list in that turn. A
Read-only bot also gets it as its "javis": that level has no tools at all.

Standard library only, so it starts with `python -I` and imports nothing of Javis.
"""
from __future__ import annotations

import json
import sys

PROTOCOL = "2025-06-18"


def answer(msg: dict):
    """The reply to one message, None for a notification."""
    if not isinstance(msg, dict) or "id" not in msg:
        return None
    method = msg.get("method")
    rid = msg.get("id")
    if method == "initialize":
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": str(params.get("protocolVersion") or PROTOCOL),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "javis-none", "version": "1"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": []}}
    if method in ("resources/list", "prompts/list", "resources/templates/list"):
        key = {"resources/list": "resources", "prompts/list": "prompts",
               "resources/templates/list": "resourceTemplates"}[method]
        return {"jsonrpc": "2.0", "id": rid, "result": {key: []}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method == "tools/call":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "isError": True, "content": [{"type": "text", "text": "No tools here."}]}}
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        out = [answer(m) for m in msg] if isinstance(msg, list) else [answer(msg)]
        out = [o for o in out if o is not None]
        if not out:
            continue
        sys.stdout.write(json.dumps(out if isinstance(msg, list) else out[0]) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
