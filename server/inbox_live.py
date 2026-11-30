"""Live inbox: tell the open dashboard pages which customer chats changed, as soon as they change.

Owner, 2026-11-30: the inbox page used to reload its whole list and the open chat every 5 seconds, changed or not. The
conversation store now keeps a change log written by SQLite triggers (`conversations.changes_since`), so every channel
and every writer is covered without any of them having to remember. This loop reads that log about once a second, a
local read that costs next to nothing, and sends `{"type": "conversations_changed", "ids": [...], "all": bool}` over
the dashboard socket. The page reloads only then, plus a slow safety refresh for state that changes with time alone.

The loop reads nothing while no page is connected: it only moves its mark forward, so a page that connects later starts
from its own full load instead of a burst of stale events.
"""
from __future__ import annotations

import asyncio
import sys
from typing import Awaitable, Callable

import conversations

TICK_S = 1.0          # how often the change log is read
MAX_IDS = 200         # more changed chats than this in one tick: the event says "reload everything" instead
EVENT = "conversations_changed"


def _nudge_chat(bot_id: str, chat_id: str) -> None:
    """Hook for state kept outside the store (the bot's reply decisions): mark that chat changed."""
    if bot_id and chat_id:
        conversations.touch_chat(bot_id, chat_id)


def install_hooks() -> None:
    """Connect the stores that live outside the conversation store, so their changes reach the log too."""
    try:
        import chatbot_reply_policy_store as rps
        rps.on_change = _nudge_chat
    except Exception as e:      # noqa: BLE001 - without the hook the page still catches up on its safety refresh
        print(f"[inbox live] reply decision hook not set: {type(e).__name__}: {e}", file=sys.stderr)


async def step(seen: int, publish: Callable[[dict], Awaitable[None]], has_clients: Callable[[], bool]) -> int:
    """One tick: publish what changed after `seen` and return the new mark."""
    if not has_clients():
        return await asyncio.to_thread(conversations.change_rev)
    d = await asyncio.to_thread(conversations.changes_since, seen, MAX_IDS)
    if d["all"] or d["ids"]:
        await publish({"type": EVENT, "ids": d["ids"], "all": bool(d["all"]), "rev": d["rev"]})
    return int(d["rev"])


async def run(publish: Callable[[dict], Awaitable[None]], has_clients: Callable[[], bool],
              tick: float = TICK_S) -> None:
    """The server's loop (started once at start-up). Never ends; a failed tick is logged and the next one tries again."""
    install_hooks()
    try:
        seen = await asyncio.to_thread(conversations.change_rev)
    except Exception as e:      # noqa: BLE001
        print(f"[inbox live] change log not readable: {type(e).__name__}: {e}", file=sys.stderr)
        seen = 0
    while True:
        await asyncio.sleep(tick)
        try:
            seen = await step(seen, publish, has_clients)
        except asyncio.CancelledError:
            raise
        except Exception as e:      # noqa: BLE001
            print(f"[inbox live] tick failed: {type(e).__name__}: {e}", file=sys.stderr)
