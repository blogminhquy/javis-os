"""Using Javis as another account sees it ("view as", 2026-12-31).

The owner, or an account the permission provider lets (`access.view_allowed`, the declared kind "view_as"), opens the
screen of another account and goes back with one button, without anybody signing out. The rules:

WHERE IT LIVES. In this process, tied to the sign-in session of the viewer (`_VIEWS`, by the session's store key). The
cookie does not change and nothing is written to disk: a restart, a sign-out, `IDLE_S` without a request or `MAX_S` in
all end it, and the browser is then simply the viewer's own again. `current` looks at every one of those, and asks
again whether the viewer may still look, on every request.

WHOSE RIGHTS. The request, the socket and the turn run as the account looked at (`identity.view`): `user_id` is that
account, `viewer` is who is really there. So a view can never do more than the account itself, the owner's routes are
closed while it lasts, and nothing has to know about views to be safe. For a viewer that is not the owner, access.py
answers every question with the narrower of the two: an administrator sees only what both may.

WHAT IT MAY DO. `ROUTES` is a closed list over every route an account may call (route_access.json, class "member");
`tests/python/test_account_view.py` goes red for one without a decision, and until then it answers no:
- LOOK   answers as for the account itself.
- TRY    a try-out that stays apart: the viewer's own test chats (`lane`), which neither the account nor the owner's
         history ever shows.
- TEST   changes something of the account's own: only for a test account (`accounts.is_test`), which is nobody.
- QUIET  sent by the page on its own (what is read): done for a test account, answered "done" and left alone for a
         person, so a look leaves no trace in what they have read.
- KEEP_* never, a test account included: customers read it (CUSTOMER), it is a sign-in or a key (KEY), or it changes
         something other people use (SHARED).
A plugin's page (/ext/...) may be read; anything else there is SHARED.

TWO PAGES, ONE COOKIE. Tabs opened before the view began, or left open after it ended, still show the other account. A
page names the view it was drawn for (`HEADER` on its requests, `?view=` on its socket); a request that changes
something, or one that names a view, is refused when the two differ (`mismatch`), so a stale tab never acts as someone
it does not show. Starting and ending a view closes the session's open sockets, and the page's own code reloads the
other tabs (dashboard/account-mode.js).

WHO IS TOLD. The security log keeps every start, every end however it came, every chat opened and every search of the
chats; the person gets a notice in the bell with who looked and when (view_as.py). A test account gets none.

A TURN IN A VIEW OF A PERSON (main._member_answer) reads and never writes: the hub runs it at its reading level, and
access.py closes writing, background work, sharing and replies for it. It never runs on an AI account the person signed
in, and its cost is the viewer's.
"""
from __future__ import annotations

import hashlib
import secrets
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import parse_qs

import access
import accounts
import config as cfgmod
import identity
import localefmt

IDLE_S = 3600.0             # a view with no request for this long is over
MAX_S = 8 * 3600.0          # and so is one this old, however busy
HEADER = "x-javis-view"     # the view a page was drawn for, on every request it sends
LANE_PREFIX = accounts.VIEW_PREFIX

LOOK, TRY, TEST, QUIET = "look", "try", "test", "quiet"
CUSTOMER, KEY, SHARED = "customer", "key", "shared"
KEPT = (CUSTOMER, KEY, SHARED)
DECISIONS = (LOOK, TRY, TEST, QUIET) + KEPT

