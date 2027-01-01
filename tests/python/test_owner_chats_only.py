"""The owner's chat page holds the owner's chats, and nothing of another account's (2026-12-31).

    python tests/run.py owner_chats_only      (no network)

A chat of a signed-in account sits on the owner's own channels, often in the same brain. It showed in the owner's
history, search, unread dots and projects with nothing saying whose it was, and a message typed there ran an owner's
turn in it. Reading a person's chats has its own place, the read-only viewer (routes/view_as.py).

1. The store: no list, count or search of the owner's returns a chat of another account, on any channel, a removed
   account's included. The account's own page still has them all.
2. Without accounts nothing changes: the queries are the ones from before, and the rule would change no answer.
3. The routes: every route under /sessions/{session_id} answers 404 with the code `other_account` for such a chat and
   changes nothing in it; the owner's chats and unknown ids answer as before; the account's own routes still work; a chat
   of an account is never shared by link. New routes there are covered because the check sits in front of them all.
4. The owner's socket writes nothing into such a chat, starts no turn and hands the words back; a voice call does not
   open on one; an owner's turn cut there by a restart does not run again.
5. The Javis Core chat of a brain is the owner's even when an account was acting when it was made.
6. A chatbot's chat with a customer, a team chat and a Javis Core chat are no account's: never stored in the name of
   one that was acting, and the ones that were come back to the owner at the next start.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-owner-chats-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
os.environ["JAVIS_INSTALL_PING_URL"] = ""
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from fastapi import WebSocketDisconnect        # noqa: E402
from fastapi.testclient import TestClient      # noqa: E402
import access            # noqa: E402
import accounts          # noqa: E402
import chat_owner        # noqa: E402
import config as c       # noqa: E402
import identity          # noqa: E402
import javis_core        # noqa: E402
import main              # noqa: E402
import sessions          # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan Nguyen")
accounts.create("cu", "Người cũ")
access.set_provider(lambda q: True, "test-provider")


def fill(st, who):
    """One chat per case for `who`: {name: id}. Every chat has a question and an unread answer with a word to search."""
    out = {}
    project = st.create_project("Kế hoạch", brain="brain")
    for name, kw in (("web", {}), ("telegram", {"channel": "telegram"}), ("partner", {"channel": "agent:mia"}),
                     ("workflow", {"channel": "workflow:tin"}), ("pinned", {}), ("in_project", {}), ("archived", {}),
                     ("other_brain", {"brain": "/khac"})):
        sid = st.create_session(**{"brain": "brain", "title": f"{who} {name}", "user_id": who, **kw})
        st.append_message(sid, "user", f"banhmi {who}")
        st.append_message(sid, "assistant", f"banhmi cua {who}")
        out[name] = sid
    st.set_pinned(out["pinned"])
    st.set_project(out["in_project"], project)
    st.archive(out["archived"])
    out["project"] = project
    return out


# ---------------------------------------------------------------- 1. the store
st = sessions.SessionStore(Path(_STATE) / "store.db")
own = fill(st, identity.OWNER_ID)
before = {}


def owner_view(s):
    """Everything the owner's pages ask the store for, as plain values."""
    pid = own["project"]
    ids = lambda rows: [r["id"] for r in rows]  # noqa: E731
    return {
        "history": ids(s.list_sessions(brain="brain", unread_first=True)),
        "every brain": ids(s.list_sessions()),
        "every channel": ids(s.list_sessions(channel="*", include_archived=True)),
        "self-learning": ids(s.list_sessions(channel="owner")),
        "partner": ids(s.list_sessions(channel="agent:mia", also_channels=["telegram"])),
        "project": ids(s.list_sessions(project=pid)),
        "no project": ids(s.list_sessions(project="none")),
        "archived": ids(s.list_sessions(archived_only=True)),
        "archived count": [s.count_archived(), s.count_archived(project="none"), s.count_archived(project=pid)],
        "unread": [s.unread_summary("brain"), s.count_unread("brain"), s.count_unread("brain", project="none"),
                   s.channel_unread("brain")],
        "projects": [(p["id"], p["session_count"], p["unread_count"], p["total_count"])
                     for p in s.list_projects("brain") if p["id"] == pid],
        "search": sorted({r["session_id"] for r in s.search("banhmi", limit=200)}),
        "partner search": sorted({r["session_id"] for r in s.search("banhmi", limit=200, channel="agent:mia")}),
        "open brain": s.brain_gan_nhat(),
    }


before = owner_view(st)
check("1. the owner's own chats are there (control)", own["web"] in before["history"] and own["pinned"] in before["history"]
      and own["archived"] in before["archived"] and own["in_project"] in before["project"]
      and own["partner"] in before["partner"] and len(before["search"]) == 8 and before["unread"][1] > 0, before)

