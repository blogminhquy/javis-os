"""A chat of another account, asked for through the owner's own chat pages (2026-12-31).

The owner's lists, counts and search hold the owner's chats only (sessions.OWNERS_CHAT_SQL). An id can still arrive from
somewhere else: a tab or a copy kept from before that rule, a link, the card of a job an account queued. Opened there,
the chat looked like the owner's own: the next message typed into it ran an owner's turn on another person's words, and
nobody was told it had been read.

So every way in asks here first: the routes under /sessions/{id} (one place, main._auth_guard, so a route added later is
covered too), the owner's chat socket, a live voice call and the share link of a chat. The answer is a 404 with the code
`other_account` and whose chat it is, and the page then points to the viewer (GET /view-as), which is read-only, logged
and told to the person. An account's own chats go through /me/sessions and never pass here.
"""
from __future__ import annotations

import asyncio
import sys
from typing import Callable, Optional

import access
import accounts
import identity
import localefmt

CODE = "other_account"
_PREFIX = "/sessions/"
_TEMPLATE = "/sessions/{session_id}"


def account_of(store, session_id) -> str:
    """The account a chat belongs to when it is not the owner's, "" for the owner's chats and for ids with no chat.
    This keeps two people's chats apart on the owner's own machine, it does not guard a secret from the owner: a store
    that cannot answer says "", so a database hiccup never closes the owner's own chat."""
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    try:
        uid = store.session_user(sid)
    except Exception as e:  # noqa: BLE001
        print(f"[chat owner] {type(e).__name__}: {e}", file=sys.stderr)
        return ""
    return "" if uid == identity.OWNER_ID else uid


def _name(user_id: str) -> str:
    """The name of an account that exists, "" for a removed one (its chats keep an id nobody can have)."""
    try:
        row = accounts.get(user_id)
        return str(row.get("name") or user_id) if row else ""
    except Exception:  # noqa: BLE001
        return ""


def refusal(store, session_id) -> Optional[dict]:
    """The answer for a chat that is another account's, None for the owner's own. `error` stays "not found", what these
    routes have always said for a chat they do not have, so a caller that knows nothing of `code` acts as before."""
    uid = account_of(store, session_id)
    if not uid:
        return None
    name = _name(uid)
    if uid.startswith(accounts.VIEW_PREFIX):        # a test chat of somebody viewing as an account (account_view.py)
        return {"ok": False, "error": "not found", "code": CODE, "account": {"id": "", "name": ""},
                "message": localefmt.chu("Đây là đoạn chat thử của người đang xem như nhân viên.",
                                         "This is a test chat of someone viewing as another account.")}
    text = (localefmt.chu(f"Đây là cuộc trò chuyện của {name}, bạn không nhắn vào được.",
                          f"This chat belongs to {name}, you cannot write in it.") if name else
            localefmt.chu("Đây là cuộc trò chuyện của một tài khoản đã xoá.", "This chat belongs to a removed account."))
    return {"ok": False, "error": "not found", "code": CODE, "message": text,
            "account": {"id": uid if name else "", "name": name}}


async def route_refusal(principal, app, method: str, path: str, store: Callable[[], object]) -> Optional[dict]:
    """`refusal` for a request of the owner to /sessions/{id} or anything under it, None for every other request. The
    route that serves the path decides, not its shape: /sessions/search stays the search even when an account's page
    named a chat "search" (the page proposes the ids of its new chats)."""
    if not path.startswith(_PREFIX) or not principal.is_owner:
        return None
    hit = access.match(app, method, path)
    if not hit or not hit[1].startswith(_TEMPLATE):
        return None
    sid = path[len(_PREFIX):].split("/", 1)[0]
    return await asyncio.to_thread(lambda: refusal(store(), sid))