ROUTES = {
    # reading
    "GET /accounts/{user_id}/avatar": LOOK,
    "GET /app-version": LOOK,
    "GET /files/raw": LOOK,
    "GET /me/agents": LOOK,
    "GET /me/agents/avatar/{name}": LOOK,
    "GET /me/agents/get": LOOK,
    "GET /me/ai-accounts": LOOK,
    "GET /me/background": LOOK,
    "GET /me/brain/bots": LOOK,
    "GET /me/brain/bots/{bot_id}/chats": LOOK,
    "GET /me/brain/bots/{bot_id}/log": LOOK,
    "GET /me/brain/channels": LOOK,
    "GET /me/brain/connections": LOOK,
    "GET /me/brain/managed": LOOK,
    "GET /me/brain/settings": LOOK,
    "GET /me/brains": LOOK,
    "GET /me/channel-bots": LOOK,
    "GET /me/channel-links": LOOK,
    "GET /me/chat-search": LOOK,                        # a look that searched is in the security log (main._member_searched)
    "GET /me/chat/models": LOOK,
    "GET /me/chat/route": LOOK,
    "GET /me/customer-inbox": LOOK,
    "GET /me/customer-inbox/{conv_id}/messages": LOOK,
    "GET /me/inbox": LOOK,                              # without the notices of tasks kept private (main.me_inbox)
    "GET /me/models": LOOK,
    "GET /me/prefs": LOOK,
    "GET /me/sessions": LOOK,
    "GET /me/sessions/{session_id}": LOOK,
    "GET /me/sessions/{session_id}/messages": LOOK,
    "GET /me/sessions/{session_id}/meta": LOOK,
    "GET /me/tasks": LOOK,                              # without the tasks kept private (member_tasks.own_page)
    "GET /me/page-slots": LOOK,
    "GET /me/teams": LOOK,                              # for an administrator only what both may see (team_people.rights)
    "GET /me/teams/agents": LOOK,
    "GET /me/teams/unread": LOOK,
    "GET /me/teams/{team_id}": LOOK,
    "GET /me/teams/{team_id}/messages": LOOK,
    "GET /me/teams/{team_id}/people": LOOK,
    "GET /me/teams/{team_id}/picture/{name}": LOOK,
    "GET /me/teams/{team_id}/queue": LOOK,
    "GET /me/teams/{team_id}/search": LOOK,
    "GET /me/teams/{team_id}/shared": LOOK,
    "GET /me/teams/{team_id}/shared/{file_id}": LOOK,
    "GET /sw.js": LOOK,
    "GET /team-tasks": LOOK,
    "GET /team-tasks/cards": LOOK,
    "GET /ui/plugin-menu": LOOK,
    "GET /upload/raw": LOOK,
    # a try-out that stays apart
    "WS /ws": TRY,
    "POST /me/sessions/new": TRY,
    "POST /me/sessions/{session_id}/rename": TRY,
    "POST /me/sessions/{session_id}/delete": TRY,
    "POST /me/sessions/{session_id}/model": TRY,        # of a test chat only, like its name (main._member_chat_row)
    "POST /me/sessions/{session_id}/reasoning": TRY,
    # the account's own things
    "POST /upload": TEST,
    "POST /me/agents/pin": TEST,
    "POST /me/avatar": TEST,
    "POST /me/avatar/remove": TEST,
    "POST /me/background/cancel": TEST,
    "POST /me/background/switch": TEST,
    "POST /me/brain/bots/{bot_id}/try": TEST,           # a made-up message: nothing is sent to a channel
    "POST /me/models": TEST,
    "POST /me/prefs": TEST,
    "POST /me/tasks/{op}": TEST,
    "POST /me/teams/{team_id}/messages": TEST,          # the people there read it under the test account's own name
    "POST /me/teams/{team_id}/messages/{message_id}/takedown": TEST,
    "POST /me/teams/{team_id}/mute": TEST,
    "POST /me/teams/{team_id}/uploads": TEST,
    "POST /team-tasks/{op}": TEST,                      # and so do tasks it gives
    # what the page sends by itself
    "POST /me/inbox/read": QUIET,
    "POST /me/sessions/{session_id}/read": QUIET,
    "POST /me/teams/{team_id}/opened": QUIET,
    "POST /me/teams/{team_id}/read": QUIET,
    # never: customers read it, or meet it
    "POST /me/customer-inbox/{conv_id}/reply": CUSTOMER,
    "POST /me/channel-bots/{bot_id}": CUSTOMER,
    "POST /me/brain/bots/new": CUSTOMER,
    "POST /me/brain/bots/{bot_id}/delete": CUSTOMER,
    "POST /me/brain/bots/{bot_id}/enable": CUSTOMER,
    "POST /me/brain/bots/{bot_id}/update": CUSTOMER,
    "POST /me/brain/channels/new": CUSTOMER,
    "POST /me/brain/channels/{account_id}/delete": CUSTOMER,
    "POST /me/brain/channels/{account_id}/update": CUSTOMER,
    # never: a sign-in or a key
    "GET /plan-accounts/login-poll": KEY,
    "POST /plan-accounts/login-cancel": KEY,
    "POST /plan-accounts/login-code": KEY,
    "POST /plan-accounts/login-start": KEY,
    "POST /me/channel-link": KEY,
    "POST /me/channel-links/remove": KEY,
    "POST /me/password": KEY,
    "POST /me/brain/connections/new": KEY,
    "POST /me/brain/connections/{conn_id}/delete": KEY,
    "POST /me/brain/connections/{conn_id}/test": KEY,
    "POST /me/brain/connections/{conn_id}/update": KEY,
    "POST /view/start": KEY,                            # out of one view first
    # never: other people use it
    "POST /me/agents/delete": SHARED,
    "POST /me/agents/save": SHARED,                     # a draft the owner is asked to approve
    "POST /me/brain/settings": SHARED,
    "POST /me/teams": SHARED,
    "PATCH /me/teams/{team_id}": SHARED,
    "DELETE /me/teams/{team_id}": SHARED,
    "POST /me/teams/{team_id}/join": SHARED,
    "POST /me/teams/{team_id}/leader": SHARED,
    "POST /me/teams/{team_id}/leave": SHARED,
    "POST /me/teams/{team_id}/members": SHARED,
    "DELETE /me/teams/{team_id}/members/{agent_key}": SHARED,
    "POST /me/teams/{team_id}/people": SHARED,
    "DELETE /me/teams/{team_id}/people/{user_id}": SHARED,
    "POST /me/teams/{team_id}/people/{user_id}/role": SHARED,
}
# Paths anyone may call that a page of the view still must not: signing out there would sign the viewer out.
PUBLIC_KEPT = {("POST", "/auth/logout"): KEY}


