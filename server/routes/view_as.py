"""The owner's read-only view of a person's chats (T9, Javis Business v4, 2026-12-20; rules in view_as.py), and the way
in and out of a person's whole screen (2026-12-31; rules in account_view.py).

- `POST /view/start` {"user_id", "label"}: this browser now shows Javis as that account sees it. For the owner, and for an
  account the permission provider lets (access.view_allowed). `label` is a few words the bar shows beside the name.
  Answers {"ok", "view"}; the page then loads "/" again. 409 while a view is open already.
- `POST /view/stop`: back to one's own screen. Public like /auth/logout: it only ever gives the browser back to whoever
  is signed in on it, so it must work whatever became of the account looked at.

- `GET /accounts/{user_id}/sessions`: the account's chats, newest first, one page at a time (`next` is the cursor of
  the following page), with the account's name and status.
- `GET /accounts/{user_id}/sessions/{session_id}/messages`: one of its chats with its last `limit` messages, or the
  page before the cursor (`before_ts`, `before_id`); pass the `before` the previous page returned.
- `GET /view-as`: the small viewer page (dashboard/view-as.html), opened as `/view-as?id=<account id>`; the plugin
  that manages people links to it.

The last three are class `owner` (route_access.json) and check the owner again here. An account that does not exist, the
owner's own id and a chat that is not that account's answer 404. Every read of the two data routes writes a
`viewed_as` line in the security log and may leave a notice in the account's bell (at most one an hour). There is no
route to send, edit, rename, delete or mark read for someone else. A removed account's chats open under the id they were
left under (view_as.target), with nobody to tell.

A read has side effects (the log line, the notice), and the session cookie is SameSite=lax, so a link on another site
could make the owner's browser open the page and fake a view. All three routes therefore refuse a request another page
started (Sec-Fetch-Site "cross-site" or "same-site", web_security.started_elsewhere): the data routes with a 403 and
nothing logged, the page with a short page whose one button opens it again from here.
"""
from __future__ import annotations

import asyncio
import html
from dataclasses import dataclass
from typing import Awaitable, Callable

from fastapi import Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

import access
import account_view
import identity
import localefmt
import view_as
import web_security


@dataclass
class ViewAsDeps:
    store: Callable[[], object]                       # sessions.get_store
    brain_name: Callable[[str], str]                  # a chat's stored brain key -> its name in the brain list
    member_send: Callable[[str, dict], Awaitable]     # main._member_send: refresh the account's open bell
    page: Callable[[], object]                        # the viewer page response
    read_body: Callable[[Request], Awaitable]         # main._small_json: the JSON object of a small body, else None


def _refused(request: Request):
    """None for the owner on a request this site started, else the 403 to return. The route class already refuses
    accounts; this is the second lock, and the only one against a link on another site."""
    if not identity.of(request).is_owner:
        return JSONResponse({"ok": False, "error": localefmt.chu("Chỉ chủ máy xem được.",
                                                                 "Only the owner can view this.")}, status_code=403)
    if web_security.started_elsewhere(request.headers.get("sec-fetch-site")):
        return JSONResponse({"ok": False, "error": localefmt.chu(
            "Mở trang xem từ chính Javis, không từ link của trang khác.",
            "Open this view from Javis itself, not from a link on another site.")}, status_code=403)
    return None


# The same theme line as dashboard/view-as.html: light unless the saved choice says dark or dim.
_THEME_SCRIPT = "<script>(function(){try{var m=localStorage.getItem('javis.theme'),L=m!=='dark'&&m!=='dim';if(m==='auto'){var p=/^(\\d{1,2}):(\\d{2})-(\\d{1,2}):(\\d{2})$/.exec(localStorage.getItem('javis.theme.schedule')||'')||[0,6,0,18,0],a=p[1]*60+ +p[2],b=p[3]*60+ +p[4],d=new Date(),n=d.getHours()*60+d.getMinutes();L=a!==b&&(a<b?n>=a&&n<b:n>=a||n<b);}if(L)document.documentElement.setAttribute('data-theme','light');}catch(e){}})();</script>"