# 2. no accounts: the rule is left out of the queries, and putting it in changes no answer
check("2. with no chat of an account the queries carry no rule", st._owners_only() == "1 = 1")
st._owners_only = lambda: sessions.OWNERS_CHAT_SQL
forced = owner_view(st)
del st._owners_only
check("2. with the rule the answers are the same", forced == before, (forced, before))

lan, gone = fill(st, "lan"), fill(st, "cu")
st.set_project(lan["web"], own["project"])          # filed into the owner's project before this rule
st.detach_user("cu", accounts.REMOVED_PREFIX + "0a1b2c3d4e5f")
after = owner_view(st)
for key in before:
    check(f"1. unchanged by two accounts with chats: {key}", after[key] == before[key], (after[key], before[key]))
st._owners_only = lambda: "1 = 1"
check("1. without the rule they would all show (the test can fail)", lan["web"] in owner_view(st)["history"]
      and gone["web"] in owner_view(st)["history"])
del st._owners_only
st._fts_enabled = False
check("1. the search without an index keeps the rule", sorted({r["session_id"] for r in st.search("banhmi", limit=200)})
      == before["search"])
check("1. the account's own page has every chat of its own",
      {s["id"] for s in st.user_sessions_page("lan", limit=100)["sessions"]} == {v for k, v in lan.items() if k != "project"})
st.close()

# ---------------------------------------------------------------- 3. the routes
store = main.get_store()
mine = store.create_session(brain="brain", user_id="owner", title="Của chủ")
store.append_message(mine, "user", "chào")
store.append_message(mine, "assistant", "banhmi của chủ")
hers = store.create_session(brain="brain", user_id="lan", title="Của Lan")
store.append_message(hers, "user", "giá sỉ bao nhiêu")
answer_id = store.append_message(hers, "assistant", "banhmi của Lan")
left = store.create_session(brain="brain", user_id=accounts.REMOVED_PREFIX + "ffff00001111", title="Của người cũ")
store.append_message(left, "user", "tạm biệt")

cl = TestClient(main.app)
OWNER, LAN = c.new_session("", ""), c.new_session("", "", user="lan")


def ask(cookie, method, url, **kw):
    cl.cookies.set("javis_session", cookie)
    return cl.request(method, url, headers={"Origin": "http://testserver", "Host": "testserver"}, **kw)


def frozen():
    row = {k: v for k, v in store.get_session(hers).items()}
    return row, store.count_messages(hers), store.session_user(hers)


state = frozen()
d = ask(OWNER, "GET", "/sessions?brain=brain").json()
check("3. GET /sessions lists the owner's chat only", [s["id"] for s in d["sessions"]] == [mine], d)
d = ask(OWNER, "GET", "/sessions/search?q=banhmi").json()
check("3. so does the search", {r["session_id"] for r in d["results"]} == {mine}, d)
r = ask(OWNER, "GET", f"/sessions/{hers}")
d = r.json()
check("3. opening an account's chat is refused, naming whose it is", r.status_code == 404 and d.get("code") == chat_owner.CODE
      and d.get("error") == "not found" and d.get("account") == {"id": "lan", "name": "Lan Nguyen"}, d)
check("3. nothing of the chat is in the answer", "messages" not in d and "banhmi" not in r.text and "Của Lan" not in r.text, d)
d = ask(OWNER, "GET", f"/sessions/{left}").json()
check("3. a removed account's chat: no id, no name", d.get("code") == chat_owner.CODE
      and d.get("account") == {"id": "", "name": ""}, d)

under = []
for route in main.app.routes:
    path = getattr(route, "path", "")
    if path.startswith("/sessions/{session_id}"):
        for method in sorted((getattr(route, "methods", None) or set()) - {"HEAD", "OPTIONS"}):
            under.append((method, path))
check("3. the routes under a chat are found (control)", len(under) >= 20, len(under))
for method, path in under:
    url = path.replace("{session_id}", hers).replace("{message_id}", str(answer_id or 1))
    url = url.replace("{file_id}", "x").replace("{link_id}", "x").replace("{steer_id}", "1")
    r = ask(OWNER, method, url, **({} if method == "GET" else {"data": {"title": "đổi", "pinned": "1", "text": "x"}}))
    got = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    check(f"3. refused: {method} {path}", r.status_code == 404 and got.get("code") == chat_owner.CODE, (r.status_code, r.text))
check("3. nothing in the chat changed", frozen() == state, (frozen(), state))