class Refused(ValueError):
    """A view that may not begin. `code`: "session" (no sign-in to tie it to), "viewing" (already in one), "person" (no
    such account, or not one this viewer may look at: one answer for both, so nobody learns who exists)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class View:
    id: str
    key: str                                            # the store key of the viewer's sign-in session
    viewer: str
    user_id: str
    since: float                                        # accounts.since of the account looked at: an id made again is
    label: str = ""                                     # someone else. `label`: a few words beside the name in the bar
    started: float = field(default_factory=time.time)
    last: float = field(default_factory=time.time)
    ended: str = ""                                     # why it is over: "left", "signed out", "account closed", "expired"

    @property
    def test(self) -> bool:
        return accounts.is_test(self.user_id)

    def principal(self, via="session") -> "identity.Principal":
        return identity.view(self.user_id, self.viewer, via)


_LOCK = threading.RLock()
_VIEWS: dict = {}                                       # session key -> View
_LEFT: dict = {}                                        # session key -> when its last view ended (drawn_before)
_LISTENERS: list = []                                   # called with a View that began or ended


def on_change(fn: Callable) -> None:
    """Call `fn(view, began)` after a view began (True) or ended (False), from whatever thread did it."""
    if fn not in _LISTENERS:
        _LISTENERS.append(fn)


def _tell(view, began) -> None:
    for fn in list(_LISTENERS):
        try:
            fn(view, began)
        except Exception as e:  # noqa: BLE001 - a listener never keeps a view open
            print(f"[account view] listener: {type(e).__name__}: {e}", file=sys.stderr)


def start(token, user_id, label="") -> View:
    """Begin a view of `user_id` for the account signed in with the session cookie `token`. Raises Refused."""
    key = cfgmod.live_session_key(token)
    viewer = cfgmod.session_user(token) if key else ""
    if not viewer:
        raise Refused("session")
    uid = identity.clean_user_id(user_id)
    if not accounts.usable(uid) or uid == identity.OWNER_ID or not access.view_allowed(viewer, uid):
        raise Refused("person")
    view = View(id=secrets.token_urlsafe(12), key=key, viewer=viewer, user_id=uid, since=accounts.since(uid),
                label=" ".join(str(label or "").split())[:40])
    with _LOCK:
        if current(token) is not None:
            raise Refused("viewing")
        _VIEWS[key] = view
    _tell(view, True)
    return view


def end(view, why="left") -> bool:
    """Close one view. False when it was over already. `why`: see View.ended."""
    if view is None:
        return False
    with _LOCK:
        if _VIEWS.get(view.key) is not view:
            return False
        del _VIEWS[view.key]
        view.ended = why
        if cfgmod.session_key_alive(view.key):
            _LEFT[view.key] = time.time()
            for old in sorted(_LEFT, key=_LEFT.get)[:-500]:
                _LEFT.pop(old, None)
    _tell(view, False)
    return True


def stop(token) -> Optional[View]:
    """The viewer is back on its own screen. The view that ended, None when none was open."""
    key = cfgmod.live_session_key(token) if _VIEWS else ""
    view = _VIEWS.get(key) if key else None
    return view if end(view) else None


def _holds(view, now) -> bool:
    return (now - view.last < IDLE_S and now - view.started < MAX_S and cfgmod.session_key_alive(view.key)
            and accounts.usable(view.user_id) and accounts.since(view.user_id) == view.since
            and access.view_allowed(view.viewer, view.user_id))


def current(token) -> Optional[View]:
    """The view open on this sign-in session, None as a rule. Asks everything again each time (see the module), closes
    a view that no longer holds, and counts as activity. In doubt there is no view: the session is the viewer's own."""
    if not _VIEWS or not token:
        return None
    key = cfgmod.live_session_key(token)
    view = _VIEWS.get(key) if key else None
    if view is None:
        return None
    now = time.time()
    try:
        ok = cfgmod.session_user(token) == view.viewer and _holds(view, now)
    except Exception as e:  # noqa: BLE001
        print(f"[account view] cannot tell whether a view holds, closing it: {type(e).__name__}: {e}", file=sys.stderr)
        ok = False
    if not ok:
        end(view, "expired")
        return None
    view.last = now
    return view


