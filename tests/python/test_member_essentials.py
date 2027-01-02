"""Member essentials (2026-12-17): a signed-in account that is not the owner lists, opens, starts, renames and deletes
its own chats, reads and marks read its own bell, sees the app version and picks its dashboard language.

    python tests/run.py member_essentials      (no network)

Contract, through the real app:
1. GET /me/sessions lists only the account's own chats (never the owner's, another account's, or a removed account's),
   newest first, paged with a cursor, and narrows to one brain on request. The owner gets an empty list.
2. GET /me/sessions/{id} and /messages read only its own chat (404 otherwise, the same answer as a chat that does not
   exist), with user and assistant text only: no tool calls, reactions or voice data.
3. POST /me/sessions/new makes a chat owned by the account on a brain it may open, and hands back its empty chat
   instead of making another one; a brain it may not open is refused.
4. Rename and delete only its own chat; delete is refused while a turn runs in it.
5. GET /me/inbox and POST /me/inbox/read: its own bell items only, without the owner's notice-policy fields; marking
   another account's item read changes nothing, "all" never touches another bell.
6. Unauthenticated: 401. A provider that refuses the route: 403. The owner on a member action: 400.
7. /app-version and /sw.js answer a member (they hold nothing private: the version and the asset fingerprints are in
   every page the server serves, sw.js is a static file).
8. `ui_lang` is stored per account through /me/prefs, only for a language the app offers; GET /me/prefs serves the list.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-member-ess-"))
(_TMP / "brains" / "Work").mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import inbox            # noqa: E402
import main             # noqa: E402
import user_prefs       # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
accounts.create("minh", "Minh")
DENY, DENY_BRAINS = set(), set()
access.set_provider(lambda q: not ((q.get("kind") == "route" and q.get("path") in DENY)
                                   or (q.get("kind") == "brain" and q.get("brain") in DENY_BRAINS)), "test")

store = main.get_store()
DEF = main._brain_key("brain")
WORK = main._brain_key(str(_TMP / "brains" / "Work"))


def chat(user, title, brain=DEF, msgs=("hello", "hi there")):
    sid = store.create_session(brain=brain, engine="", title=title, user_id=user)
    for i, text in enumerate(msgs):
        store.append_message(sid, "user" if i % 2 == 0 else "assistant", text)
    return sid


owner_sid = chat("owner", "OWNER-SECRET-CHAT", msgs=("owner words", "owner answer"))
minh_sid = chat("minh", "MINH-CHAT")
lan_sids = []
for i in range(5):
    lan_sids.append(chat("lan", f"lan chat {i}"))
    if i == 0:
        # A tool call and a system line stored in lan's chat never reach the page.
        store.append_message(lan_sids[0], "system", "SYSTEM-LINE")
        store.append_message(lan_sids[0], "assistant", "with tools", tool_calls=[{"name": "TOOL-SECRET"}])
    time.sleep(0.01)
lan_work = chat("lan", "lan work chat", brain=WORK)


def client(user=None):
    cl = TestClient(main.app)
    if user is not None:
        cl.cookies.set("javis_session", c.new_session("", "", **({"user": user} if user != "owner" else {})))
    return cl


lan, minh, owner, anon = client("lan"), client("minh"), client("owner"), client()

# 1. Listing.
r = lan.get("/me/sessions?limit=3").json()
ids = [s["id"] for s in r["sessions"]]
check("a member lists its own chats, newest first, one page", ids == [lan_work, lan_sids[4], lan_sids[3]], ids)
check("the page says more follow and gives a cursor", r["has_more"] and r["next"]["before_id"] == lan_sids[3])
r2 = lan.get(f"/me/sessions?limit=3&before_ts={r['next']['before_ts']}&before_id={r['next']['before_id']}").json()
check("the next page continues without overlap", [s["id"] for s in r2["sessions"]] == lan_sids[2::-1], r2)
r3 = lan.get(f"/me/sessions?limit=3&before_ts={r2['sessions'][-1]['updated_at']}&before_id={lan_sids[0]}").json()
check("the last page is empty and says so", r3["sessions"] == [] and not r3["has_more"])
everything = json.dumps(lan.get("/me/sessions?limit=100").json())
check("the owner's and another account's chats never show",
      "OWNER-SECRET" not in everything and "MINH-CHAT" not in everything and owner_sid not in everything)
row = lan.get("/me/sessions?limit=1").json()["sessions"][0]
check("a row carries title, time, brain and count, no engine or project",
      {"id", "title", "updated_at", "brain_ui", "brain_name", "msg_count"} <= set(row)
      and not {"engine", "project_id", "cli_session_id", "pinned_model"} & set(row), sorted(row))
only_work = [s["id"] for s in lan.get("/me/sessions?brain=" + str(_TMP / "brains" / "Work")).json()["sessions"]]
check("brain narrows the list to that brain", only_work == [lan_work], only_work)
check("minh lists only minh's chat", [s["id"] for s in minh.get("/me/sessions").json()["sessions"]] == [minh_sid])
ow = owner.get("/me/sessions").json()
check("the owner gets an empty member list (its history is /sessions)", ow.get("owner") is True and ow["sessions"] == [])

# 2. Reading one chat.
got = lan.get(f"/me/sessions/{lan_sids[0]}?limit=10").json()
roles = [m["role"] for m in got["messages"]]
check("a member opens its own chat with its messages", got["id"] == lan_sids[0] and "hello" in json.dumps(got))
check("only user and assistant text, no system line, tool calls or reactions",
      "system" not in roles and "SYSTEM-LINE" not in json.dumps(got) and "TOOL-SECRET" not in json.dumps(got)
      and all(set(m) <= {"id", "role", "content", "ts", "content_sha"} for m in got["messages"]))
check("the brain it may open is named", got["brain_open"] is True and got["brain_ui"] == "brain")
for sid, who in ((owner_sid, "the owner's"), (minh_sid, "another account's"), ("nope", "a missing")):
    a = lan.get(f"/me/sessions/{sid}")
    b = lan.get(f"/me/sessions/{sid}/messages")
    check(f"{who} chat answers 404 on open and on older messages", a.status_code == 404 and b.status_code == 404,
          (a.status_code, b.status_code))
page = lan.get(f"/me/sessions/{lan_sids[1]}?limit=1").json()
oldest = page["messages"][0]
older = lan.get(f"/me/sessions/{lan_sids[1]}/messages?limit=5&before_ts={oldest['ts']}&before_id={oldest['id']}").json()
check("older messages page back from the cursor", page["has_more"] and [m["content"] for m in older["messages"]] == ["hello"],
      older)
check("the owner is told the member routes are not its own", owner.get(f"/me/sessions/{lan_sids[0]}").status_code == 400)

DENY_BRAINS.add("Work")
gone = lan.get(f"/me/sessions/{lan_work}").json()
check("a chat on a brain taken back: no brain path, name or picker value",
      gone["brain"] == "" and gone["brain_ui"] == "" and gone["brain_name"] == "" and gone["brain_open"] is False
      and str(_TMP) not in json.dumps(gone), {k: gone[k] for k in ("brain", "brain_ui", "brain_open")})
check("the list row of that chat names no brain either",
      [s for s in lan.get("/me/sessions?limit=100").json()["sessions"] if s["id"] == lan_work][0]["brain_ui"] == "")
DENY_BRAINS.clear()
check("given back: the chat names its brain again", lan.get(f"/me/sessions/{lan_work}").json()["brain"] == WORK)

# 3. New chat.
n1 = lan.post("/me/sessions/new", json={"brain": "brain"}).json()
check("a new chat is made for the account", n1["ok"] and not n1["reused"] and store.session_user(n1["id"]) == "lan", n1)
n2 = lan.post("/me/sessions/new", json={"brain": "brain"}).json()
check("its empty chat is handed back instead of another", n2["id"] == n1["id"] and n2["reused"], n2)
DENIED_BRAIN = str(_TMP / "outside")
n3 = lan.post("/me/sessions/new", json={"brain": DENIED_BRAIN})
check("a brain it may not open is refused", n3.status_code == 403, n3.text)

# 4. Rename and delete.
check("rename of its own chat (form, as the history column sends it)",
      lan.post(f"/me/sessions/{lan_sids[2]}/rename", data={"title": "  new   name "}).json().get("title") == "new name"
      and store.get_session(lan_sids[2])["title"] == "new name")
check("rename with JSON works too", lan.post(f"/me/sessions/{lan_sids[2]}/rename", json={"title": "json name"}).json()["ok"])
check("an empty name is refused", lan.post(f"/me/sessions/{lan_sids[2]}/rename", json={"title": "  "}).status_code == 400)
for sid, who in ((owner_sid, "the owner's"), (minh_sid, "another account's")):
    rr = lan.post(f"/me/sessions/{sid}/rename", json={"title": "pwned"})
    dd = lan.post(f"/me/sessions/{sid}/delete")
    check(f"rename and delete of {who} chat answer 404 and change nothing",
          rr.status_code == 404 and dd.status_code == 404 and store.get_session(sid)
          and store.get_session(sid)["title"] != "pwned")
main._MEMBER_RUNNING[lan_sids[3]] = {"user": "lan", "task": None, "tag": "t", "text": "", "own": True}
check("delete waits while Javis answers in that chat", lan.post(f"/me/sessions/{lan_sids[3]}/delete").status_code == 409)
main._MEMBER_RUNNING.pop(lan_sids[3], None)
# A turn that starts while the delete reads the chat's files: asked again right before the delete (2026-12-17).
_real_files = main._chat_files_before_delete


def _turn_starts_meanwhile(st, sid):
    main._MEMBER_RUNNING[sid] = {"user": "lan", "task": None, "tag": "t", "text": "", "own": True}
    return _real_files(st, sid)


main._chat_files_before_delete = _turn_starts_meanwhile
r_race = lan.post(f"/me/sessions/{lan_sids[3]}/delete")
main._chat_files_before_delete = _real_files
main._MEMBER_RUNNING.pop(lan_sids[3], None)
check("a turn that starts during the delete stops it (409, the chat stays)",
      r_race.status_code == 409 and store.get_session(lan_sids[3]) is not None, r_race.text)
src = (SERVER / "main.py").read_text(encoding="utf-8")
check("the member turn asks again that its chat exists once it holds its running entry",
      "if row and not await asyncio.to_thread(store.get_session, conv_sid):" in src
      and src.index('_MEMBER_RUNNING[conv_sid] = {"user": mine') < src.index("if row and not await asyncio.to_thread(store.get_session, conv_sid):"))
check("delete of its own chat", lan.post(f"/me/sessions/{lan_sids[3]}/delete").json()["ok"]
      and store.get_session(lan_sids[3]) is None)

# 5. The bell.
a1 = inbox.add("Lan was named in Team X", kind="report", user_id="lan", session_id=lan_sids[0], group="team",
               level="urgent", sig="SIG-SECRET")
a2 = inbox.add("Second notice for lan", kind="report", user_id="lan", session_id=owner_sid)
m1 = inbox.add("Minh notice", kind="report", user_id="minh")
o1 = inbox.add("OWNER-NOTICE", kind="report", user_id="owner")
b = lan.get("/me/inbox").json()
bids = [x["id"] for x in b["items"]]
check("a member's bell lists its own items only", set(bids) == {a1["id"], a2["id"]} and b["unread"] == 2, b)
check("bell items carry no notice-policy fields", "SIG-SECRET" not in json.dumps(b)
      and all(not {"sig", "why", "routing", "dedup", "brain", "source", "filtered"} & set(x) for x in b["items"]))
own = {x["id"]: x["session_id"] for x in b["items"]}
check("a bell item points at its chat only when that chat is the account's own",
      own[a1["id"]] == lan_sids[0] and own[a2["id"]] == "")
a3 = inbox.add("A customer is waiting", kind="system", user_id="lan", channel="me-inbox:42")
a4 = inbox.add("Partner", kind="report", user_id="lan", channel="agent:owner-agent")
links = {x["id"]: x.get("channel") for x in lan.get("/me/inbox").json()["items"]}
check("a notice about a customer chat brings its link, any other channel stays with the owner",
      links[a3["id"]] == "me-inbox:42" and links[a4["id"]] is None, links)
lan.post("/me/inbox/read", json={"ids": [a3["id"], a4["id"]]})
check("marking another account's item read changes nothing",
      lan.post("/me/inbox/read", json={"id": m1["id"]}).json()["changed"] == 0
      and lan.post("/me/inbox/read", json={"ids": [o1["id"], m1["id"]]}).json()["changed"] == 0
      and not inbox.lay(m1["id"]).get("read") and not inbox.lay(o1["id"]).get("read"))
check("mark one of its own read", lan.post("/me/inbox/read", json={"id": a1["id"]}).json()["unread"] == 1)
check("all reads only its own bell", lan.post("/me/inbox/read", json={"all": True}).json()["unread"] == 0
      and not inbox.lay(m1["id"]).get("read") and not inbox.lay(o1["id"]).get("read"))
check("minh's bell holds only minh's", [x["id"] for x in minh.get("/me/inbox").json()["items"]] == [m1["id"]])
check("the owner's bell route is unchanged and holds the owner's", o1["id"] in json.dumps(owner.get("/inbox").json()))

# 6. Unauthenticated, refused by the provider, owner.
for path in ("/me/sessions", f"/me/sessions/{lan_sids[0]}", "/me/inbox"):
    check(f"unauthenticated GET {path} is 401", anon.get(path).status_code == 401)
check("unauthenticated new chat is 401", anon.post("/me/sessions/new", json={}).status_code == 401)
DENY.add("/me/sessions")
check("a provider that refuses the route: 403", lan.get("/me/sessions").status_code == 403)
DENY.clear()
check("the owner cannot mark through the member route", owner.post("/me/inbox/read", json={"all": True}).status_code == 400)

# 7. App version and the service worker.
v = lan.get("/app-version")
check("a member reads /app-version (version and asset fingerprints)", v.status_code == 200 and set(v.json()) == {"version", "assets"})
check("a member gets /sw.js", lan.get("/sw.js").status_code == 200)
check("both still need a sign-in", anon.get("/app-version").status_code == 401 and anon.get("/sw.js").status_code == 401)

# 8. The dashboard language per account.
p = lan.get("/me/prefs").json()
codes = {x["ma"] for x in p.get("ui_langs") or []}
check("GET /me/prefs serves the languages on offer", {"vi", "en"} <= codes, codes)
check("ui_lang saves for a language on offer", lan.post("/me/prefs", json={"ui_lang": "en"}).json()["prefs"]["ui_lang"] == "en")
check("and is the account's own", user_prefs.get("lan").get("ui_lang") == "en" and "ui_lang" not in user_prefs.get("minh"))
check("a malformed code is refused", lan.post("/me/prefs", json={"ui_lang": "<b>"}).status_code == 400)
check("a code the app does not offer is refused", lan.post("/me/prefs", json={"ui_lang": "xx"}).status_code == 400)
check("null clears it", "ui_lang" not in lan.post("/me/prefs", json={"ui_lang": None}).json()["prefs"])

# Removed account: its chats and bell are nobody's, a new account of the same name inherits nothing.
keep = lan_sids[0]
accounts.remove("lan")
accounts.create("lan", "Lan again")
lan2 = client("lan")
check("a new account with a removed account's name lists nothing of it", lan2.get("/me/sessions").json()["sessions"] == [])
check("and cannot open its old chat", lan2.get(f"/me/sessions/{keep}").status_code == 404)
check("nor delete it", lan2.post(f"/me/sessions/{keep}/delete").status_code == 404 and store.get_session(keep))
check("the removed chat never reads as the owner's", store.session_user(keep).startswith(accounts.REMOVED_PREFIX))
check("and its bell is gone", lan2.get("/me/inbox").json()["items"] == [])

access.clear_provider()
if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL PASS")
