"""Rows in the stores every account shares say which account made them, and the owner's rows store nothing new.

    python tests/run.py row_creator      (no network)

Chats, Kanban jobs, notices and share links live in stores shared by the whole install. Each row now names the
account that made it (server/identity.py: acting_user, creator, created_by). Reminders live inside a brain, so the
brain already says whose they are.

Contract:
1. Who is acting: the user of the turn in progress, else of the request or connection being served, else nobody.
2. A row made by the owner, by the server itself or before this change stores no creator and reads as the owner's.
   A row made by another account stores that account.
3. Chats: kept in a side table, because the `sessions` table must keep its column list. Deleting the chat removes
   the row. Creating a chat that already exists does not change whose it is.
4. Kanban: an older database gets the column without losing a job, and a job runs as the account that queued it.
5. Notices and share links carry the creator on the item only when it is not the owner.
6. Through the real app, a row made inside a request belongs to the account of that request.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sqlite3
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-row-creator-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_SESSIONS_DB"] = str(_STATE / "conversations.db")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import identity          # noqa: E402
import turn_context      # noqa: E402
import inbox             # noqa: E402
import share_store       # noqa: E402
import sessions          # noqa: E402
import task_store        # noqa: E402

_fails = []
LAN = identity.user("lan", "session")


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


class acting:
    """Run a block as the request of an account."""

    def __init__(self, principal):
        self.principal = principal

    def __enter__(self):
        self.token = identity.bind_connection(self.principal)

    def __exit__(self, *a):
        identity.reset_connection(self.token)


# 1. Who is acting
check("nothing bound: nobody is acting", identity.acting_user() == "" and identity.creator() == "")
with acting(LAN):
    check("a request of another account", identity.acting_user() == "lan" and identity.creator() == "lan")
    tok = turn_context.bind(identity.stamp_turn(turn_context.make("kanban", job="kanban:t1"),
                                                identity.owner("system")))
    check("the turn in progress wins over the request", identity.acting_user() == "owner" and identity.creator() == "")
    turn_context.reset(tok)
with acting(identity.owner("session")):
    check("the owner is stored as nothing", identity.acting_user() == "owner" and identity.creator() == "")
with acting(identity.NOBODY):
    check("nobody is stored as nothing", identity.creator() == "")
check("an explicit creator beats who is acting", identity.creator("lan") == "lan" and identity.creator("owner") == "")
check("a bad id is stored as nothing", identity.creator("../x") == "")
check("an empty creator reads as the owner", identity.created_by("") == "owner" and identity.created_by(None) == "owner")
check("a stored creator reads back", identity.created_by("lan") == "lan")

# 3. Chats
store = sessions.SessionStore(os.environ["JAVIS_SESSIONS_DB"])
mine = store.create_session(brain="brain", channel="web")
check("a chat made by the server itself is the owner's", store.session_user(mine) == "owner")
with acting(LAN):
    theirs = store.create_session(brain="brain", channel="web")
    again = store.create_session(brain="brain", channel="web", session_id=mine)
check("a chat made in another account's request is theirs", store.session_user(theirs) == "lan")
check("creating a chat that exists does not change whose it is", again == mine and store.session_user(mine) == "owner")
check("an explicit account", store.session_user(store.create_session(user_id="minh")) == "minh")
check("their chats can be listed", store.session_ids_of_user("lan") == [theirs] and store.session_ids_of_user("owner") == [])
check("the owner's chat stores no row", store._read("SELECT COUNT(*) FROM session_users WHERE session_id = ?", (mine,))[0][0] == 0)
cols = {r[1] for r in store._read("PRAGMA table_info(sessions)")}
check("the sessions table got no new column", "user_id" not in cols)
check("an unknown chat reads as the owner's", store.session_user("no-such-chat") == "owner")
store.delete(theirs)
check("deleting the chat removes its row", store.session_ids_of_user("lan") == [])

# 4. Kanban
old_db = _STATE / "old-kanban.sqlite3"
ts = task_store.TaskStore(old_db)
brain = str(_STATE / "brain")
t_owner = ts.enqueue(brain, "Owner job", "do it")
with acting(LAN):
    t_lan = ts.enqueue(brain, "Lan job", "do it")
check("a job queued by the server itself stores no account", ts.get_task(t_owner)["user_id"] == "")
check("a job queued in another account's request is theirs", ts.get_task(t_lan)["user_id"] == "lan")
check("an explicit account", ts.get_task(ts.enqueue(brain, "Minh job", "do it", user_id="minh"))["user_id"] == "minh")
check("created_by keeps its own meaning", ts.get_task(t_lan)["created_by"] == "user")
ts.close()
raw = sqlite3.connect(old_db)
raw.execute("ALTER TABLE tasks DROP COLUMN user_id")
raw.commit()
raw.close()
ts2 = task_store.TaskStore(old_db)
check("an older database gets the column and keeps its jobs",
      ts2.get_task(t_lan)["title"] == "Lan job" and ts2.get_task(t_lan)["user_id"] == "")
turn = identity.stamp_turn(turn_context.make("kanban", job="kanban:x"),
                           identity.user(identity.created_by("lan"), "system"), brain)
tok = turn_context.bind(turn)
check("a job runs as the account that queued it", identity.acting_user() == "lan")
note = inbox.add("Job done", kind="answer")
turn_context.reset(tok)
check("and the notice of its result is for that account", note.get("user_id") == "lan")
src = (Path(SERVER) / "tasks.py").read_text(encoding="utf-8")
check("the Kanban runner stamps the turn with the job's account",
      'identity.created_by(task.get("user_id"))' in src and "identity.stamp_turn(" in src)

# 5. Notices and share links
plain = inbox.add("Hello", kind="answer")
check("a notice from the server itself has no creator key", "user_id" not in plain)
check("an explicit owner has none either", "user_id" not in inbox.add("Hi", user_id="owner"))
saved = json.loads((_STATE / "inbox.json").read_text(encoding="utf-8"))["items"]
check("the creator is on disk only where it is not the owner",
      sorted(i.get("user_id", "") for i in saved) == ["", "", "lan"], str([i.get("user_id") for i in saved]))

link_owner = share_store.create("brain", "notes/a.md")
with acting(LAN):
    link_lan = share_store.create("brain", "notes/b.md")
    conv_lan = share_store.create_conversation("s1", "brain")
check("the owner's link stores no creator", "user_id" not in link_owner and share_store.created_by(link_owner) == "owner")
check("another account's link names it", link_lan.get("user_id") == "lan" and share_store.created_by(link_lan) == "lan")
check("so does a conversation link", share_store.created_by(conv_lan) == "lan")
check("a record of an older version reads as the owner's", share_store.created_by({"brain": "b", "path": "x"}) == "owner")

# 6. Through the real app
from fastapi import Request                    # noqa: E402
from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import main             # noqa: E402

cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")   # a session of an id with no account is not a session


@main.app.post("/_test/make-row")
async def _make_row(request: Request):
    return {"acting": identity.acting_user(), "stored": identity.creator(),
            "link": share_store.create("brain", f"notes/{identity.acting_user()}.md").get("user_id", "")}


access.table()["POST /_test/make-row"] = access.MEMBER
access.clear_provider()
access.set_provider(lambda q: True, "test")
cl = TestClient(main.app)
cl.cookies.set("javis_session", c.new_session("", "", user="lan"))
r = cl.post("/_test/make-row")
check("inside another account's request the row is theirs",
      r.status_code == 200 and r.json() == {"acting": "lan", "stored": "lan", "link": "lan"}, r.text[:200])
cl.cookies.set("javis_session", c.new_session("", ""))
r = cl.post("/_test/make-row")
check("inside the owner's request the row stores nothing",
      r.status_code == 200 and r.json() == {"acting": "owner", "stored": "", "link": ""}, r.text[:200])
check("after the request nothing stays bound", identity.connection() is None)

# 7. The in-process chat socket (chat_bridge: Javis Gate, Javis Sync). It is opened inside an HTTP request, and the
# Gate's route is public to the guard (the Gate checks its own token), so the guard binds nobody there.
_seen = []


async def _record_principal(ws):
    _seen.append(main._chat_principal())


_real_socket = main._chat_socket
main._chat_socket = _record_principal


@main.app.post("/hooks/_test/bridge")
async def _bridge_probe(request: Request):
    await main._bridge_chat_socket(None)
    return {"request": identity.connection().user_id if identity.connection() else None}


try:
    cl.cookies.clear()
    r = cl.post("/hooks/_test/bridge")
    check("the guard binds nobody for a public request with no sign-in", r.status_code == 200 and r.json() == {"request": ""},
          r.text[:200])
    check("yet the turn the bridge starts there is the owner's", _seen[-1:] == [identity.owner("system")], _seen[-1:])
    cl.cookies.set("javis_session", c.new_session("", "", user="lan"))
    r = cl.post("/hooks/_test/bridge")
    check("a known account keeps its own principal through the bridge",
          r.status_code == 200 and _seen[-1:] == [identity.user("lan", "session")], _seen[-1:])
    cl.cookies.set("javis_session", c.new_session("", ""))
    r = cl.post("/hooks/_test/bridge")
    check("so does the owner's session", r.status_code == 200 and _seen[-1:] == [identity.owner("session")], _seen[-1:])
    check("the bridge leaves nothing bound", identity.connection() is None)
    check("chat_bridge is handed the bridge entry, not the bare socket loop",
          "chat_bridge.gan(lambda ws: _bridge_chat_socket(ws)" in open(os.path.join(SERVER, "main.py"), encoding="utf-8").read())
finally:
    main._chat_socket = _real_socket
access.clear_provider()
access.forget_table()

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