def _closed(user_id) -> None:
    """accounts.on_closed: an account was locked or removed. No view of it, or by it, goes on."""
    for view in list(_VIEWS.values()):
        if user_id in (view.user_id, view.viewer):
            end(view, "account closed")


def _sessions_changed() -> None:
    """config.on_sessions_changed: a sign-in ended, and its view with it."""
    for view in list(_VIEWS.values()):
        if not cfgmod.session_key_alive(view.key):
            end(view, "signed out")
    for key in [k for k in list(_LEFT) if not cfgmod.session_key_alive(k)]:
        _LEFT.pop(key, None)


accounts.on_closed(_closed)
cfgmod.on_sessions_changed(_sessions_changed)


def forget() -> None:
    """Close every view (tests)."""
    for view in list(_VIEWS.values()):
        end(view)


# ---- what a view may do ----

def decision(method, template) -> str:
    """What a view may do with a route of class "member" or "plugin": one of DECISIONS. A route without a decision, and
    a way of writing on a plugin's page, is SHARED: no."""
    method = "GET" if str(method or "").upper() == "HEAD" else str(method or "").upper()
    if template in ("/ext/{slug}", "/ext/{slug}/{rest:path}"):
        return LOOK if method == "GET" else SHARED
    got = ROUTES.get(access.route_key(method, template), SHARED)
    return got if got in DECISIONS else SHARED


def held_text(view, why) -> str:
    """One sentence for the person pressing: why nothing happened."""
    if why == CUSTOMER and view.test:
        return localefmt.chu("Phần này khách hàng thấy, nên Javis giữ lại cả khi thử. Chưa có gì thay đổi.",
                             "Customers see this part, so Javis holds it back even in a try-out. Nothing has changed.")
    if why == KEY and view.test:
        return localefmt.chu("Đăng nhập và khoá không mở trong lúc xem như. Chưa có gì thay đổi.",
                             "Sign-ins and keys stay closed while viewing as someone. Nothing has changed.")
    if view.test:
        return localefmt.chu("Phần này nhiều người đang dùng chung, nên Javis giữ lại. Chưa có gì thay đổi.",
                             "Other people use this part too, so Javis holds it back. Nothing has changed.")
    return held_text_for(view.user_id)


def held_text_for(user_id) -> str:
    """Why nothing of a real person's changes while somebody looks at their screen."""
    name = display_name(user_id)
    return localefmt.chu(f"Bạn đang xem như {name} nên Javis giữ lại. Chưa có gì thay đổi.",
                         f"You are viewing as {name}, so Javis holds this back. Nothing has changed.")


def held(view, why) -> tuple:
    return 403, {"ok": False, "blocked": "view", "why": why, "error": held_text(view, why)}


def _stale() -> tuple:
    return 409, {"ok": False, "blocked": "view_changed", "error": localefmt.chu(
        "Màn hình này đã đổi người xem. Tải lại trang rồi làm tiếp.",
        "This screen now belongs to someone else. Reload the page and go on.")}


def mismatch(view, named, method) -> bool:
    """Does a request come from a page drawn for someone else than it would run as? `named`: the view it names, "" for
    none. A page of the viewer's own (no view named) may still read while a view is open: a picture or a file link
    carries no header, and what it reads is held to the account looked at."""
    named = str(named or "")
    if view is None:
        return bool(named)
    if named:
        return named != view.id
    return str(method or "").upper() not in ("GET", "HEAD", "OPTIONS")


def drawn_before(token, method, path, accept="") -> Optional[tuple]:
    """The answer for a form of a plugin's page that was drawn in a view and is sent after the view ended, None for any
    other request. Such a page names no view (only the dashboard's own requests do), so without this the form filled in
    on somebody's screen would be carried out as the viewer. It holds until this browser loads a page again. Asked by
    the auth guard for a session with no view open; two comparisons on an install where nobody left one."""
    if not _LEFT:
        return None
    key = cfgmod.live_session_key(token)
    if key not in _LEFT:
        return None
    if str(method or "").upper() in ("GET", "HEAD", "OPTIONS"):
        if "text/html" in str(accept or ""):
            _LEFT.pop(key, None)
        return None
    return _stale() if str(path).startswith("/ext/") else None


