"""The customer inbox of an account that is not the owner (C6, Javis Business v4, 2026-12-20).

Three narrow member routes, instead of opening the owner's ~50 `/conversations/*` routes to accounts:

- `GET /me/customer-inbox`: the conversations of every channel account the account may see, newest first, paged by
  `offset`, plus those channel accounts with the account's level on each ("view" or "reply"). `q` matches names and
  message text, never a phone number.
- `GET /me/customer-inbox/{conv_id}/messages`: one conversation's messages, paged back by `before`.
- `POST /me/customer-inbox/{conv_id}/reply`: send text into it, on its own channel, at level "reply" only.

What an account may see comes from `account_inbox` (its permission provider, per channel account), asked again on
every request. A conversation it may not see answers 404, as if it did not exist. The owner keeps the Chatbot page and
its own routes: these answer 400 for the owner, like the other `/me/*` routes. A reply never takes the chat over from
its bot and is stored with the account's id (`metadata.by_user`) and name. Nothing here marks a chat read: unread
counts are the owner's.

The live inbox feed (inbox_live.py) stays the owner's (it publishes to the owner's pages only); the member page
polls these routes.
"""
from __future__ import annotations

import json

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

import access
import account_inbox
import conversations
import identity
import localefmt
import member_chat

PAGE = 40
MAX_PAGE = 100
MAX_MESSAGES = 100
MAX_BODY = 32 * 1024
MAX_CURSOR = 2 ** 62

# What a row and a message carry to an account's page: enough to read and answer, nothing of the owner's tools
# (tags, notes, contact details, drafts, the bot's settings).
_PREVIEW = 200


def _member(request: Request):
    """(principal, None) for an open account that is not the owner, else (None, the refusal to return)."""
    who = identity.of(request)
    if who.known and not who.is_owner and access.account_open(who.user_id):
        return who, None
    if who.is_owner:
        return None, JSONResponse({"ok": False, "error": localefmt.chu(
            "Hòm thư khách của chủ máy nằm ở trang Chatbot.",
            "The owner's customer inbox lives on the Chatbot page.")}, status_code=400)
    return None, JSONResponse({"ok": False, "error": member_chat.closed()}, status_code=403)


def _not_found() -> JSONResponse:
    return JSONResponse({"ok": False, "error": localefmt.chu(
        "Không có hội thoại này trong hòm thư của bạn.", "This conversation is not in your inbox.")}, status_code=404)


def _row(c: dict, level: str) -> dict:
    return {
        "id": c.get("id"),
        "channel": c.get("channel") or "",
        "account_id": c.get("channel_account_id") or "",
        "account_name": c.get("account_name") or "",
        "name": str(c.get("title") or c.get("customer_name") or c.get("external_chat_id") or "")[:120],
        "chat_type": c.get("chat_type") or "private",
        "last_message": str(c.get("last_message") or "")[:_PREVIEW],
        "last_message_at": c.get("last_message_at"),
        "last_sender_type": c.get("last_sender_type") or "",
        "unread_count": int(c.get("unread_count") or 0),
        "message_count": int(c.get("message_count") or 0),
        "level": level,
    }


def _message(m: dict) -> dict:
    m = conversations.inbox_message(m)
    meta = m.get("metadata") if isinstance(m.get("metadata"), dict) else {}
    return {
        "id": m.get("id"),
        "sender_type": m.get("sender_type") or "",
        "sender_name": str(m.get("sender_name") or "")[:80],
        "message_type": m.get("message_type") or "text",
        "text": str(m.get("text") or ""),
        "created_at": m.get("created_at"),
        "by_user": str(meta.get(account_inbox.BY_USER) or ""),
    }


def _list_sync(user_id: str, q: str, account: str, limit: int, offset: int) -> dict:
    granted = account_inbox.levels(user_id)          # one scan per request, reused below
    accs = account_inbox.accounts(user_id, granted)
    keys = [account] if account in granted else sorted(granted)
    if not keys:
        # The store reads an empty account list as "every account": an account that may see none gets none.
        return {"ok": True, "accounts": accs, "items": [], "has_more": False, "next_offset": None}
    # A search matches names and message text only: an account does not look customers up by phone number.
    rows = conversations.danh_sach(q=q, limit=limit + 1, offset=offset, hidden="exclude", account_ids=keys,
                                   q_text_only=True)
    rows = [c for c in rows if str(c.get("channel_account_id") or "") in granted]
    more = len(rows) > limit
    items = [_row(c, granted[str(c.get("channel_account_id"))]) for c in rows[:limit]]
    return {"ok": True, "accounts": accs, "items": items, "has_more": more,
            "next_offset": offset + limit if more else None}


