"""The Claude Code side of "Built-in connections of Claude Code and Codex" on the Apps page (2026-12-14).

    python tests/run.py claude_mcp_list_parse      (no network, no Claude CLI)

`claude_cli.mcp_native_list` read only lines of `claude mcp list` that held "http(s)://". A server Claude Code starts
as a local command (stdio), as most servers of Claude Code plugins are, prints its command there instead, so it never
reached the Apps page nor the list the MCP hub tells the model about. The lines below were copied from a real
`claude mcp list` (Claude Code 2.1), plus the tricky shapes: names with ":" and spaces, " - " inside a command or an
error, the Windows console's "√", a row with no target at all.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import sys

from claude_cli import parse_mcp_list  # noqa: E402

fails = []


def check(name, cond, info=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or info is None else f"  ({info!r})"))
    if not cond:
        fails.append(name)


OUT = """Checking MCP server health…

plugin:small-business:gmail: https://gmailmcp.googleapis.com/mcp/v1 (HTTP) - √ Connected
plugin:gitlab:gitlab: https://gitlab.com/api/v4/mcp (HTTP) - ! Needs authentication
plugin:canva:canva: https://mcp.canva.com/mcp (HTTP) - × Failed to connect: proxy said a - b
plugin:design:google calendar:  (HTTP) - - Not configured
teststdio: node -e process.stdin.resume() - × Failed to connect
plugin:tools:files: npx -y @modelcontextprotocol/server-filesystem /a - b - ✓ Connected
testsse: https://example.invalid/sse (SSE) - ✓ Connected
claude.ai Google Drive: https://drivemcp.googleapis.com/mcp/v1 - ✓ Connected
"""

rows = {r["name"]: r for r in parse_mcp_list(OUT)}

check("the health line on top is not a server", not any(n.startswith("Checking") for n in rows), list(rows))
check("every server line is read", len(rows) == 8, list(rows))

r = rows.get("plugin:tools:files") or {}
check("a plugin server started as a command (stdio) is listed", bool(r), list(rows))
check("with its command, a ' - ' inside it kept", r.get("command") == "npx -y @modelcontextprotocol/server-filesystem /a - b", r)
check("no URL for it", r.get("url") == "", r)
check("and it counts as connected", r.get("connected") is True, r)

r = rows.get("teststdio") or {}
check("a stdio server that fails is listed too, not connected", r.get("command") == "node -e process.stdin.resume()"
      and r.get("connected") is False and r.get("status") == "Failed to connect", r)

r = rows.get("plugin:small-business:gmail") or {}
check("a remote server keeps its URL without the transport tag",
      r.get("url") == "https://gmailmcp.googleapis.com/mcp/v1" and r.get("command") == "", r)
check("the Windows console mark still reads as connected", r.get("connected") is True and r.get("status") == "Connected", r)

check("an SSE server is read", (rows.get("testsse") or {}).get("url") == "https://example.invalid/sse")
check("a claude.ai connector keeps its name with spaces",
      (rows.get("claude.ai Google Drive") or {}).get("connected") is True)

r = rows.get("plugin:gitlab:gitlab") or {}
check("needs sign-in: not connected, status without the mark",
      r.get("connected") is False and r.get("status") == "Needs authentication", r)

r = rows.get("plugin:canva:canva") or {}
check("an error holding ' - ' stays whole", r.get("status") == "Failed to connect: proxy said a - b", r)
check("'Failed to connect' is not read as connected", r.get("connected") is False)

r = rows.get("plugin:design:google calendar") or {}
check("a name with a space and no target is read, with no URL or command",
      r.get("url") == "" and r.get("command") == "" and r.get("status") == "Not configured", r)

check("empty output gives an empty list", parse_mcp_list("") == [] and parse_mcp_list(None) == [])

print(("FAILED: " + str(len(fails))) if fails else "all ok")
sys.exit(1 if fails else 0)