r = ask(OWNER, "GET", f"/sessions/{mine}?limit=5")
check("3. the owner's own chat opens as before", r.status_code == 200 and len(r.json()["messages"]) == 2, r.text)
check("3. and renames as before", ask(OWNER, "POST", f"/sessions/{mine}/rename", data={"title": "Tên mới"}).json().get("ok")
      and store.get_session(mine)["title"] == "Tên mới")
r = ask(OWNER, "GET", "/sessions/khong-co-cuoc-nay")
check("3. an unknown id stays a plain not found", r.status_code == 404 and "code" not in r.json(), r.text)
# The page of an account proposes the id of a new chat, and a plain word is a plain id: it must not close an owner's route.
for word in ("search", "new", "unread-summary", "pin-order"):
    store.create_session(brain="/khac", user_id="lan", session_id=word)
check("3. the names in that place still work", ask(OWNER, "GET", "/sessions/unread-summary?brain=brain").status_code == 200
      and ask(OWNER, "GET", "/sessions/search?q=banhmi").status_code == 200)
r = [ask(OWNER, "POST", "/sessions/new", data={"brain": "", "channel": "web"}), ask(OWNER, "POST", "/sessions/pin-order", data={"order": "[]"})]
check("3. the ones that write too", not any((x.json() or {}).get("code") == chat_owner.CODE for x in r), [x.text for x in r])
check("3. a chat named like that is still the account's", ask(OWNER, "GET", "/sessions/search/meta").json().get("code") == chat_owner.CODE)
import project_match     # noqa: E402
r = project_match.assign(store, "brain", lambda a, b: a == b, hers, {"id": "p"}, force=True)
check("3. filing it into a project by its id finds no such chat", r.get("ok") is False and frozen() == state, r)
r = ask(OWNER, "POST", "/share/chat", json={"session_id": hers})
check("3. no public link to an account's chat", r.status_code == 404 and r.json().get("code") == chat_owner.CODE, r.text)
r = ask(LAN, "GET", f"/me/sessions/{hers}")
check("3. the account opens its own chat", r.status_code == 200 and len(r.json().get("messages") or []) == 2, r.text)
check("3. and still has no owner route", ask(LAN, "GET", f"/sessions/{hers}").status_code == 403)
r = ask(OWNER, "GET", "/accounts/lan/sessions")
check("3. the viewer still lists it for the owner", hers in {s["id"] for s in r.json().get("sessions") or []}, r.text)


class BrokenStore:
    def session_user(self, sid):
        raise RuntimeError("database is locked")


check("3. a store that cannot answer closes no chat", chat_owner.refusal(BrokenStore(), "x") is None)


# ---------------------------------------------------------------- 4. the owner's socket
class FakeWS:
    def __init__(self):
        self.inbox = asyncio.Queue()
        self.sent = []

    async def send_text(self, t):
        self.sent.append(json.loads(t))

    async def receive_text(self):
        item = await self.inbox.get()
        if item is None:
            raise WebSocketDisconnect()
        return json.dumps(item)

    async def close(self, code=1000):
        pass

    def of(self, kind):
        return [f for f in self.sent if f.get("type") == kind and f.get("session_id") == hers]


async def until(cond, timeout=5.0):
    end = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < end:
        if cond():
            return True
        await asyncio.sleep(0.01)
    return False


import turn_ledger       # noqa: E402
cut = store.create_session(brain="brain", user_id="lan", title="Lượt dở")
cut_mid = store.append_message(cut, "user", "đang dở")
_boot, turn_ledger.BOOT = turn_ledger.BOOT, "the process before"
turn_ledger.begin(cut, int(cut_mid), "đang dở", "đang dở", "brain")
turn_ledger.BOOT = _boot


def cut_there():
    return [r for r in turn_ledger.rows() if r["session_id"] == cut]


check("4. the cut turn is waiting (control)", len(cut_there()) == 1)