def _clamp(n) -> int:
    """A page cursor (`offset`, `before`) kept inside what SQLite takes: a huge number is a 200 with nothing, not a 500."""
    try:
        return max(0, min(int(n or 0), MAX_CURSOR))
    except (TypeError, ValueError, OverflowError):
        return 0


def _conv_id(raw) -> int:
    """The conversation id of a path, 0 when it is not a plain positive number (answered 404 like a missing one)."""
    s = str(raw or "").strip()
    return int(s) if s.isascii() and s.isdigit() and len(s) <= 12 else 0


def _conversation(user_id: str, conv_id):
    """(row, level) of a conversation the account may see, else (None, "")."""
    cid = _conv_id(conv_id)
    c = conversations.chi_tiet(cid) if cid > 0 else None
    if not c or c.get("hidden"):          # a hidden chat is out of the list, so out of reach too
        return None, ""
    level = account_inbox.conversation_level(user_id, c)
    return (c, level) if level else (None, "")


def _messages_sync(user_id: str, conv_id, limit: int, before: int):
    c, level = _conversation(user_id, conv_id)
    if not c:
        return None
    msgs = conversations.tin_nhan(int(c["id"]), limit=limit + 1, before_id=_clamp(before))
    more = len(msgs) > limit
    if more:
        msgs = msgs[-limit:]            # oldest first: the extra one is the oldest
    return {"ok": True, "conversation": _row(c, level), "messages": [_message(m) for m in msgs], "has_more": more}


async def _capped_body(request: Request):
    """The request body, or None once it passes MAX_BODY (read in pieces, never whole first)."""
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_BODY:
            return None
    return bytes(buf)


def register(app):

    @app.get("/me/customer-inbox")
    async def me_customer_inbox(request: Request, q: str = "", account: str = "", limit: int = PAGE,
                                offset: int = 0):
        """The customer conversations this account may see, newest first, and its channel accounts with their level.
        `account` keeps one channel account (one it may see; another is ignored). `next_offset` pages on."""
        who, refusal = _member(request)
        if refusal is not None:
            return refusal
        limit = max(1, min(int(limit or PAGE), MAX_PAGE))
        return await run_in_threadpool(_list_sync, who.user_id, str(q or "").strip()[:200], str(account or "")[:200],
                                       limit, _clamp(offset))

    @app.get("/me/customer-inbox/{conv_id}/messages")
    async def me_customer_inbox_messages(request: Request, conv_id: str, limit: int = 40, before: int = 0):
        """The latest messages of one conversation, oldest first; `before` (a message id) pages back."""
        who, refusal = _member(request)
        if refusal is not None:
            return refusal
        out = await run_in_threadpool(_messages_sync, who.user_id, conv_id, max(1, min(int(limit or 40), MAX_MESSAGES)),
                                      before)
        return out if out is not None else _not_found()

    @app.post("/me/customer-inbox/{conv_id}/reply")
    async def me_customer_inbox_reply(request: Request, conv_id: str):
        """Send JSON `text` into one conversation on its own channel. Needs "reply" on its channel account. Leaves who
        handles the chat as it was, and stores the account on the message."""
        who, refusal = _member(request)
        if refusal is not None:
            return refusal
        c, level = await run_in_threadpool(_conversation, who.user_id, conv_id)
        if not c:
            return _not_found()
        if level != account_inbox.REPLY:
            return JSONResponse({"ok": False, "code": "view_only", "error": localefmt.chu(
                "Bạn chỉ được xem hội thoại này, không được trả lời.",
                "You may read this conversation but not reply to it.")}, status_code=403)
        raw = await _capped_body(request)
        if raw is None:
            return JSONResponse({"ok": False, "error": localefmt.chu("Tin quá dài.", "The message is too long.")},
                                status_code=413)
        try:
            body = json.loads(raw or b"{}")
        except (ValueError, UnicodeDecodeError):
            body = None
        if not isinstance(body, dict):
            return JSONResponse({"ok": False, "error": localefmt.chu("Yêu cầu không đọc được.",
                                                                     "The request could not be read.")},
                                status_code=400)
        from routes.conversations import owner_reply
        name = await run_in_threadpool(account_inbox.sender_name, who.user_id)
        r = await owner_reply(int(c["id"]), str(body.get("text") or ""), sender_name=name,
                              via=account_inbox.VIA_MEMBER, take_over=False, by_user=who.user_id)
        if not r.get("ok"):
            status = {"empty": 400, "too_long": 400, "not_found": 404}.get(r.get("code"), 502)
            return JSONResponse({"ok": False, "code": r.get("code") or "", "error": r.get("error") or ""},
                                status_code=status)
        return {"ok": True, "message_id": r.get("message_id")}