def refusal(view, named, method, path, app=None, public=False) -> Optional[tuple]:
    """(status, JSON body) when this request must not reach its route, None when it may. Asked by the auth guard for a
    request with a sign-in session; `view` is that session's view or None. A QUIET route of a person answers 200 with
    nothing done."""
    if public:
        if view is None:
            return None
        writes = str(method or "").upper() not in ("GET", "HEAD", "OPTIONS")
        if writes and str(path).startswith("/ext/"):
            return held(view, SHARED)       # a plugin's page is only read in a view, what it lets anyone send included
        why = PUBLIC_KEPT.get((str(method or "").upper(), path)) if named else None
        return held(view, why) if why else None
    hit = access.match(app, method, path) if app is not None and view is not None else None
    if hit is not None and not named and access.route_class(*hit) == access.PLUGIN and decision(*hit) != LOOK:
        return held(view, SHARED)       # a plugin's page sends by itself and names no view: it is told why, not to reload
    if mismatch(view, named, method):
        return _stale()
    if view is None:
        return None
    if hit is None or access.route_class(*hit) not in (access.MEMBER, access.PLUGIN, access.PUBLIC):
        return None                     # the owner's route, or none: the guard refuses it as it does for the account
    if access.route_class(*hit) == access.PUBLIC:
        return None
    what = decision(*hit)
    if what in (LOOK, TRY) or view.test and what in (TEST, QUIET):
        return None
    if what == QUIET:
        return 200, {"ok": True, "held": "view"}
    return held(view, SHARED if what == TEST else what)


def socket_view(connection) -> tuple:
    """(view, ok) for a WebSocket handshake: the view of its session, and whether its page was drawn for it."""
    view = current(connection.cookies.get("javis_session", ""))
    query = (getattr(connection, "scope", None) or {}).get("query_string") or b""
    query = query.decode("latin-1") if isinstance(query, (bytes, bytearray)) else str(query)
    named = (parse_qs(query).get("view") or [""])[0]
    return view, (named == view.id if view is not None else not named)


# ---- the test chats of a view ----

def lane(principal) -> str:
    """Whose chats, sockets and running turns a principal has. An account's own id as a rule, a test account's too. In a
    view of a person: an id made for this viewer and this person, which no account can ever have (accounts.create
    refuses the prefix), so the test chats are in nobody's list but this viewer's while looking at this person."""
    p = principal if isinstance(principal, identity.Principal) else identity.NOBODY
    if not p.viewer or accounts.is_test(p.user_id):
        return p.user_id
    return lane_of(p.user_id, p.viewer)


def lane_of(user_id, viewer, since=None, viewer_since=None) -> str:
    """The id of the test chats of `viewer` looking at `user_id`. It holds when both account records were made, so an id
    removed and given out again finds none of them."""
    def made(uid, at):
        return f"{uid} {0.0 if uid == identity.OWNER_ID else float(accounts.since(uid) if at is None else at)}"
    uid, by = identity.clean_user_id(user_id), identity.clean_user_id(viewer)
    return LANE_PREFIX + hashlib.sha256(f"{made(uid, since)}\n{made(by, viewer_since)}".encode("utf-8")).hexdigest()[:24]


def drop_lanes(user_id, since, store) -> int:
    """An account is gone (accounts.remove): delete the test chats made while looking at it, and those it made. `since`:
    when its record was made."""
    uid, dropped = identity.clean_user_id(user_id), 0
    others = [identity.OWNER_ID] + [a["id"] for a in accounts.listed() if a["id"] != uid]
    lanes = [lane_of(uid, o, since=since) for o in others]
    lanes += [lane_of(o, uid, viewer_since=since) for o in others if o != identity.OWNER_ID]
    for name in lanes if since else ():
        for sid in store.session_ids_of_user(name):
            dropped += bool(store.delete(sid))
    return dropped


def of_person(principal) -> bool:
    """Is this a view of a real person (not of a test account): it looks, and only its own test chats are written."""
    return isinstance(principal, identity.Principal) and bool(principal.viewer) and not accounts.is_test(principal.user_id)


# ---- for the page ----

def display_name(user_id) -> str:
    if identity.clean_user_id(user_id) == identity.OWNER_ID:
        return localefmt.chu("Chủ máy", "The owner")
    return str((accounts.get(user_id) or {}).get("name") or user_id)


def page_info(view) -> Optional[dict]:
    """What the page needs to draw the bar of a view, None without one."""
    if view is None:
        return None
    return {"id": view.id, "user": view.user_id, "name": display_name(view.user_id), "test": view.test,
            "label": view.label}
