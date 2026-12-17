"""Did `claude` really connect the Javis tools this turn handed it? (2026-12-17)

A partner chat on Claude Code answered that it had no Javis tools at all: ToolSearch found nothing under
`mcp__javis__` (the hub) nor `mcp__javis-plugins__` (the in-process plugin server, where Zalo's tools live), while the
hub answered `tools/list` at once, a new chat had every tool and background jobs sent Zalo fine. Nobody could tell
which side failed, because `claude` reports per MCP server whether it connected, in its `init` message
(`mcp_servers: [{name, status}]`), and Javis never read it.

Measured on Claude Code 2.1.351 with claude-agent-sdk 0.2.172:
- `init` comes on every turn, warm process included, and lists every server Javis passed with its status; a refused
  hub shows as `{"name": "javis", "status": "failed"}`. A server Javis did not pass is absent, so only a Javis server
  LISTED with a status other than connected/pending is a problem; an absent one is a turn started without it on purpose.
- A resumed session loads the MCP servers of the current start-up: resume does not freeze an older tool list.
- A hub that failed and came back is connected again on the next turn of the same process.
- A deny rule (`disallowed_tools`) does NOT remove the server's tools from `init`, so this cannot see that case.
The root cause of the report above is not found yet; this makes the next occurrence leave evidence.

What this does, on every Claude turn (cold `ClaudeSDK.query` and warm `claude_warm`, both read `map_message`):
- logs one `[claude mcp]` line with the statuses;
- adds a `mcp_missing` event; the owner's web chat shows it as a system line, every other caller ignores the type;
- `claude_warm` does not keep such a process for the next turn. Claude Code retries a failed HTTP server by itself, but
  an in-process server that failed was not measured, and a new process costs one start-up only when something is
  already wrong.

claude_sdk_engine.py is pinned by the native qualification evidence, so this wraps its `map_message` from outside,
like claude_stream_text and claude_thread_full.
"""
from __future__ import annotations

import sys

JAVIS_SERVERS = ("javis", "javis-plugins")
# "pending" is still connecting: ToolSearch waits for it, so it is not reported.
_OK = ("connected", "pending")
EVENT = "mcp_missing"


def problems(init_data) -> list:
    """[(name, status)] of the Javis servers `init` lists with a status other than connected or pending. PURE."""
    out = []
    if not isinstance(init_data, dict):
        return out
    for s in init_data.get("mcp_servers") or []:
        if not isinstance(s, dict):
            continue
        name = str(s.get("name") or "")
        status = str(s.get("status") or "")
        if name in JAVIS_SERVERS and status not in _OK:
            out.append((name, status or "unknown"))
    return out


def notice(found) -> str:
    """The line the owner's chat shows for `problems`. PURE."""
    import localefmt
    vi_server = {"javis": "cổng công cụ Javis (hub)", "javis-plugins": "công cụ plugin (Zalo, ảnh...)"}
    en_server = {"javis": "the Javis tool hub", "javis-plugins": "the plugin tools (Zalo, images...)"}
    vi_status = {"failed": "không nối được", "needs-auth": "cần đăng nhập", "disabled": "đang tắt"}
    en_status = {"failed": "could not connect", "needs-auth": "needs sign-in", "disabled": "is turned off"}
    vi = "; ".join(f"{vi_server.get(n, n)} {vi_status.get(s, s)}" for n, s in found)
    en = "; ".join(f"{en_server.get(n, n)} {en_status.get(s, s)}" for n, s in found)
    return localefmt.chu(
        f"⚠ Lượt này Claude không có công cụ của Javis: {vi}. Nếu câu trả lời nói không có công cụ thì lý do là "
        "đường nối này, không phải thiếu kết nối. Gửi lại tin nhắn, Javis sẽ mở tiến trình Claude mới; vẫn bị thì "
        "gửi dòng [claude mcp] trong log máy chủ cho nhà phát triển.",
        f"⚠ Claude has no Javis tools this turn: {en}. If the answer says there are no tools, this link is why, not a "
        "missing connection. Send the message again and Javis starts a new Claude process; if it keeps happening, send "
        "the [claude mcp] line of the server log to the developer.")


def check(msg) -> list:
    """The `mcp_missing` event for an `init` message that shows a Javis server not connected, else []. Never raises."""
    try:
        if type(msg).__name__ != "SystemMessage" or getattr(msg, "subtype", "") != "init":
            return []
        data = getattr(msg, "data", None) or {}
        found = problems(data)
        if not found:
            return []
        tools = [t for t in (data.get("tools") or [])
                 if str(t).startswith(tuple(f"mcp__{n}__" for n in JAVIS_SERVERS))]
        print(f"[claude mcp] session={data.get('session_id') or '-'} not connected={found} "
              f"javis_tools={len(tools)} claude={data.get('claude_code_version') or '-'}", file=sys.stderr)
        return [{"type": EVENT, "servers": [list(p) for p in found], "content": notice(found)}]
    except Exception as e:  # noqa: BLE001 - a check must never break a turn
        print(f"[claude mcp] check failed: {type(e).__name__}: {e}", file=sys.stderr)
        return []


def install() -> bool:
    """Wrap claude_sdk_engine.map_message. Idempotent across the whole wrapper chain."""
    import claude_sdk_engine as eng
    f = eng.map_message
    while f is not None:
        if getattr(f, "_mcp_check", False):
            return True
        f = getattr(f, "__wrapped__", None)
    inner = eng.map_message

    def map_message(msg):
        out = inner(msg)
        extra = check(msg)
        if not extra:
            return out
        try:
            return list(out[0]) + extra, out[1]
        except Exception:  # noqa: BLE001
            return out
    map_message._mcp_check = True
    map_message.__wrapped__ = inner
    eng.map_message = map_message
    return True