async def socket_scenario():
    ws = FakeWS()
    tok = identity.bind_connection(identity.owner("session"))
    try:
        task = asyncio.ensure_future(main._chat_socket(ws))
    finally:
        identity.reset_connection(tok)
    await until(lambda: [f for f in ws.sent if f.get("type") == "hello"])
    await until(lambda: not cut_there())
    check("4. an owner's turn cut there by a restart is dropped, not run again", not cut_there()
          and main._CHAT_RUNTIME.get_job(cut) is None and store.count_messages(cut) == 1, ws.sent)
    ws.sent.clear()
    await ws.inbox.put({"message": "gõ nhầm chỗ", "session_id": hers, "client_msg_id": "m1", "brain": "brain"})
    await until(lambda: ws.of("turn_done"))
    ack = (ws.of("chat_ack") or [{}])[0]
    check("4. a message typed into an account's chat is handed back", ack.get("rejected") is True
          and ack.get("client_msg_id") == "m1" and ack.get("code") == chat_owner.CODE
          and ack.get("account", {}).get("id") == "lan", ws.sent)
    check("4. an older page reads why and stops waiting", ws.of("error") and "Lan Nguyen" in ws.of("error")[0]["content"]
          and ws.of("turn_done"), ws.sent)
    check("4. no turn runs in it", main._CHAT_RUNTIME.get_job(hers) is None)
    await ws.inbox.put({"action": "steer", "message": "thêm nữa", "session_id": hers, "client_id": "s1"})
    await ws.inbox.put({"action": "ping", "session_id": hers})
    await until(lambda: [f for f in ws.sent if f.get("type") == "pong"])
    check("4. nor does a message sent while one runs", not ws.of("steer_ack"), ws.sent)
    check("4. nothing was written", frozen() == state, (frozen(), state))
    await ws.inbox.put(None)
    await asyncio.gather(task, return_exceptions=True)


asyncio.run(socket_scenario())


class CallWS:
    """A voice call's socket: only what the route does before a provider is dialled."""
    def __init__(self):
        self.sent, self.closed, self.cookies, self.headers = [], False, {"javis_session": OWNER}, {}

    async def accept(self):
        pass

    async def send_text(self, t):
        self.sent.append(json.loads(t))

    async def receive(self):
        raise WebSocketDisconnect()

    async def close(self, code=1000):
        self.closed = True


async def call(sid):
    ws = CallWS()
    try:
        await asyncio.wait_for(main.voice_live_ws(ws, session_id=sid, brain="brain"), 10)
    except Exception as e:  # noqa: BLE001 - the owner's own chat goes on to a provider this test has not
        ws.sent.append({"type": "went on", "content": repr(e)})
    return ws

ws = asyncio.run(call(hers))
check("4. a voice call does not open on it", ws.closed and [f.get("code") for f in ws.sent] == [chat_owner.CODE], ws.sent)
ws = asyncio.run(call(mine))
check("4. on the owner's own chat it goes on", chat_owner.CODE not in [f.get("code") for f in ws.sent], ws.sent)

# ---------------------------------------------------------------- 5. Javis Core
tok = identity.bind_connection(identity.user("lan", "session"))
try:
    core = javis_core.default_session(store, "/nao-moi")
finally:
    identity.reset_connection(tok)
check("5. made while an account acts, the Javis Core chat is the owner's", store.session_user(core) == identity.OWNER_ID)
store._write(lambda conn: conn.execute("INSERT INTO session_users (session_id, user_id) VALUES (?, 'lan')", (core,)))
check("5. one left in an account's name is given back to the owner", store.session_user(core) == "lan"
      and javis_core.default_session(store, "/nao-moi") == core and store.session_user(core) == identity.OWNER_ID)

# ---------------------------------------------------------------- 6. nobody's chats
tok = identity.bind_connection(identity.user("lan", "session"))
try:
    made = {ch: store.create_session(brain="brain", channel=ch) for ch in ("bot:shop", "team:t1", "teammate:t1:a", javis_core.CHANNEL, "web")}
finally:
    identity.reset_connection(tok)
check("6. a customer's chat with a bot, a team chat and a Javis Core chat take no account's name",
      [store.session_user(made[ch]) for ch in made if ch != "web"] == [identity.OWNER_ID] * 4)
check("6. the store and Javis Core name the same channel", sessions.CORE_CHAT == javis_core.CHANNEL)
check("6. a plain chat still does (control)", store.session_user(made["web"]) == "lan")
old = Path(_STATE) / "old.db"
st = sessions.SessionStore(old)
rows = {ch: st.create_session(brain="brain", channel=ch, user_id="lan") for ch in ("bot:shop", "team:t1", javis_core.CHANNEL, "web", "member-agent:mia",
                                                                                         "agent:mia")}
check("6. rows from before (control)", all(st.session_user(i) == "lan" for i in rows.values()))
st.close()
st = sessions.SessionStore(old)
check("6. the next start gives them back, and only them", {ch: st.session_user(i) for ch, i in rows.items()}
      == {"bot:shop": "owner", "team:t1": "owner", javis_core.CHANNEL: "owner", "web": "lan", "member-agent:mia": "lan",
          "agent:mia": "lan"})
check("6. the owner's agent history lists the customer again",
      [r["id"] for r in st.list_sessions(channel="bot:shop")] == [rows["bot:shop"]])
st.close()

print(f"\n{'ALL PASS' if not _fails else str(len(_fails)) + ' FAILED: ' + '; '.join(_fails)}")
sys.exit(1 if _fails else 0)
