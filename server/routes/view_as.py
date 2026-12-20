"""The owner's read-only view of a person's chats (T9, Javis Business v4, 2026-12-20). Rules in view_as.py.

- `GET /accounts/{user_id}/sessions`: the account's chats, newest first, one page at a time (`next` is the cursor of
  the following page), with the account's name and status.
- `GET /accounts/{user_id}/sessions/{session_id}/messages`: one of its chats with its last `limit` messages, or the
  page before the cursor (`before_ts`, `before_id`); pass the `before` the previous page returned.
- `GET /view-as`: the small viewer page (dashboard/view-as.html), opened as `/view-as?id=<account id>`; the plugin
  that manages people links to it.

All three are class `owner` (route_access.json) and check the owner again here. An account that does not exist, the
owner's own id and a chat that is not that account's answer 404. Every read of the two data routes writes a
`viewed_as` line in the security log and may leave a notice in the account's bell (at most one an hour). There is no
route to send, edit, rename, delete or mark read for someone else.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Awaitable, Callable

from fastapi import Query, Request
from fastapi.responses import JSONResponse

import identity
import localefmt
import view_as


@dataclass
class ViewAsDeps:
    store: Callable[[], object]                       # sessions.get_store
    brain_name: Callable[[str], str]                  # a chat's stored brain key -> its name in the brain list
    member_send: Callable[[str, dict], Awaitable]     # main._member_send: refresh the account's open bell
    page: Callable[[], object]                        # the viewer page response


def _refused(request: Request):
    """None for the owner, else the 403 to return (the route class already refuses others; this is the second lock)."""
    if identity.of(request).is_owner:
        return None
    return JSONResponse({"ok": False, "error": localefmt.chu("Chỉ chủ máy xem được.", "Only the owner can view this.")},
                        status_code=403)


def _no_account() -> JSONResponse:
    return JSONResponse({"ok": False, "error": localefmt.chu("Không có tài khoản này.", "There is no such account.")},
                        status_code=404)


def _no_chat() -> JSONResponse:
    return JSONResponse({"ok": False, "error": localefmt.chu("Tài khoản này không có cuộc trò chuyện đó.",
                                                             "This account has no such chat.")}, status_code=404)


def register(app, deps: ViewAsDeps) -> None:
    async def _seen(request: Request, user_id: str, what: str) -> None:
        """Log this read, and tell the account (once an hour) in its bell, refreshing its open page."""
        await asyncio.to_thread(view_as.record, user_id, what, request)
        item = await asyncio.to_thread(view_as.notify, user_id)
        if item:
            try:
                await deps.member_send(user_id, {"type": "inbox", "session_id": ""})
            except Exception as e:  # noqa: BLE001 - the bell shows it on its next refresh
                print(f"[view as] bell refresh: {type(e).__name__}: {e}", file=__import__("sys").stderr)

    def _name(key) -> str:
        try:
            return deps.brain_name(str(key or "")) if key else ""
        except Exception:  # noqa: BLE001
            return ""

    @app.get("/accounts/{user_id}/sessions")
    async def account_sessions(user_id: str, request: Request, limit: int = Query(30),
                               before_ts: float = Query(None), before_id: str = Query("")):
        """An account's own chats for the owner, read-only."""
        refusal = _refused(request)
        if refusal is not None:
            return refusal
        account = await asyncio.to_thread(view_as.target, user_id)
        if not account:
            return _no_account()
        uid = account["id"]
        before = (float(before_ts), str(before_id)[:64]) if before_ts is not None and before_id else None

        def go():
            page = deps.store().user_sessions_page(uid, limit=max(1, min(int(limit or 30), 100)), before=before)
            rows = [{"id": s["id"], "title": s.get("title") or "", "preview": s.get("preview") or "",
                     "channel": s.get("channel") or "web", "created_at": s.get("created_at"),
                     "updated_at": s.get("updated_at"), "msg_count": s.get("msg_count") or 0,
                     "brain_name": _name(s.get("brain"))} for s in page["sessions"]]
            nxt = ({"before_ts": rows[-1]["updated_at"], "before_id": rows[-1]["id"]}
                   if rows and page["has_more"] else None)
            return {"ok": True, "read_only": True, "account": {"id": uid, "name": account.get("name") or uid,
                                                               "status": account.get("status") or ""},
                    "sessions": rows, "has_more": page["has_more"], "next": nxt}

        out = await asyncio.to_thread(go)
        await _seen(request, uid, "list")
        return out

    @app.get("/accounts/{user_id}/sessions/{session_id}/messages")
    async def account_session_messages(user_id: str, session_id: str, request: Request, limit: int = Query(30),
                                       before_ts: float = Query(None), before_id: int = Query(None)):
        """One of an account's chats for the owner, read-only: its words and Javis's answers."""
        refusal = _refused(request)
        if refusal is not None:
            return refusal
        account = await asyncio.to_thread(view_as.target, user_id)
        if not account:
            return _no_account()
        uid = account["id"]
        sid = str(session_id or "").strip()[:64]
        before = (float(before_ts), int(before_id)) if before_ts is not None and before_id is not None else None

        def go():
            store = deps.store()
            row = store.get_session(sid) if sid else None
            if not row or store.session_user(sid) != uid:
                return None
            page = store.get_messages_page(row["id"], limit=max(1, min(int(limit or 30), 200)), before=before,
                                           with_tools=False)
            return {"ok": True, "read_only": True,
                    "account": {"id": uid, "name": account.get("name") or uid, "status": account.get("status") or ""},
                    "session": {"id": row["id"], "title": row.get("title") or "", "channel": row.get("channel") or "web",
                                "created_at": row.get("created_at"), "updated_at": row.get("updated_at"),
                                "brain_name": _name(row.get("brain"))},
                    "messages": view_as.messages(page["messages"]), "has_more": page["has_more"],
                    # The cursor of the oldest stored row of this page, tool lines included: a page whose rows were
                    # all left out still moves the next request back.
                    "before": ({"ts": page["messages"][0].get("ts"), "id": page["messages"][0].get("id")}
                               if page["messages"] else None),
                    "total": store.count_messages(row["id"])}

        out = await asyncio.to_thread(go)
        if out is None:
            return _no_chat()
        await _seen(request, uid, "chat:" + sid)
        return out

    @app.get("/view-as")
    async def view_as_page(request: Request):
        """The read-only viewer page. The account id is in the query (`?id=`); the page asks the two routes above."""
        refusal = _refused(request)
        if refusal is not None:
            return refusal
        return deps.page()
