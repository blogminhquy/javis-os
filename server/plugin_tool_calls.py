"""plugin_tool_calls.py - `ctx.call_tool(name, args)`: a plugin calls another tool Javis lists (#2103).

A plugin tool or webhook event handler may call any tool the hub lists (Javis's own tools, a connection's tools,
another enabled plugin's tools) by its name, through the same guarded route an AI's call takes: the permission guard,
the connection's own limit, the rate limit, the audit and the plugin hooks. A name the hub does not list is refused;
nothing is looked up anywhere else.

The level of such a call is the run's own: the weaker of the level the plugin is running at (the session's mode, or
the webhook's level) and the level the running tool or handler declared (`min_mode`, or the op's level). A plugin that
declared `readonly` cannot send a message through another tool, whatever session runs it, and a nested call never
rises above the call around it. Outside a tool or handler call (an HTTP route, a thread the plugin started itself)
the level is read-only.

In a gated Team step (team_gate.py) a nested call keeps the step's `gated` hub level, so an outside action waits for
the owner's approval of that exact call as the step's own calls do; a plugin that declared less than `full` only reads
there. The plugin reads the tool's real result: never the shortened view or the DELIVERY line made for a model, and a
nested send is not counted as the bot turn's own send (send_receipt).
"""
from __future__ import annotations

import asyncio
import contextvars
import re
from typing import Any, Optional

DEPTH_MAX = 3                      # a tool that calls a tool that calls a tool; a loop stops here
TIMEOUT_S = 150.0
_RANK = {"readonly": 0, "safe": 1, "full": 2}
_HUB_MODE = {"readonly": "suggest", "safe": "auto", "full": "full"}
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
_META = ("javis_run_tool", "javis_search_tools")
# Turns run by Javis itself, not by a person writing to a bot: their plugin calls see the owner's tools.
_INTERNAL_TURNS = ("background", "loop", "team", "scout")

_RUN: contextvars.ContextVar = contextvars.ContextVar("javis_plugin_run", default=None)


def _weaker(a: str, b: str) -> str:
    return a if _RANK.get(a, 0) <= _RANK.get(b, 0) else b


def bind(mode: str, declared: str) -> contextvars.Token:
    """Mark the code that runs next as a plugin call at `mode` (a hub mode or a webhook level) that declared
    `declared` (readonly, safe or full). Hand the token back to `reset`."""
    import mcp_catalog
    import team_gate
    ceiling = declared if declared in _RANK else "readonly"
    perm = _weaker(mcp_catalog.effective_perm("full", mode), ceiling)
    gated = str(mode or "").strip().lower() == team_gate.HUB_MODE
    outer = _RUN.get()
    if outer:
        perm = _weaker(perm, outer["perm"])
        ceiling = _weaker(ceiling, outer.get("ceiling") or "readonly")
        gated = gated or bool(outer.get("gated"))
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    return _RUN.set({"perm": perm, "ceiling": ceiling, "gated": gated,
                     "depth": int((outer or {}).get("depth") or 0) + 1, "loop": loop})


def _hub_mode(run: dict) -> str:
    """The hub level of a nested call. A gated Team step stays gated (its approval gate decides each outside action);
    `auto` there would let a write through that the step itself may make only with the owner's approval."""
    if run.get("gated"):
        import team_gate
        return team_gate.HUB_MODE if run.get("ceiling") == "full" else _HUB_MODE["readonly"]
    return _HUB_MODE[run["perm"]]


def reset(token: contextvars.Token) -> None:
    _RUN.reset(token)


def _for_bot() -> bool:
    """A person other than the owner is steering this turn (a customer bot): owner-only tools stay out of reach."""
    import turn_context
    turn = turn_context.current()
    return bool(turn) and not turn.get("la_chu") and turn.get("kenh") not in _INTERNAL_TURNS


async def call(name: Any, args: Any, vault_root: Optional[str], run: Optional[dict] = None,
               for_bot: Optional[bool] = None) -> str:
    """The tool's answer (text), or "ERROR: ..." when it is refused or breaks."""
    run = run or _RUN.get() or {"perm": "readonly", "depth": 0}
    name = str(name or "")
    if not _NAME_RE.match(name) or name in _META:
        return f"ERROR: call_tool needs the name of a tool Javis lists, not {name!r}"
    if args is not None and not isinstance(args, dict):
        return "ERROR: call_tool arguments must be a dict"
    if int(run.get("depth") or 0) >= DEPTH_MAX:
        return f"ERROR: call_tool is nested more than {DEPTH_MAX} deep: stopped"
    import mcp_client
    import mcp_hub
    import tool_result_shaper
    mode = _hub_mode(run)
    _, route = await mcp_hub.discover_all(mode, vault_root=vault_root, include_plugins=True,
                                          tool_allowlist=("*",), for_bot=_for_bot() if for_bot is None else for_bot)
    if name not in route:
        return f"ERROR: no tool '{name}' is available at this permission level ({mode})"
    with tool_result_shaper.internal_results():
        return str(await mcp_client.call_route(route, name, dict(args or {})))


def call_sync(name: Any, args: Any, vault_root: Optional[str], timeout: float = TIMEOUT_S) -> str:
    """call() for a plain (sync) handler that runs in a worker thread, such as a webhook event handler."""
    run = _RUN.get()
    loop = (run or {}).get("loop")
    if loop is None or loop.is_closed():
        return "ERROR: call_tool_sync works only inside a plugin tool or handler call"
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        return "ERROR: this handler runs on the server's event loop: make it async and use await ctx.call_tool(...)"
    fut = asyncio.run_coroutine_threadsafe(call(name, args, vault_root, run, _for_bot()), loop)
    try:
        return fut.result(timeout)
    except Exception as e:
        fut.cancel()
        return f"ERROR: call_tool did not finish: {type(e).__name__}"
