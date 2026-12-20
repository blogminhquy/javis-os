"""The customer inbox of an account that is not the owner (C6, Javis Business v4, 2026-12-20).

    python tests/run.py account_inbox      (no network: the channel send is a fake)

Contract:
1. Without a permission provider (D12) an account gets nothing: the member routes refuse it, the tools are not in
   its list.
2. A provider that did not declare the "inbox" kind (an older user-management plugin) leaves accounts exactly as
   before: no channel account, no conversation, no inbox tool, even when it says yes to every question.
3. A provider that declared "inbox" answers per channel account: GET /me/customer-inbox lists only the conversations
   of the channel accounts the account holds at "view" or "reply", each with its level, paged; the messages of any
   other conversation answer 404; a reply is refused at "view" (nothing sent) and sent at "reply", stored with the
   account (`metadata.by_user`, its name, via "member") and without taking the chat over from its bot.
4. The tools path: the account's hub list holds inbox_find and inbox_reply and no other plugin or owner-only tool;
   inbox_find shows only what the account may see, inbox_reply is refused at "view", sends text at "reply" and
   records the account; files are refused for an account. A look-alike tool name from another plugin stays refused
   at the call, as does every other plugin tool.
5. The owner is unchanged: its own routes see every conversation, the member routes answer it 400, its tool list
   keeps both tools, and a customer bot never gets them.
6. A locked account gets nothing, at once.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-account-inbox-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
os.environ["JAVIS_INSTALL_PING_URL"] = ""
BRAIN = Path(tempfile.mkdtemp(prefix="javis-account-inbox-brain-"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import account_inbox    # noqa: E402
import accounts         # noqa: E402
import channels         # noqa: E402
import config as c      # noqa: E402
import conversations    # noqa: E402
import identity         # noqa: E402
import main             # noqa: E402
import mcp_hub          # noqa: E402
import plugins_host     # noqa: E402
import turn_context     # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


if _STATE not in str(conversations.DB_PATH):
    print(f"FAIL the inbox store is not in the temp dir: {conversations.DB_PATH}. STOP.")
    sys.exit(1)

SENT = []


async def fake_gui(kenh, tk, chat_id, text, chat_type="private", **extra):
    SENT.append({"kenh": kenh, "tk": dict(tk), "chat": chat_id, "text": text})
    return True, ""


channels.gui = fake_gui

cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan Nguyen")
accounts.create("minh", "Minh")


def seed(channel, account, chat, name, text, bot="bot-a"):
    r = conversations.ghi_su_kien({
        "channel": channel, "account_id": account, "account_name": f"Shop {account}", "bot_id": bot,
        "external_chat_id": chat, "chat_type": "private", "sender_type": "customer", "sender_id": chat,
        "sender_name": name, "text": text})
    return r["conversation_id"]


A, B, X = "telegram:111", "telegram:222", "messenger:333"
conv_a = seed("telegram", "111", "9001", "Thu Trang", "Shop còn size M không ạ")
conv_a2 = seed("telegram", "111", "9002", "Quoc Bao", "Giao hàng mấy ngày")
conv_b = seed("telegram", "222", "9101", "Minh Anh", "Có màu đỏ không")
conv_x = seed("messenger", "333", "9201", "Hai Yen", "Báo giá giúp em")
check("the seeded chats sit under '<channel>:<external id>' channel accounts",
      {conversations.chi_tiet(i)["channel_account_id"] for i in (conv_a, conv_b, conv_x)} == {A, B, X})

GRANTS = {("lan", A): "reply", ("lan", B): "view"}
ASKED = []


def provider(q):
    ASKED.append(dict(q))
    if q.get("kind") == "inbox":
        got = GRANTS.get((q["user_id"], q["channel_account"]))
        return bool(got) and access.INBOX_LEVELS.index(got) >= access.INBOX_LEVELS.index(q["level"])
    return True        # routes, the socket, brains: every other question is yes in this test


cl = TestClient(main.app)
OWNER = c.new_session("", "")
LAN = c.new_session("", "", user="lan")
MINH = c.new_session("", "", user="minh")


def get(cookie, url):
    cl.cookies.set("javis_session", cookie)
    return cl.get(url)


def post(cookie, url, body):
    cl.cookies.set("javis_session", cookie)
    return cl.post(url, json=body)


def turn_for(user_id):
    turn = turn_context.make("web", session_id="s-" + (user_id or "none"), la_chu=(user_id == "owner"))
    return identity.stamp_turn(turn, identity.user(user_id, "session")) if user_id else turn


async def as_user(user_id, work):
    tok = turn_context.bind(turn_for(user_id))
    try:
        return await work()
    finally:
        turn_context.reset(tok)


async def listing(for_bot=False, vault=str(BRAIN)):
    # tool_allowlist=["*"]: the whole list, never folded behind the lazy tool search.
    _tools, route = await mcp_hub.discover_all("full", vault_root=vault, force_lazy=False, for_bot=for_bot,
                                               force_refresh=True, tool_allowlist=["*"])
    full = next((ent.get("full_route") for ent in route.values() if ent.get("full_route")), None) or {}
    return {**full, **route}


def tool(route, name):
    ent = route.get(name) or {}
    return ent.get("call")


def run(coro):
    return asyncio.run(coro)


# ---- 1. no provider (D12) ----
access.clear_provider()
check("D12: no level for an account without a provider", account_inbox.levels("lan") == {})
check("D12: the owner holds every channel account at reply", account_inbox.levels("owner") == {A: "reply", B: "reply", X: "reply"})
r = get(LAN, "/me/customer-inbox")
check("D12: the member route refuses the account", r.status_code in (401, 403), (r.status_code, r.text))
route = run(as_user("lan", listing))
check("D12: no inbox tool in the account's list", not ({"inbox_find", "inbox_reply"} & set(route)), sorted(route)[:20])

# ---- 2. a provider that did not declare "inbox" ----
access.set_provider(lambda q: True, "test-old")
check("old provider: no level, though it says yes to everything", account_inbox.levels("lan") == {}
      and access.inbox_level("lan", A) == "")
r = get(LAN, "/me/customer-inbox")
d = r.json()
check("old provider: the list is empty, with no channel account", r.status_code == 200 and d["items"] == []
      and d["accounts"] == [], d)
check("old provider: messages of any chat answer 404", get(LAN, f"/me/customer-inbox/{conv_a}/messages").status_code == 404)
SENT.clear()
r = post(LAN, f"/me/customer-inbox/{conv_a}/reply", {"text": "chào"})
check("old provider: a reply answers 404 and sends nothing", r.status_code == 404 and not SENT, (r.status_code, SENT))
route = run(as_user("lan", listing))
check("old provider: no inbox tool, no plugin tool in the account's list",
      not ({"inbox_find", "inbox_reply"} & set(route))
      and not [fn for fn, e in route.items() if e.get("source_type") == "plugin"], sorted(route)[:20])
access.clear_provider()

# ---- 3. a provider that declared "inbox" ----
access.set_provider(provider, "test-team", kinds=["inbox"])
check("levels follow the grants", account_inbox.levels("lan") == {A: "reply", B: "view"}, account_inbox.levels("lan"))
check("an account with no grant holds nothing", account_inbox.levels("minh") == {})
q = next(x for x in ASKED if x.get("kind") == "inbox")
check("the provider is asked the inbox question", q["need"] == "member" and q["channel_account"] in (A, B, X)
      and q["level"] in ("reply", "view"), q)

r = get(LAN, "/me/customer-inbox")
d = r.json()
ids = {it["id"] for it in d.get("items", [])}
check("the list holds only the chats of the granted channel accounts", r.status_code == 200
      and ids == {conv_a, conv_a2, conv_b}, d)
levels = {it["id"]: it["level"] for it in d["items"]}
check("each chat carries the account's level", levels == {conv_a: "reply", conv_a2: "reply", conv_b: "view"}, levels)
check("the channel accounts come with their level", {a["id"]: a["level"] for a in d["accounts"]} == {A: "reply", B: "view"},
      d["accounts"])
check("a row carries no owner-only field (notes, tags, contact, draft)",
      not ({"note", "tags", "contact", "draft", "customer_phone", "metadata"} & set(d["items"][0])), d["items"][0])
r = get(LAN, "/me/customer-inbox?limit=1").json()
check("paged: one row and a next offset", len(r["items"]) == 1 and r["has_more"] is True and r["next_offset"] == 1, r)
r2 = get(LAN, "/me/customer-inbox?limit=5&offset=1").json()
check("the next page holds the rest", len(r2["items"]) == 2 and r2["has_more"] is False
      and not ({x["id"] for x in r2["items"]} & {x["id"] for x in r["items"]}), r2)
r = get(LAN, f"/me/customer-inbox?account={B}").json()
check("one channel account picked", {x["id"] for x in r["items"]} == {conv_b}, r)
r = get(LAN, f"/me/customer-inbox?account={X}").json()
check("a channel account it may not see is ignored as a pick", {x["id"] for x in r["items"]} == {conv_a, conv_a2, conv_b}, r)
r = get(LAN, "/me/customer-inbox?q=Hai%20Yen").json()
check("a search never reaches another channel account's chat", r["items"] == [], r)
check("an account with no grant gets an empty list", get(MINH, "/me/customer-inbox").json()["items"] == [])

r = get(LAN, f"/me/customer-inbox/{conv_b}/messages")
d = r.json()
check("messages of a chat at view", r.status_code == 200 and d["messages"][-1]["text"] == "Có màu đỏ không"
      and d["conversation"]["level"] == "view", d)
check("a message carries only what the page shows", set(d["messages"][0]) <= {"id", "sender_type", "sender_name",
      "message_type", "text", "created_at", "by_user"}, d["messages"][0])
check("messages of a chat of another channel account answer 404",
      get(LAN, f"/me/customer-inbox/{conv_x}/messages").status_code == 404)
check("a chat that does not exist answers 404", get(LAN, "/me/customer-inbox/999999/messages").status_code == 404)
check("an id that is not a number answers 404 too", get(LAN, "/me/customer-inbox/abc/messages").status_code == 404
      and post(LAN, "/me/customer-inbox/%C2%B2/reply", {"text": "x"}).status_code == 404)
check("an account with no grant reads nothing", get(MINH, f"/me/customer-inbox/{conv_a}/messages").status_code == 404)

SENT.clear()
r = post(LAN, f"/me/customer-inbox/{conv_b}/reply", {"text": "Dạ có ạ"})
check("a reply at view is refused, nothing sent", r.status_code == 403 and r.json().get("code") == "view_only"
      and not SENT, (r.status_code, r.text, SENT))
r = post(LAN, f"/me/customer-inbox/{conv_x}/reply", {"text": "Dạ có ạ"})
check("a reply into another channel account's chat answers 404", r.status_code == 404 and not SENT)
r = post(LAN, f"/me/customer-inbox/{conv_a}/reply", {"text": ""})
check("an empty reply is refused", r.status_code == 400 and not SENT, r.text)
r = post(LAN, f"/me/customer-inbox/{conv_a}/reply", {"text": "Dạ size M còn ạ"})
check("a reply at reply is sent on the chat's channel", r.status_code == 200 and r.json().get("ok") is True
      and len(SENT) == 1 and SENT[0]["chat"] == "9001" and SENT[0]["kenh"] == "telegram", (r.text, SENT))
last = conversations.tin_nhan(conv_a, limit=1)[-1]
meta = last.get("metadata") or {}
check("stored with the account: by_user, its name, via member", meta.get("by_user") == "lan" and meta.get("via") == "member"
      and last["sender_name"] == "Lan Nguyen" and last["sender_type"] == "human", last)
check("the chat stays with its bot (no take-over)", conversations.chi_tiet(conv_a)["mode"] == "ai")
d = get(LAN, f"/me/customer-inbox/{conv_a}/messages").json()
check("the page sees its own reply marked with its id", d["messages"][-1]["by_user"] == "lan", d["messages"][-1])

# ---- 4. the tools path ----
route = run(as_user("lan", listing))
plugin_fns = sorted(fn for fn, e in route.items() if e.get("source_type") == "plugin")
check("the account's list holds exactly the two inbox tools of all plugin tools", plugin_fns == ["inbox_find", "inbox_reply"],
      plugin_fns)
check("and no other owner-only tool", not (set(route) & mcp_hub.hidden_tools("lan")))
route_minh = run(as_user("minh", listing))
check("an account with no inbox gets neither tool", not ({"inbox_find", "inbox_reply"} & set(route_minh)))

find, reply = tool(route, "inbox_find"), tool(route, "inbox_reply")
out = json.loads(run(as_user("lan", lambda: find({}))))
found = {x["conversation_id"]: x.get("you_may_reply") for x in out["conversations"]}
check("inbox_find lists only what the account may see, with whether it may reply (whatever brain the turn is in)",
      found == {conv_a: True, conv_a2: True, conv_b: False}, out)
out = run(as_user("lan", lambda: find({"q": "Hai Yen"})))
check("inbox_find by name never reaches another channel account", json.loads(out)["conversations"] == [], out)
out = run(as_user("lan", lambda: find({"conversation_id": conv_x})))
check("inbox_find on a chat it may not see reads as missing", str(out).startswith("ERROR: no conversation"), out)
out = json.loads(run(as_user("lan", lambda: find({"conversation_id": conv_b}))))
check("inbox_find reads a chat at view", out["messages"][-1]["text"] == "Có màu đỏ không", out)

SENT.clear()
out = run(as_user("lan", lambda: reply({"conversation_id": conv_b, "text": "Dạ có ạ"})))
check("inbox_reply at view is refused, nothing sent", str(out).startswith("ERROR") and "not reply" in out and not SENT, out)
out = run(as_user("lan", lambda: reply({"conversation_id": conv_x, "text": "Dạ có ạ"})))
check("inbox_reply into another channel account reads as missing", str(out).startswith("ERROR: no conversation")
      and not SENT, out)
(BRAIN / "price.png").write_bytes(b"\x89PNG fake")
out = run(as_user("lan", lambda: reply({"conversation_id": conv_a, "text": "Bảng giá", "files": ["price.png"]})))
check("an account sends no files", str(out).startswith("ERROR") and "text only" in out and not SENT, out)
out = run(as_user("lan", lambda: reply({"conversation_id": conv_a2, "text": "Dạ 2 ngày ạ"})))
check("inbox_reply at reply sends", json.loads(out).get("ok") is True and len(SENT) == 1 and SENT[0]["chat"] == "9002", out)
last = conversations.tin_nhan(conv_a2, limit=1)[-1]
check("and records the account", (last.get("metadata") or {}).get("by_user") == "lan"
      and (last.get("metadata") or {}).get("via") == "tool", last)
shown = conversations.inbox_message(last)
check("the inbox keeps the staff member's name on its tool reply (not 'Javis')", shown["sender_name"] == "Lan Nguyen"
      and shown["sender_type"] == "human", shown)
r = get(OWNER, f"/conversations/{conv_a2}/messages").json()
mine = [m for m in r.get("items", r.get("messages", [])) if (m.get("metadata") or {}).get("by_user") == "lan"]
check("the owner's inbox gets that reply with the staff member's name and id", mine and mine[-1]["sender_name"] == "Lan Nguyen"
      and mine[-1]["sender_type"] == "human", str(r)[:300])

# ---- 4b. cost and reach of the per-call checks ----
ASKED.clear()
run(as_user("lan", lambda: find({"conversation_id": conv_b})))
SENT.clear()
run(as_user("lan", lambda: reply({"conversation_id": conv_a, "text": "Dạ shop gửi ạ"})))
asked = {q.get("channel_account") for q in ASKED if q.get("kind") == "inbox"}
check("a conversation id costs one channel account's question, not a scan", asked == {A, B} and len(SENT) == 1
      and len([q for q in ASKED if q.get("kind") == "inbox"]) <= 4, ASKED)
with conversations._lock:
    _db = conversations._conn()
    _db.execute("INSERT INTO channel_accounts(id, channel, external_account_id, display_name, bot_id, status, created_at,"
                " updated_at) VALUES ('telegram:555', 'telegram', '555', 'Empty', '', 'active', 0, 0)")
    _db.commit()
ASKED.clear()
account_inbox.levels("lan")
asked = {q.get("channel_account") for q in ASKED if q.get("kind") == "inbox"}
check("the list asks only about channel accounts that hold a conversation", asked == {A, B, X}, asked)
check("access.inbox_levels answers like inbox_level, account checks once",
      access.inbox_levels("lan", [A, B, X, "", A]) == {A: "reply", B: "view"}
      and access.inbox_levels("owner", [A, ""]) == {A: "reply"} and access.inbox_levels("minh", [A]) == {}
      and access.inbox_levels("", [A]) == {})

# ---- 4c. search, hidden chats, cursors, the owner's replies on the member page ----
check("the owner's search finds a chat by its id or number", conv_a in {x["id"] for x in
      get(OWNER, "/conversations?q=9001").json()["items"]})
check("an account's search matches names and text only, never a number or chat id",
      get(LAN, "/me/customer-inbox?q=9001").json()["items"] == []
      and {x["id"] for x in get(LAN, "/me/customer-inbox?q=Thu").json()["items"]} == {conv_a})
out = json.loads(run(as_user("lan", lambda: find({"q": "9001"}))))
check("inbox_find for an account matches no number either", out["conversations"] == [], out)
cl.cookies.set("javis_session", OWNER)
check("the owner hides a chat", cl.post(f"/conversations/{conv_a2}/hide", data={"hidden": "1"}).status_code == 200)
SENT.clear()
check("a hidden chat is out of the account's reach: list, messages, reply",
      conv_a2 not in {x["id"] for x in get(LAN, "/me/customer-inbox").json()["items"]}
      and get(LAN, f"/me/customer-inbox/{conv_a2}/messages").status_code == 404
      and post(LAN, f"/me/customer-inbox/{conv_a2}/reply", {"text": "x"}).status_code == 404 and not SENT)
out1 = run(as_user("lan", lambda: find({"conversation_id": conv_a2})))
out2 = run(as_user("lan", lambda: reply({"conversation_id": conv_a2, "text": "x"})))
check("... and of its tools", str(out1).startswith("ERROR") and str(out2).startswith("ERROR") and not SENT, (out1, out2))
cl.cookies.set("javis_session", OWNER)
cl.post(f"/conversations/{conv_a2}/hide", data={"hidden": "0"})
r1 = get(LAN, "/me/customer-inbox?offset=" + str(10 ** 30))
r2 = get(LAN, f"/me/customer-inbox/{conv_a}/messages?before=" + str(10 ** 30))
check("a huge cursor is a page with nothing or the latest, not a 500", r1.status_code == 200 and r1.json()["items"] == []
      and r2.status_code == 200, (r1.status_code, r2.status_code))
cl.cookies.set("javis_session", OWNER)
check("the owner replies by hand", cl.post(f"/conversations/{conv_b}/reply", data={"text": "Chủ trả lời"}).status_code == 200)
m = get(LAN, f"/me/customer-inbox/{conv_b}/messages").json()["messages"][-1]
check("the member page tells the owner's reply from a staff one (human, no by_user)",
      m["text"] == "Chủ trả lời" and m["sender_type"] == "human" and m["by_user"] == "", m)
r = post(LAN, f"/me/customer-inbox/{conv_a}/reply", None)
check("a body that is not JSON is refused in words", r.status_code == 400 and r.json().get("error"), r.text)

owner_route = run(listing())
other = sorted(fn for fn, e in owner_route.items() if e.get("source_type") == "plugin" and e.get("call")
               and fn not in ("inbox_find", "inbox_reply"))
check("the owner's list has other plugin tools to try", bool(other), sorted(owner_route)[:30])
out = run(as_user("lan", lambda: tool(owner_route, other[0])({"op": "list"}))) if other else ""
check("every other plugin tool stays refused for the account at the call", str(out).startswith("ERROR")
      and other[0] in out, (other[:1], out))


class FakeCtx:
    slug, source, vault_root = "my-plugin", "vault", str(BRAIN)


async def _fake(args, ctx):
    return "ran"


look_alike = plugins_host._make_call({"name": "inbox_find", "handler": _fake, "min_mode": "readonly"}, FakeCtx(), "full")
out = run(as_user("lan", lambda: look_alike({})))
check("a look-alike inbox_find from another plugin is refused for the account", str(out).startswith("ERROR"), out)
nobody = identity.stamp_turn(turn_context.make("web", session_id="s-x", la_chu=True), identity.NOBODY)
tok = turn_context.bind(nobody)
try:
    out = run(find({}))
finally:
    turn_context.reset(tok)
check("a turn stamped with nobody gets nothing from the inbox tools", str(out).startswith("ERROR"), out)
check("hidden_tools: a bot and nobody lose both, an account keeps them",
      {"inbox_find", "inbox_reply"} <= mcp_hub.hidden_tools("") and {"inbox_find", "inbox_reply"} <= mcp_hub.hidden_tools("-")
      and not ({"inbox_find", "inbox_reply"} & mcp_hub.hidden_tools("lan")))

# ---- 5. the owner is unchanged ----
r = get(OWNER, "/me/customer-inbox")
check("the member route answers the owner 400", r.status_code == 400, r.status_code)
r = get(OWNER, "/conversations?limit=50")
check("the owner's own inbox still lists every chat", {conv_a, conv_a2, conv_b, conv_x} <= {x["id"] for x in r.json()["items"]},
      r.text[:300])
check("the owner's tool list keeps both tools", {"inbox_find", "inbox_reply"} <= set(owner_route))
bot_route = run(listing(for_bot=True))
check("a customer bot never gets them", not ({"inbox_find", "inbox_reply"} & set(bot_route)))
out = json.loads(run(tool(run(listing(vault=None)), "inbox_find")({})))
check("the owner's inbox_find (no brain filter) sees every channel account", {x["conversation_id"] for x in out["conversations"]}
      >= {conv_a, conv_a2, conv_b, conv_x}, out)

# ---- 6. a locked account ----
accounts.set_status("lan", accounts.LOCKED)
check("a locked account holds no level", account_inbox.levels("lan") == {})
r = get(LAN, "/me/customer-inbox")
check("a locked account is refused by the route", r.status_code in (401, 403), r.status_code)
SENT.clear()
out = run(as_user("lan", lambda: reply({"conversation_id": conv_a, "text": "x"})))
check("a locked account's tool call sends nothing", str(out).startswith("ERROR") and not SENT, out)
accounts.set_status("lan", accounts.ACTIVE)
access.clear_provider()

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL PASS")
