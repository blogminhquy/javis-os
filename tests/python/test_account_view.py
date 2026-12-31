"""Using Javis as another account sees it: a view (server/account_view.py, 2026-12-31).

    python tests/run.py account_view      (no network)

Contract:
1. The closed list: every route an account may call has a decision, every decision names a route that exists, and one
   without a decision is held back. A plugin's page may be read, never written.
2. Who may: the owner for everyone but itself; another account only when the provider declared "view_as" and says yes,
   never the owner's screen, never its own, and never out of a view into another.
3. The view: same cookie, the account's own page and routes, the owner's routes closed; one call gives the screen back;
   it ends when the viewer signs out, after an idle hour, after eight hours, when the right to look is taken away, and
   when the account is locked, removed or made again.
4. Every member route, asked for real in a view of a person: what is not a read changes nothing and says so.
5. Two tabs: a page drawn for someone else than the session now shows is refused, in both directions, by request and by
   socket; the sockets of the session close when a view begins and when it ends.
6. An administrator gets the narrower of both rights, for brains, connections, chats of customers, models and pages.
7. Test chats: apart from the person's, seen by nobody but this viewer; the person's own chats are read, never written;
   the turn runs at the reading level, writes nowhere, costs the viewer, and uses no AI account the person signed in.
8. What a person keeps private stays out: private tasks, habits, and the reminders that name them. Looking marks nothing
   as seen.
9. A test account: no way to sign in; in a view its own things change for real, customers never hear from it, not in a
   chat, not in work that runs later.
10. The person is told who looked and when, once an hour; the log keeps every start, end and chat.
11. An install with no other account: nothing of this is asked, and no answer changes.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import re
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-account-view-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
for name in ("Shop", "Kho", "Brain Default"):
    (_BRAINS / name / "agents").mkdir(parents=True)
_STATE.mkdir()
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import account_view         # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import inbox                # noqa: E402
import invites              # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import security_log         # noqa: E402
import session_sockets      # noqa: E402
import turn_context         # noqa: E402
import usage_store          # noqa: E402
import view_as              # noqa: E402
from fastapi.testclient import TestClient      # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:500]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "Quy", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
cfg["ui_lang"] = "vi"
c.write_settings(cfg)
for uid, name in (("vy", "Vy"), ("nam", "Nam"), ("lan", "Lan"), ("tam", "Tâm")):
    accounts.create(uid, name, f"matkhau-{uid}-1")
accounts.create("thu", "Người thử", test=True)
access.clear_provider()
access.set_loader(None)

# lan runs the brain Shop, where vy works; nam works in Kho.
VIEWS = {"lan": {"vy", "thu"}}
BRAINS = {"vy": {"Shop", "Kho"}, "nam": {"Kho"}, "lan": {"Shop"}, "tam": {"Shop"}, "thu": {"Shop"}}
LEVEL = {"vy": "full", "lan": "readonly", "thu": "full", "nam": "full", "tam": "full"}
INBOX = {"vy": {"zalo:1": "reply", "zalo:2": "reply"}, "lan": {"zalo:1": "reply"}, "thu": {"zalo:1": "reply"}}
MODELS = {"vy": {"m1", "m2"}, "lan": {"m1"}, "thu": {"m1"}}
ASKED = []
RANK = {"readonly": 0, "safe": 1, "full": 2, "view": 0, "reply": 1, "reminder": 0, "loop": 1}


def provider(q):
    ASKED.append(dict(q))
    kind, who = q.get("kind"), q.get("user_id")
    if kind == "view_as":
        return q["person"] in VIEWS.get(who, ())
    if kind in ("route", "socket"):
        return True
    if kind in ("brain", "brain_write", "agent"):
        return q.get("brain") in BRAINS.get(who, ())
    if kind == "brain_admin":
        return who in ("lan", "thu") and q.get("brain") == "Shop"
    if kind == "connection":
        return RANK[q["level"]] <= RANK[LEVEL.get(who, "readonly")]
    if kind == "inbox":
        have = INBOX.get(who, {}).get(q["channel_account"])
        return bool(have) and RANK[q["level"]] <= RANK[have]
    if kind == "model":
        return q["model"] in MODELS.get(who, ())
    if kind == "ai_account":
        return q.get("holder") in ("owner", who)
    if kind in ("member_task", "background", "share", "engine", "channel", "channel_account"):
        return True
    if kind == "spend":
        return {"vy": 5, "lan": 2}.get(who, True)
    return False


KINDS = ("inbox", "background", "share", "spend", "agent", "channel_account", "ai_account", "brain_admin", "member_task",
         "view_as")
access.set_provider(provider, "test-account-view", kinds=KINDS)
H = {"host": "localhost"}


def session_for(user, pw):
    cl = TestClient(main.app)
    r = cl.post("/auth/login", data={"username": user, "password": pw}, headers=H)
    assert r.status_code == 200, (user, r.text[:200])
    return cl


def begin(cl, uid, label=""):
    r = cl.post("/view/start", json={"user_id": uid, "label": label}, headers=H)
    return r, (r.json().get("view") or {}).get("id", "") if r.status_code == 200 else ""


def seen(vid):
    return {**H, "X-Javis-View": vid}


owner, vy = session_for("Quy", "matkhau-chu-1"), session_for("vy", "matkhau-vy-1")
lan, nam = session_for("lan", "matkhau-lan-1"), session_for("nam", "matkhau-nam-1")

# ---------------------------------------------------------------- 1. the closed list
table = access.load_table()
members = {k for k, v in table.items() if v == access.MEMBER}
check("1. every member route has a decision", members <= set(account_view.ROUTES), sorted(members - set(account_view.ROUTES)))
check("1. every decision names a member route", set(account_view.ROUTES) <= members, sorted(set(account_view.ROUTES) - members))
check("1. decisions are of the known kinds", set(account_view.ROUTES.values()) <= set(account_view.DECISIONS))
check("1. no way of writing is only looked at", not [k for k, v in account_view.ROUTES.items()
                                                    if v == account_view.LOOK and not k.startswith("GET ")])
check("1. a route nobody decided is held", account_view.decision("POST", "/me/new-thing") == account_view.SHARED)
check("1. a plugin's page is read", account_view.decision("GET", "/ext/{slug}/{rest:path}") == account_view.LOOK)
check("1. ... and never written", all(account_view.decision(m, "/ext/{slug}/{rest:path}") == account_view.SHARED
                                      for m in ("POST", "PUT", "PATCH", "DELETE")))

# ---------------------------------------------------------------- 2. who may
check("2. the owner may look at everyone", all(access.view_allowed("owner", u) for u in ("vy", "nam", "lan", "thu")))
check("2. never at itself", not access.view_allowed("owner", "owner") and not access.view_allowed("lan", "lan"))
check("2. an account only where the provider says yes", access.view_allowed("lan", "vy") and not access.view_allowed("lan", "nam"))
check("2. nobody looks at the owner", not access.view_allowed("lan", "owner"))
check("2. the question", {k: v for k, v in [a for a in ASKED if a.get("kind") == "view_as"][-1].items()}
      == {"version": 1, "user_id": "lan", "via": "", "need": "member", "kind": "view_as", "person": "nam"},
      [a for a in ASKED if a.get("kind") == "view_as"][-1:])
access.set_provider(provider, "test-account-view", kinds=[k for k in KINDS if k != "view_as"])
check("2. a provider that did not declare it: no", not access.view_allowed("lan", "vy"))
access.set_provider(provider, "test-account-view", kinds=KINDS)
check("2. the principal of a view is the account's, never the owner's",
      identity.view("vy", "owner") == identity.Principal("vy", "", viewer="owner")
      and identity.view("owner", "lan") == identity.NOBODY and identity.view("vy", "vy") == identity.NOBODY)
r, _ = begin(vy, "nam")
check("2. staff cannot open a colleague's screen", r.status_code == 404 and not account_view._VIEWS, r.text[:200])
r, _ = begin(lan, "nam")
check("2. an administrator not one outside its brain", r.status_code == 404, r.text[:200])
r2, _ = begin(lan, "nobody-here")
check("2. the same answer as for a name that does not exist", r2.status_code == 404 and r2.json() == r.json(), r2.text[:200])
r, _ = begin(lan, "owner")
check("2. nor the owner's", r.status_code == 404, r.text[:200])
r = TestClient(main.app).post("/view/start", json={"user_id": "vy"}, headers=H)
check("2. nor without a sign-in", r.status_code == 401, r.text[:200])

# ---------------------------------------------------------------- 3. the view
cookie = owner.cookies.get("javis_session")
r, vid = begin(owner, "vy", "Nhân viên")
check("3. the owner opens a person's screen", r.status_code == 200 and vid, r.text[:300])
check("3. what the page is told", r.json()["view"] == {"id": vid, "user": "vy", "name": "Vy", "test": False, "label": "Nhân viên"},
      r.json())
check("3. same cookie, nobody signed out", owner.cookies.get("javis_session") == cookie and "set-cookie" not in r.headers)
st = owner.get("/auth/status", headers=H).json()
check("3. the browser is that account's", (st["user"], st["authed"], st["view"]["id"]) == ("vy", True, vid), st)
page = owner.get("/", headers=H)
fresh = json.loads(re.search(r'id="javis-fresh" type="application/json">(.*?)</script>', page.text, re.S).group(1))
check("3. the page is a member's and names the view", fresh.get("member") is True and fresh.get("view", {}).get("id") == vid
      and page.headers.get("x-javis-member") == "1", {k: fresh.get(k) for k in ("member", "view")})
check("3. its pages answer as the account's", owner.get("/me/prefs", headers=H).json().get("name") == "Vy")
for path in ("/sessions", "/settings", "/auth/tokens", "/logins", "/files/list"):
    r = owner.get(path, headers=H)
    check(f"3. the owner's own {path} is closed meanwhile", r.status_code == 403, r.status_code)
r, _ = begin(owner, "nam")
check("3. no second view from inside one", r.status_code in (403, 409), r.text[:200])
r = owner.post("/view/start", json={"user_id": "nam"}, headers=seen(vid))
check("3. ... nor from its page", r.status_code == 403 and r.json().get("blocked") == "view", r.text[:200])
check("3. other browsers of the owner see nothing of it", session_for("Quy", "matkhau-chu-1").get("/auth/status", headers=H).json()["user"] == "owner")
r = owner.post("/auth/logout", headers=seen(vid))
check("3. signing out on the person's page signs nobody out", r.status_code == 403 and r.json()["blocked"] == "view"
      and c.valid_session(cookie), r.text[:200])
r = owner.post("/view/stop", headers=H)
check("3. one call gives the screen back", r.json() == {"ok": True, "was": "vy"}, r.text)
st = owner.get("/auth/status", headers=H).json()
check("3. ... to the owner, still signed in", st["user"] == "owner" and "view" not in st, st)
check("3. the owner's routes are open again", owner.get("/sessions", headers=H).status_code == 200)
check("3. ending it twice changes nothing", owner.post("/view/stop", headers=H).json() == {"ok": True, "was": ""})


def over(why, act, undo=lambda: None):
    cl = session_for("lan", "matkhau-lan-1")
    got, v = begin(cl, "vy")
    assert v, got.text
    act(cl)
    tok = cl.cookies.get("javis_session") or ""
    check(f"3. it ends {why}", account_view.current(tok) is None and not [x for x in account_view._VIEWS.values() if x.id == v])
    undo()


def age(field, by):
    def act(_cl):
        for x in account_view._VIEWS.values():
            setattr(x, field, time.time() - by)
    return act


over("when the viewer signs out", lambda cl: cl.post("/auth/logout", headers=H))
over("after an idle hour", age("last", account_view.IDLE_S + 1))
over("after eight hours", age("started", account_view.MAX_S + 1))
over("when the right to look is taken away", lambda cl: VIEWS["lan"].discard("vy"), lambda: VIEWS["lan"].add("vy"))
over("when the account is locked", lambda cl: accounts.set_status("vy", "locked"), lambda: accounts.set_status("vy", "active"))
over("when the viewer is locked", lambda cl: accounts.set_status("lan", "locked"), lambda: accounts.set_status("lan", "active"))
vy, lan = session_for("vy", "matkhau-vy-1"), session_for("lan", "matkhau-lan-1")
accounts.create("tam2", "Tam hai", "matkhau-tam-2")
VIEWS["lan"].add("tam2")
r, v2 = begin(lan, "tam2")
accounts.remove("tam2")
accounts.create("tam2", "Người khác", "matkhau-tam-3")
check("3. it ends when the account is removed and made again", v2 and account_view.current(lan.cookies.get("javis_session")) is None)
accounts.remove("tam2")
r, v2 = begin(lan, "vy")
check("3. an account cannot look while the provider is gone",
      (access.clear_provider(), account_view.current(lan.cookies.get("javis_session")))[1] is None)
access.set_provider(provider, "test-account-view", kinds=KINDS)

# ---------------------------------------------------------------- 4. every member route, for real, in a view of a person
r, vid = begin(owner, "vy")
FILL = {"agent_key": "tro-ly", "file_id": "f1", "name": "a.png", "message_id": "1", "user_id": "vy", "bot_id": "b1", "session_id": "s1", "conv_id": "1", "team_id": "t1", "account_id": "a1",
        "conn_id": "c1", "op": "new"}


def state_of():
    """Every file of the state folder but logs and caches, to see that a held request wrote nothing."""
    out = {}
    for p in sorted(_STATE.rglob("*")):
        if p.is_file() and not re.search(r"security|\.log|usage|-wal$|-shm$|sessions_meta|\.lock$|brains\.json$", p.name):
            out[str(p.relative_to(_STATE))] = p.read_bytes()
    return out


before = state_of()
for key, what in sorted(account_view.ROUTES.items()):
    method, tpl = key.split(" ", 1)
    if method == access.SOCKET:
        continue
    path = re.sub(r"\{(\w+)\}", lambda m: FILL[m.group(1)], tpl)
    if key == "GET /upload/raw":
        path += "?name=x.png"
    elif key == "GET /files/raw":
        path += "?path=x.png"
    r = owner.request(method, path, headers=seen(vid), **({"json": {}} if method != "GET" else {}))
    body = r.json() if "json" in (r.headers.get("content-type") or "") else {}
    if what in (account_view.LOOK, account_view.TRY):
        check(f"4. {key} reaches its route", body.get("blocked") != "view", (r.status_code, r.text[:200]))
        check(f"4. {key} is not an error of the server", r.status_code < 500, (r.status_code, r.text[:200]))
    elif what == account_view.QUIET:
        check(f"4. {key} is answered and left alone", r.status_code == 200 and body.get("held") == "view", r.text[:200])
    else:
        check(f"4. {key} is held back", r.status_code == 403 and body.get("blocked") == "view" and "Vy" in body.get("error", ""),
              (r.status_code, r.text[:200]))
made = [r["id"] for r in owner.get("/me/sessions", headers=seen(vid)).json()["sessions"]]
after = state_of()
changed = [k for k in after if before.get(k) != after[k] and "sessions" not in k]
check("4. nothing but the viewer's own test chat was written", not changed, changed)
for slug in ("/ext/some-pack/page", "/ext/some-pack"):
    r = owner.post(slug, json={}, headers=seen(vid))
    check(f"4. writing on a plugin's page is held: {slug}", r.status_code == 403 and r.json().get("blocked") == "view", r.text[:200])
    r = owner.post(slug, json={}, headers=H)            # a plugin's own page sends by itself and names no view
    check(f"4. ... also when its page names none: {slug}", r.status_code == 403 and r.json().get("blocked") == "view", r.text[:200])
owner.post("/view/stop", headers=H)

# ---------------------------------------------------------------- 5. two tabs, one cookie
r = owner.post("/me/tasks/new", json={"title": "x"}, headers=seen(vid))
check("5. a page left open after the view ended changes nothing", r.status_code == 409 and r.json()["blocked"] == "view_changed", r.text[:200])
r = owner.get("/me/sessions", headers=seen(vid))
check("5. ... and reads nothing", r.status_code == 409, r.text[:200])
r, vid = begin(owner, "vy")
r = owner.post("/team-tasks/give", json={}, headers=H)
check("5. the owner's own page, still open, changes nothing meanwhile", r.status_code == 409, (r.status_code, r.text[:200]))
r = owner.post("/me/sessions/new", json={}, headers=seen("another-view"))
check("5. nor a page of another view", r.status_code == 409, r.text[:200])


def handshake(cl, path):
    try:
        with cl.websocket_connect(path, headers={"origin": "http://localhost", **H}) as ws:
            return ws.receive_json()
    except Exception as e:  # noqa: BLE001
        return {"refused": type(e).__name__}


check("5. the page's socket opens", handshake(owner, f"/ws?view={vid}").get("type") == "hello")
check("5. the owner's old tab does not", "refused" in handshake(owner, "/ws"))
check("5. nor one of another view", "refused" in handshake(owner, "/ws?view=nope"))
for path in ("/terminal/ws", "/browser/ws"):
    check(f"5. the owner's {path} is shut meanwhile", "refused" in handshake(owner, path + f"?view={vid}"))
closed = []
real_close = session_sockets.close_key
session_sockets.close_key = lambda key: closed.append(key) or real_close(key)
owner.post("/view/stop", headers=H)
check("5. a page of the person's does not open after it ended", "refused" in handshake(owner, f"/ws?view={vid}"))
check("5. the owner's socket opens again", handshake(owner, "/ws").get("type") == "hello")
r, vid = begin(owner, "vy")
owner.post("/view/stop", headers=H)
session_sockets.close_key = real_close
check("5. the session's sockets close when it begins and when it ends", len(closed) == 3 and len(set(closed)) == 1, closed)


async def closes():
    sent, gate = [], asyncio.Event()
    key = {"k": "K1"}

    async def app(scope, receive, send):
        await send({"type": "websocket.accept"})
        gate.set()
        sent.append((await receive()).get("code"))
    s = session_sockets.SessionSockets(app, lambda c_: key["k"], lambda k: True)

    async def rx():
        await asyncio.sleep(30)

    async def tx(m):
        sent.append(m["type"])
    task = asyncio.ensure_future(s({"type": "websocket", "headers": [], "path": "/ws"}, rx, tx))
    await gate.wait()
    n = session_sockets.close_key("K2"), session_sockets.close_key("K1")
    await asyncio.wait_for(task, 5)
    return n, sent


n, sent = asyncio.run(closes())
check("5. close_key closes that session's connections and no other", n == (0, 1) and 1008 in sent, (n, sent))

# ---------------------------------------------------------------- 6. an administrator: the narrower of both


def as_view(uid, viewer, fn, turn=False):
    p = identity.view(uid, viewer, "session")
    if turn:
        t = turn_context.make("dashboard", chat_id="x", la_chu=False, session_id="x")
        identity.stamp_turn(t, p)
        tok = turn_context.bind(t)
        try:
            return fn()
        finally:
            turn_context.reset(tok)
    tok = identity.bind_connection(p)
    try:
        return fn()
    finally:
        identity.reset_connection(tok)


check("6. the owner sees what the person sees", as_view("vy", "owner", lambda: access.brain_allowed("vy", "Kho")))
check("6. an administrator only what both may open", as_view("vy", "lan", lambda: (
    access.brain_allowed("vy", "Shop"), access.brain_allowed("vy", "Kho"))) == (True, False))
check("6. the person's own page is not narrowed", access.brain_allowed("vy", "Kho"))
check("6. customers' chats", as_view("vy", "lan", lambda: access.inbox_levels("vy", ["zalo:1", "zalo:2"])) == {"zalo:1": "reply"}
      and as_view("vy", "lan", lambda: access.inbox_level("vy", "zalo:2")) == "")
check("6. connections", as_view("vy", "lan", lambda: access.connection_level("vy", "c1")) == "readonly"
      and as_view("vy", "owner", lambda: access.connection_level("vy", "c1")) == "full")
check("6. models", as_view("vy", "lan", lambda: list(access.models_allowed("vy", "openai", ["m1", "m2"]))) == ["m1"]
      and as_view("vy", "owner", lambda: list(access.models_allowed("vy", "openai", ["m1", "m2"]))) == ["m1", "m2"])
check("6. spending", as_view("vy", "lan", lambda: access.spend_limit("vy")) == 2 and access.spend_limit("vy") == 5)
ROUTE_NO = set()
real_provider = provider
access.set_provider(lambda q: False if q.get("kind") == "route" and (q["user_id"], q["path"]) in ROUTE_NO else real_provider(q),
                    "test-account-view", kinds=KINDS)
r, lv = begin(lan, "vy")
check("6. an administrator opens the screen", lv, r.text[:200])
names = [b["name"] for b in lan.get("/me/brains", headers=seen(lv)).json()["brains"]]
check("6. ... and finds only the brains both have", names == ["Shop"], names)
ROUTE_NO.add(("lan", "/ext/some-pack/secret"))
check("6. a plugin's page closed to the viewer stays closed", lan.get("/ext/some-pack/secret", headers=seen(lv)).status_code == 403)
ROUTE_NO.add(("lan", "/me/teams"))
check("6. and so does a route", lan.get("/me/teams", headers=seen(lv)).status_code == 403)
ROUTE_NO.clear()
lan.post("/view/stop", headers=H)
check("6. an error while narrowing gives nothing", (access.set_provider(
    lambda q: 1 / 0 if q["user_id"] == "lan" else real_provider(q), "test-account-view", kinds=KINDS),
    as_view("vy", "lan", lambda: (access.brain_allowed("vy", "Shop"), access.connection_level("vy", "c1"),
                                  access.inbox_levels("vy", ["zalo:1"]))))[1] == (False, "", {}))
access.set_provider(provider, "test-account-view", kinds=KINDS)

# ---------------------------------------------------------------- 7. test chats
store = main.get_store()
real_chat = store.create_session(brain=main._brain_key(str(_BRAINS / "Shop")), engine="", user_id="vy", session_id="vychat1",
                                 title="Chuyện của Vy")
store.append_message("vychat1", "user", "cau hoi cua vy")
kho_chat = store.create_session(brain=main._brain_key(str(_BRAINS / "Kho")), engine="", user_id="vy", session_id="vychat2")
RUNS = []


def engine(path):
    async def fake(*a, **kw):
        turn = turn_context.current() or {}
        RUNS.append({"path": path, "turn": turn, "mode": kw.get("muc_quyen") or kw.get("mode"),
                     "tools": sorted((a[6] or {}).keys()) if path == "bot" else [],
                     "write": access.brain_writable("vy", "Shop"), "level": access.connection_level(turn["user_id"], "c1"),
                     "inbox": access.inbox_level(turn["user_id"], "zalo:1"), "who": usage_store.who(),
                     "bg": access.background_level(turn["user_id"]), "messages": a[3] if path == "bot" else []})
        yield {"type": "text", "content": "xin chao"}
        yield {"type": "final", "content": "xin chao"}
    return fake


main._bot_stream_co_tool = engine("bot")
main._chat_provider = lambda mcfg: ("openrouter", "api", "key-123", "some/model")
main.vision_input.attach_upload_images = lambda messages, own: (messages, False)


def say(cl, vid_, text, sid="", brain=""):
    out = []
    with cl.websocket_connect(f"/ws?view={vid_}" if vid_ else "/ws", headers={"origin": "http://localhost", **H}) as ws:
        out.append(ws.receive_json())
        ws.send_json({"message": text, "session_id": sid, "client_msg_id": "m" + str(len(RUNS)) + text[:3], "brain": brain})
        while out[-1].get("type") != "turn_done":
            out.append(ws.receive_json())
    return out


r, vid = begin(owner, "vy")
got = say(owner, vid, "thu xem", "trychat1", str(_BRAINS / "Shop"))
check("7. a test chat answers", [f for f in got if f.get("type") == "response" and f["content"] == "xin chao"], got)
run = RUNS[-1] if RUNS else {"turn": {}, "who": {}, "messages": [{"content": ""}]}
check("7. the turn runs as the person, seen by the owner", (run["turn"].get("user_id"), run["turn"].get("viewer"),
                                                           run["turn"].get("la_chu")) == ("vy", "owner", False), run["turn"])
check("7. at the hub's reading level", run["turn"].get("hub_mode") == "suggest" and run["mode"] == "suggest", run)
check("7. it writes nowhere and reaches nobody", (run["write"], run["level"], run["inbox"], run["bg"]) == (False, "readonly", "view", ""), run)
check("7. the cost is the viewer's", run["who"].get("user") == "owner", run["who"])
check("7. the model knows it is a try-out", "TRY-OUT" in run["messages"][0]["content"])
check("7. the chat is nobody's account", accounts.get(store.session_user("trychat1")) is None
      and store.session_user("trychat1").startswith(accounts.VIEW_PREFIX), store.session_user("trychat1"))
rows = owner.get("/me/sessions", headers=seen(vid)).json()["sessions"]
check("7. the viewer sees the person's chats and its own test chat, told apart",
      {(s["id"], s.get("tried", False)) for s in rows if s["id"] in ("vychat1", "vychat2", "trychat1")}
      == {("vychat1", False), ("vychat2", False), ("trychat1", True)}, rows)
check("7. the test chat opens and is marked", owner.get("/me/sessions/trychat1", headers=seen(vid)).json().get("tried") is True)
check("7. the person's chat opens to be read", owner.get("/me/sessions/vychat1", headers=seen(vid)).json()["messages"][0]["content"] == "cau hoi cua vy")
got = say(owner, vid, "chen vao", "vychat1")
check("7. nobody writes in the person's own chat", [f for f in got if f.get("type") == "error"]
      and store.count_messages("vychat1") == 1, got)
for op in ("rename", "delete"):
    r = owner.post(f"/me/sessions/vychat1/{op}", json={"title": "x"}, headers=seen(vid))
    check(f"7. nor does {op}", r.status_code == 403 and r.json().get("blocked") == "view" and store.get_session("vychat1")["title"] == "Chuyện của Vy", r.text[:200])
check("7. a chat that is nobody's stays unknown", owner.post("/me/sessions/none/delete", json={}, headers=seen(vid)).status_code == 404)
owner.post("/view/stop", headers=H)
mine = [s["id"] for s in vy.get("/me/sessions", headers=H).json()["sessions"]]
check("7. the person never sees the test chat", "trychat1" not in mine and "vychat1" in mine, mine)
check("7. ... nor can it open it", vy.get("/me/sessions/trychat1", headers=H).status_code == 404)
got = say(vy, "", "vao thu", "trychat1")
check("7. ... nor write in it", [f for f in got if f.get("type") == "error"], got)
r, lv = begin(lan, "vy")
rows = lan.get("/me/sessions", headers=seen(lv)).json()["sessions"]
check("7. another viewer does not see it either", "trychat1" not in [s["id"] for s in rows], rows)
check("7. a chat in a brain the administrator has not is not there", [s["id"] for s in rows] == ["vychat1"], rows)
check("7. ... and does not open", lan.get("/me/sessions/vychat2", headers=seen(lv)).status_code == 404)
check("7. while the owner may read it", (owner.post("/view/start", json={"user_id": "vy"}, headers=H).json()["ok"],
                                        owner.get("/me/sessions/vychat2", headers=H).status_code)[1] == 200)
owner.post("/view/stop", headers=H)
r = lan.post("/me/sessions/new", json={}, headers=seen(lv))
check("7. an administrator's test chat opens on a brain both have", r.status_code == 200 and r.json()["brain_name"] == "Shop", r.text[:300])
got = say(lan, lv, "thu", r.json().get("id", ""))
check("7. ... and costs the administrator", RUNS[-1]["who"].get("user") == "lan" and RUNS[-1]["level"] == "readonly", RUNS[-1])
lan.post("/view/stop", headers=H)
check("7. the person's chats are untouched by a view", say(vy, "", "that", "vychat3", str(_BRAINS / "Shop"))[-1]["type"] == "turn_done"
      and store.session_user("vychat3") == "vy" and RUNS[-1]["turn"].get("viewer") is None and RUNS[-1]["mode"] == "full"
      and RUNS[-1]["who"].get("user") == "vy", RUNS[-1])
for holder, want in (("owner", True), ("vy", False)):
    check(f"7. an AI account {holder} signed in", as_view("vy", "owner", lambda: access.ai_account_allowed(
        "vy", "use", provider="openrouter", account="main", holder=holder, added_at=1), turn=True) is want)
check("7. no sign-in in the person's name", not as_view("vy", "owner", lambda: access.ai_account_allowed("vy", "add", provider="anthropic-cli")))
check("7. the person's own turn keeps its account", access.ai_account_allowed("vy", "use", provider="openrouter", account="main", holder="vy", added_at=1))
lane = store.session_user("trychat1")
try:
    accounts.create(lane, "x")
    check("7. an account can never take a test chat's id", False)
except accounts.AccountError as e:
    check("7. an account can never take a test chat's id", e.code == "bad_id")

# ---------------------------------------------------------------- 8. what a person keeps private
feature = main.member_tasks_feature
for title, extra in (("viec chung", {}), ("kham benh", {"private": True}), ("uong nuoc", {"habit": {"goal": 1}, "repeat": {"unit": "day", "n": 1}})):
    asyncio.run(feature.own_op("new", "vy", {"title": title, **extra}))
asyncio.run(feature.board_op("give", "owner", {"people": ["vy"], "title": "viec duoc giao", "gift": "g-1", "key": "g-1"}))
inbox.add("Nhắc: kham benh", kind="report", source="mytask", user_id="vy", dedup="mtask:own:task:m_abcdef12:2026-12-31")
inbox.add("Tin cu: kham benh", kind="report", source="mytask", user_id="vy", dedup="mtask:task:m_abcdef12:2026-12-31")
inbox.add("Viec moi duoc giao", kind="report", source="mytask", user_id="vy", dedup="mtask:m_abcdef12:give:1")
r, vid = begin(owner, "vy")
raw = owner.get("/me/tasks", headers=seen(vid)).text
check("8. private tasks and habits are not on the page", "viec chung" in raw and "kham benh" not in raw and "uong nuoc" not in raw, raw[:300])
raw = owner.get("/me/inbox", headers=seen(vid)).text
check("8. nor in the bell", "Viec moi duoc giao" in raw and "kham benh" not in raw, raw[:400])
seen_at = [t.get("seen_at") for t in feature._load("vy")["tasks"] if t.get("given")]
check("8. looking does not mark a given task as seen", seen_at and not any(seen_at), seen_at)
owner.post("/me/inbox/read", json={"all": True}, headers=seen(vid))
check("8. nor a notice as read", inbox.so_chua_doc("vy") >= 3)
owner.post("/view/stop", headers=H)
raw = vy.get("/me/tasks", headers=H).text
check("8. the person still sees all of it", "kham benh" in raw and "uong nuoc" in raw)

# ---------------------------------------------------------------- 8b. the person's own Sub Brain
# Where their chats are: part of the screen, to be read, and open to the viewer nowhere else.
import own_sub_brain  # noqa: E402
OWN = own_sub_brain.create("vy", "Shop", "Vy")["folder"]
OWN_NAM = own_sub_brain.create("nam", "Kho", "Nam")["folder"]
store.create_session(brain=main._brain_key(str(_BRAINS / OWN)), engine="", user_id="vy", session_id="vyown")
store.append_message("vyown", "user", "trong bo nao rieng")
check("8b. it opens with their screen", as_view("vy", "lan", lambda: access.brain_allowed("vy", OWN)))
check("8b. ... to read: a turn there writes nothing", not as_view("vy", "lan", lambda: access.brain_writable("vy", OWN), turn=True))
check("8b. ... and stays closed to the viewer outside the view", not access.brain_allowed("lan", OWN)
      and not access.brain_writable("lan", OWN))
check("8b. somebody else's stays closed in it", not as_view("vy", "lan", lambda: access.brain_allowed("vy", OWN_NAM))
      and not as_view("vy", "owner", lambda: access.brain_allowed("vy", OWN_NAM)))
check("8b. a viewer who may not look at that person reads nothing of it", not as_view("nam", "lan", lambda: access.brain_allowed("nam", OWN_NAM)))
r, lv = begin(lan, "vy")
check("8b. the administrator finds it in the list", lv and OWN in [b["name"] for b in lan.get("/me/brains", headers=seen(lv)).json()["brains"]], r.text[:200])
check("8b. ... with the chats in it", lan.get("/me/sessions/vyown", headers=seen(lv)).status_code == 200)
lan.post("/view/stop", headers=H)
check("8b. and nothing of it once the view is over", lan.get("/me/sessions/vyown", headers=H).status_code == 404
      and OWN not in [b["name"] for b in lan.get("/me/brains", headers=H).json()["brains"]])

# A team chat holds other people's words: an administrator reads there only what it is in itself.
(_BRAINS / "Shop" / "agents").mkdir(parents=True, exist_ok=True)
(_BRAINS / "Shop" / "agents" / "tro-ly.md").write_text("---\nname: Trợ lý\ndescription: x\n---\nTrả lời ngắn.\n", encoding="utf-8")
r = owner.post("/teams", params={"brain": str(_BRAINS / "Shop")}, headers=H, json={"name": "Ca sáng", "members": ["tro-ly"],
                                                                                    "leader_slug": "tro-ly"})
tid = (r.json().get("team") or {}).get("team_id") or ""
owner.post(f"/teams/{tid}/people", params={"brain": str(_BRAINS / "Shop")}, headers=H, json={"user_id": "vy"})


def teams_seen(cl):
    return ([t["team_id"] for t in cl.get("/me/teams", headers=H).json().get("teams", [])],
            cl.get(f"/me/teams/{tid}/messages", headers=H).status_code)


check("8c. the person has a team", bool(tid) and teams_seen(vy) == ([tid], 200), (r.text[:300], teams_seen(vy)))
r, lv = begin(lan, "vy")
check("8c. an administrator outside it does not read it", teams_seen(lan) == ([], 404), teams_seen(lan))
said = lambda cl: [x.get("content") for x in cl.get(f"/me/teams/{tid}/messages", headers=H).json().get("messages") or []]  # noqa: E731
vy.post(f"/me/teams/{tid}/messages", headers=H, json={"text": "Trước khi Lan vào", "client_msg_id": "m1"})
time.sleep(0.05)
owner.post(f"/teams/{tid}/people", params={"brain": str(_BRAINS / "Shop")}, headers=H, json={"user_id": "lan"})
check("8c. one who is in it does", teams_seen(lan) == ([tid], 200), teams_seen(lan))
vy.post(f"/me/teams/{tid}/messages", headers=H, json={"text": "Sau khi Lan vào", "client_msg_id": "m2"})
check("8c. ... from when both were in it", said(vy)[-2:] == ["Trước khi Lan vào", "Sau khi Lan vào"]
      and said(lan)[-1:] == ["Sau khi Lan vào"] and "Trước khi Lan vào" not in said(lan), (said(vy), said(lan)))
lan.post("/view/stop", headers=H)
begin(owner, "vy")
check("8c. and the owner does", teams_seen(owner) == ([tid], 200), teams_seen(owner))
owner.post("/view/stop", headers=H)

# ---------------------------------------------------------------- 9. a test account
check("9. it is marked, and only it", accounts.get("thu")["test"] is True and "test" not in accounts.get("vy"))
for name, act in (("a password", lambda: accounts.set_password("thu", "matkhau-thu-1")),
                  ("a temporary password", lambda: accounts.set_temporary_password("thu", "matkhau-thu-1")),
                  ("a password when it is made", lambda: accounts.create("thu9", "x", "matkhau-thu-1", test=True)),
                  ("an invite link", lambda: invites.create("thu"))):
    try:
        act()
        check(f"9. it never gets {name}", False)
    except (accounts.AccountError, invites.InviteError):
        check(f"9. it never gets {name}", True)
rec = json.loads(accounts.path().read_text(encoding="utf-8"))
h, s = c.hash_password("matkhau-thu-1")
for row in rec["accounts"]:
    if row["id"] == "thu":
        row.update(password_hash=h, salt=s)
accounts.path().write_text(json.dumps(rec), encoding="utf-8")
accounts.forget()
check("9. not even through the file", accounts.sign_in("thu", "matkhau-thu-1") == "")
r, tv = begin(lan, "thu", "Nhân viên")
check("9. an administrator uses it too", r.json()["view"]["test"] is True, r.text[:200])
r = lan.post("/me/tasks/new", json={"title": "viec thu"}, headers=seen(tv))
check("9. its own things change for real", r.status_code == 200 and "viec thu" in lan.get("/me/tasks", headers=seen(tv)).text, r.text[:200])
got = say(lan, tv, "chat that", "thuchat", str(_BRAINS / "Shop"))
check("9. its chats are its own", store.session_user("thuchat") == "thu" and RUNS[-1]["mode"] == "full", RUNS[-1])
check("9. customers never hear from its chat", RUNS[-1]["inbox"] == "view" and RUNS[-1]["level"] in ("readonly", "safe"), RUNS[-1])
for key, what in sorted(account_view.ROUTES.items()):
    if what in account_view.KEPT:
        method, tpl = key.split(" ", 1)
        path = re.sub(r"\{(\w+)\}", lambda m: FILL[m.group(1)], tpl)
        r = lan.request(method, path, headers=seen(tv), **({"json": {}} if method != "GET" else {}))
        check(f"9. {key} is held for it too", r.status_code == 403 and r.json().get("blocked") == "view", (r.status_code, r.text[:200]))
lan.post("/view/stop", headers=H)


def later(fn, uid="thu"):
    """What a background run of the account may do: a turn with no viewer at all."""
    t = turn_context.make("background")
    t["la_chu"] = False
    identity.stamp_turn(t, identity.user(uid, "system"))
    tok = turn_context.bind(t)
    try:
        return fn()
    finally:
        turn_context.reset(tok)


check("9. nor from work that runs later", later(lambda: (access.connection_level("thu", "c1"), access.inbox_level("thu", "zalo:1"),
                                                       access.inbox_levels("thu", ["zalo:1"]))) == ("safe", "view", {"zalo:1": "view"}))
check("9. a real account's later work is as it was", later(lambda: (access.connection_level("vy", "c1"), access.inbox_level("vy", "zalo:1")), "vy") == ("full", "reply"))
sent = []


async def fake_route(*a, **k):
    sent.append(a)
    return "ok"

real_call = mcp_hub.mcp_client.call_route
mcp_hub.mcp_client.call_route = fake_route
conn = {"id": "c1", "connector_id": "my-own", "label": "Shop", "perm": "full"}
for uid, want in (("thu", 0), ("vy", 1)):
    sent.clear()
    call = mcp_hub._guard({"conn": conn, "tool": "send_message", "spec": {}}, "x__send_message", "full")
    out = later(lambda: asyncio.run(call({"text": "hi"})), uid)
    check(f"9. a send tool nobody described, from {uid}", len(sent) == want, (out, sent))
mcp_hub.mcp_client.call_route = real_call

# ---------------------------------------------------------------- 10. who is told
bell = [i for i in inbox.danh_sach(100, user="vy") if i.get("source") == "view_as"]
check("10. the person is told once an hour about each viewer", len(bell) == 2, [i["title"] for i in bell])
texts = " | ".join(i["title"] + " " + i["body"] for i in bell)
check("10. by name: the owner, and the administrator", "The owner opened your Javis screen" in texts and "Lan opened your Javis screen" in texts, texts)
check("10. in Vietnamese", view_as.notice_text("vy", 0, "lan", True)[1] and True)
import user_prefs           # noqa: E402
user_prefs.update("vy", user_prefs.clean({"ui_lang": "vi"}))
title, text = view_as.notice_text("vy", 0, "lan", True)
check("10. ... names the administrator, not the owner", title == "Lan đã mở màn hình Javis của bạn" and "Chủ máy" not in text, (title, text))
title, text = view_as.notice_text("vy", 0)
check("10. ... and the owner's own page keeps its words", title == "Chủ máy đã xem cuộc trò chuyện của bạn", title)
check("10. a test account is told nothing", not [i for i in inbox.danh_sach(100, user="thu") if i.get("source") == "view_as"])
log = [e for e in security_log.recent(500) if e["event"] == "viewed_as"]
details = [(e["user"], e["detail"]) for e in log]
check("10. the log keeps the start, the end and every chat", ("vy", "owner read screen") in details and ("vy", "owner read screen closed") in details
      and ("vy", "owner read chat:vychat1") in details and ("vy", "lan read screen") in details and ("thu", "lan read screen") in details, details[:12])
check("10. not the viewer's own test chat", not [d for _, d in details if "trychat1" in d])
gone = store.session_ids_of_user("vy")
accounts.remove("vy")
left = [u for u in {store.session_user(x) for x in gone} if u.startswith(accounts.REMOVED_PREFIX)]
check("10. a removed account's chats open for the owner alone", left and owner.get(f"/accounts/{left[0]}/sessions", headers=H).json().get("sessions")
      and lan.get(f"/accounts/{left[0]}/sessions", headers=H).status_code == 403, left)
check("10. ... and what was tried out on its screen is deleted", store.get_session("trychat1") is None)

# ---------------------------------------------------------------- 11. nobody else on the install
account_view.forget()
for uid in ("nam", "lan", "tam", "thu"):
    accounts.remove(uid)
access.clear_provider()
ASKED.clear()
check("11. the owner's answers", access.connection_level("owner", "x") == "full" and access.brain_allowed("owner", "Any")
      and access.spend_limit("owner") is None and not ASKED)
st = owner.get("/auth/status", headers=H).json()
check("11. the page is told nothing new", "view" not in st and "view" not in json.loads(re.search(
    r'id="javis-fresh" type="application/json">(.*?)</script>', owner.get("/", headers=H).text, re.S).group(1)))
check("11. no view is looked up", account_view.current(owner.cookies.get("javis_session")) is None and account_view._VIEWS == {})

print("ALL OK" if not _fails else f"FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