def _elsewhere_page(request: Request) -> HTMLResponse:
    """What a link on another site gets instead of the viewer: one sentence and a button that opens the viewer from
    this page (a same-origin navigation). Nothing is read, logged or sent until the owner presses it."""
    query = str(request.url.query or "")
    again = html.escape("/view-as" + ("?" + query if query else ""), quote=True)
    words = html.escape(localefmt.chu("Trang này mở từ một trang khác. Bấm để xem cuộc trò chuyện của người này.",
                                      "This page was opened from another site. Press to view this person's chats."))
    button = html.escape(localefmt.chu("Mở trang xem", "Open the view"))
    body = ('<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, '
            'initial-scale=1"><meta name="referrer" content="no-referrer"><title>Javis OS</title>'
            + _THEME_SCRIPT + '<link rel="stylesheet" href="/static/fonts/fonts.css">'
            '<link rel="stylesheet" href="/static/style.css"></head>'
            '<body style="height:auto;margin:0;padding:24px 16px;font-size:17px;background:var(--bg);'
            'color:var(--text);font-family:var(--font)"><p>' + words + '</p><a href="' + again + '" style="display:'
            'inline-flex;align-items:center;min-height:48px;padding:0 20px;border-radius:10px;background:'
            'var(--accent-solid);color:var(--on-accent);text-decoration:none;font-weight:600">' + button +
            '</a></body></html>')
    return HTMLResponse(body, status_code=403, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                                        "X-Frame-Options": "DENY"})


def _no_account() -> JSONResponse:
    return JSONResponse({"ok": False, "error": localefmt.chu("Không có tài khoản này.", "There is no such account.")},
                        status_code=404)


def _no_chat() -> JSONResponse:
    return JSONResponse({"ok": False, "error": localefmt.chu("Tài khoản này không có cuộc trò chuyện đó.",
                                                             "This account has no such chat.")}, status_code=404)


def register(app, deps: ViewAsDeps) -> None:
    async def _seen(request: Request, user_id: str, what: str, by: str = identity.OWNER_ID, screen=False) -> None:
        """Log this read, and tell the account (once an hour) in its bell, refreshing its open page."""
        await asyncio.to_thread(view_as.record, user_id, what, request, by)
        item = await asyncio.to_thread(view_as.notify, user_id, None, by, screen)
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

    @app.post("/view/start")
    async def view_start(request: Request):
        who = identity.of(request)
        if not who.known or who.viewer or not (who.is_owner or await asyncio.to_thread(access.account_open, who.user_id)):
            return JSONResponse({"ok": False, "error": localefmt.chu("Bạn không mở được màn hình của người khác.",
                                                                     "You cannot open someone else's screen.")},
                                status_code=403)
        body = await deps.read_body(request)
        if body is None:
            return JSONResponse({"ok": False, "error": "bad body"}, status_code=400)
        try:
            view = await asyncio.to_thread(account_view.start, request.cookies.get("javis_session", ""),
                                           body.get("user_id"), body.get("label"))
        except account_view.Refused as e:
            text, status = {
                "session": (("Mở từ trình duyệt đã đăng nhập.", "Open this from a signed-in browser."), 400),
                "viewing": (("Trình duyệt này đang xem như một người khác. Thoát ra trước đã.",
                             "This browser is already viewing as someone. Leave that first."), 409),
            }.get(e.code, (("Không mở được màn hình của người này.", "This person's screen cannot be opened."), 404))
            return JSONResponse({"ok": False, "code": e.code, "error": localefmt.chu(*text)}, status_code=status)
        await _seen(request, view.user_id, "screen", who.user_id, screen=True)
        return {"ok": True, "view": account_view.page_info(view)}

    @app.post("/view/stop")
    async def view_stop(request: Request):
        view = await asyncio.to_thread(account_view.stop, request.cookies.get("javis_session", ""))
        if view is not None:
            await asyncio.to_thread(view_as.record, view.user_id, "screen closed", request, view.viewer)
        return {"ok": True, "was": view.user_id if view is not None else ""}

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
        if identity.of(request).is_owner and web_security.started_elsewhere(request.headers.get("sec-fetch-site")):
            return _elsewhere_page(request)
        refusal = _refused(request)
        if refusal is not None:
            return refusal
        return deps.page()
