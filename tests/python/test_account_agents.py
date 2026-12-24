"""Agents and workflows for accounts, and a channel account handed to one person (2026-12-22).

    python tests/run.py account_agents      (no network)

Contract:
1. access.agent_allowed: a bad `what`, `action` or no brain is no for everyone, the owner included; the owner yes;
   with no provider, or a provider that did not declare "agent", no for every account (its own Sub Brain too). A
   declared provider is asked {version, user_id, via, need "member", kind "agent", what, action, brain, brain_kind,
   item} only for a brain the account may open; only True allows; a provider that raises is no; a locked account
   gets nothing. Its own Sub Brain: use, edit, delete without asking, share asked. Another account's Sub Brain: no,
   the provider is not asked.
2. access.channel_account_allowed: an empty id or an unknown action is no even for the owner; the owner yes; no
   provider or an undeclared kind no; declared: asked {kind "channel_account", channel_account, action "manage"}.
3. The hub: an account writes `agents/<slug>.md` or `workflows/<slug>.md` of the brain its chat is in only under
   "edit" (its draft and author, outside the brain: test_account_agents_review.py); instruction files and other
   folders keep the old read-only rule; a damaged author store refuses the write.
4. javis_workflow reaches an account's turn only under "use" on workflows of the turn's brain; the plugin's own
   check asks the same for every run it shows.
5. A job of an account given to an agent runs as that partner only under "use"; a chat opened with a partner
   (/me/sessions/new {"agent"}) answers as it only while "use" holds; /me/agents lists what it may use and deletes
   only under "delete".
6. channel_holder: nothing with no plugin, another provider, or an undeclared kind; the holder must be open and see
   the channel's chats; a call that raises is ""; notices reach the holder's bell; ctx.channel_accounts lists names.
   /me/channel-bots shows only bots whose every channel account is handed, and changes only the allowed fields.
7. page_slots: a script only under the plugin's own /ext/<slug>/, a known slot only; unload removes it.
8. The real javis.business pack (when its repo is next to this one): channels_declared and agents_declared become
   true on this core, and an agent "use" question is answered by it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-account-agents-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHOP = _BRAINS / "Shop"
for d in (_STATE, SHOP / "agents", SHOP / "workflows", SHOP / "notes", _BRAINS / "Brain Default"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import account_agents       # noqa: E402
import accounts             # noqa: E402
import channel_holder       # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import own_sub_brain        # noqa: E402
import page_slots           # noqa: E402
import plugins_host         # noqa: E402
import tasks                # noqa: E402
import turn_context         # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


OWNER_PW = "matkhau-chu-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
c.write_settings(cfg)
accounts.create("lan", "Lan", "matkhau-lan-1")
accounts.create("minh", "Minh", "matkhau-minh-1")
access.clear_provider()
access.set_loader(None)
LANB = Path(own_sub_brain.create("lan", "Shop")["path"])

(SHOP / "agents" / "ban-hang.md").write_text("---\nname: Ban hang\nrole: Tu van khach\n---\nNoi ngan gon.\n",
                                              encoding="utf-8")
(SHOP / "agents" / "ke-toan.md").write_text("---\nname: Ke toan\n---\nSo sach.\n", encoding="utf-8")
(SHOP / "workflows" / "chot-don.md").write_text("---\nname: Chot don\n---\nBuoc 1.\n", encoding="utf-8")

OWNER = identity.owner("session")
MINH = identity.user("minh", "session")
LAN = identity.user("lan", "session")
ASKED = []
# (user, what, action, item or "*")
AGENT = {("minh", "agent", "use", "ban-hang"), ("minh", "workflow", "use", "*"), ("minh", "agent", "edit", "moi"),
         ("minh", "agent", "delete", "ke-toan"), ("minh", "agent", "use", "ke-toan"), ("lan", "agent", "share", "*")}
CHANNEL = {("minh", "telegram:111")}
INBOX = {("minh", "telegram:111"), ("minh", "telegram:222")}
BRAIN = {("minh", "Shop")}


def provider(q):
    ASKED.append(dict(q))
    kind, uid = q.get("kind"), q.get("user_id")
    if kind == "agent":
        if q.get("brain") == "boom":
            raise RuntimeError("provider broke")
        return any((uid, q["what"], q["action"], it) in AGENT for it in (q.get("item"), "*"))
    if kind == "channel_account":
        return (uid, q.get("channel_account")) in CHANNEL
    if kind == "inbox":
        return (uid, q.get("channel_account")) in INBOX and q.get("level") in ("view", "reply")
    if kind == "brain":
        return (uid, q.get("brain")) in BRAIN
    if kind == "brain_write":
        return False
    return kind in ("route", "socket", "channel")


def asked(kind):
    return [q for q in ASKED if q.get("kind") == kind]


# ---- 1. the agent question ----
check("1. a bad what or action is no for the owner too", not access.agent_allowed(OWNER, "skill", "use", "Shop")
      and not access.agent_allowed(OWNER, "agent", "run", "Shop") and not access.agent_allowed(OWNER, "agent", "use", ""))
check("1. the owner: yes", access.agent_allowed(OWNER, "agent", "delete", "Shop", "x"))
check("1. no provider: no", not access.agent_allowed(MINH, "agent", "use", "Shop", "ban-hang"))
access.set_provider(provider, "biz", kinds=["inbox"])
ASKED.clear()
check("1. not declared: no, and not asked", not access.agent_allowed(MINH, "agent", "use", "Shop", "ban-hang")
      and not asked("agent"))
check("1. not declared: its own Sub Brain is no too", not access.agent_allowed(LAN, "agent", "use", LANB.name))
access.set_provider(provider, "biz", kinds=["inbox", "agent", "channel_account"])
ASKED.clear()
check("1. declared: yes when the provider says so", access.agent_allowed(MINH, "agent", "use", "Shop", "ban-hang"))
q = asked("agent")[-1] if asked("agent") else {}
check("1. the question's keys", {k: q.get(k) for k in ("need", "kind", "what", "action", "brain", "brain_kind", "item",
                                                       "user_id")}
      == {"need": "member", "kind": "agent", "what": "agent", "action": "use", "brain": "Shop", "brain_kind": "main",
          "item": "ban-hang", "user_id": "minh"} and "version" in q and "via" in q, q)
check("1. a provider no is no", not access.agent_allowed(MINH, "agent", "edit", "Shop", "ban-hang"))
check("1. a brain it may not open is no", not access.agent_allowed(LAN, "agent", "share", "Shop", "x"))
check("1. a provider that raises: no", not access.agent_allowed(MINH, "agent", "use", "boom", "x"))
ASKED.clear()
check("1. its own Sub Brain: use without asking", access.agent_allowed(LAN, "agent", "use", LANB.name, "a")
      and access.agent_allowed(LAN, "workflow", "delete", LANB.name, "a") and not asked("agent"))
check("1. its own Sub Brain: share is asked", access.agent_allowed(LAN, "agent", "share", LANB.name, "a")
      and asked("agent") and asked("agent")[-1]["brain_kind"] == "sub")
ASKED.clear()
check("1. another account's Sub Brain: no, not asked", not access.agent_allowed(MINH, "agent", "use", LANB.name)
      and not asked("agent"))
accounts.set_status("minh", accounts.LOCKED)
check("1. a locked account: no", not access.agent_allowed(MINH, "agent", "use", "Shop", "ban-hang"))
accounts.set_status("minh", accounts.ACTIVE)
check("1. NOBODY: no", not access.agent_allowed(identity.NOBODY, "agent", "use", "Shop"))

# ---- 2. the channel_account question ----
check("2. an empty id or bad action is no for the owner too", not access.channel_account_allowed(OWNER, "")
      and not access.channel_account_allowed(OWNER, "telegram:111", "delete"))
check("2. the owner: yes", access.channel_account_allowed(OWNER, "telegram:111"))
ASKED.clear()
check("2. declared: asked, yes for the handed one", access.channel_account_allowed(MINH, "telegram:111")
      and asked("channel_account")[-1] == {**asked("channel_account")[-1], "kind": "channel_account",
                                           "channel_account": "telegram:111", "action": "manage", "need": "member"})
check("2. ... no for another", not access.channel_account_allowed(MINH, "telegram:222"))
access.set_provider(provider, "biz", kinds=["inbox"])
check("2. not declared: no", not access.channel_account_allowed(MINH, "telegram:111"))
access.clear_provider()
check("2. no provider: no", not access.channel_account_allowed(MINH, "telegram:111"))
access.set_provider(provider, "biz", kinds=["inbox", "agent", "channel_account"])


# ---- 3. the hub's write gate ----
def turn_for(user_id, root, sid="s1"):
    t = turn_context.make("web", session_id=sid, chat_id=sid, la_chu=(user_id == "owner"))
    t["user_id"] = user_id
    t["brain"] = str(root)
    t["brain_name"] = account_agents.brain_name(root)
    return t


def hub_write(user_id, rel, root=SHOP):
    tok = turn_context.bind(turn_for(user_id, root))
    try:
        return mcp_hub._account_write_refusal(str(Path(root) / rel), str(root), None)
    finally:
        turn_context.reset(tok)


check("3. the brain is named as in the list", account_agents.brain_name(SHOP) == "Shop", account_agents.brain_name(SHOP))
check("3. edit granted: a new agent may be written", hub_write("minh", "agents/moi.md") == "")
au = account_agents.authors()
check("3. ... its author is not recorded before the write (account_agents.wrote records it after)",
      not any(a.get("slug") == "moi" for a in au) and not (SHOP / ".agent_authors.json").exists(), au)
check("3. edit not granted: refused", hub_write("minh", "agents/ban-hang.md").startswith("ERROR"))
check("3. an instruction file keeps the old rule", hub_write("minh", "agents/AGENTS.md").startswith("ERROR"))
check("3. a nested file keeps the old rule", hub_write("minh", "agents/x/moi.md").startswith("ERROR"))
check("3. another folder keeps the old rule", hub_write("minh", "notes/moi.md").startswith("ERROR"))
check("3. the owner's turn is untouched", hub_write("owner", "agents/ban-hang.md") == "")
(_STATE / ".agent_authors.json").write_text("{not json", encoding="utf-8")
check("3. a damaged author store lists nothing", account_agents.authors() == [])
check("3. ... and refuses the write (fail closed)", hub_write("minh", "agents/moi.md").startswith("ERROR"))
(_STATE / ".agent_authors.json").write_text(json.dumps({"version": 2, "items": [
    {"brain": "Shop", "what": "agent", "slug": "x", "id": 3}, "bad", {"brain": "Shop", "what": "skill", "slug": "y",
                                                                       "id": "minh"}]}), encoding="utf-8")
check("3. damaged lines are skipped", account_agents.authors() == [], account_agents.authors())
(_STATE / ".agent_authors.json").unlink()


# ---- 4. the workflow tool ----
def as_turn(user_id, root, fn):
    tok = turn_context.bind(turn_for(user_id, root))
    try:
        return fn()
    finally:
        turn_context.reset(tok)


check("4. the tool is not hidden from accounts by name", "javis_workflow" not in mcp_hub.hidden_tools("minh"))
check("4. open under use on workflows of the turn's brain", as_turn("minh", SHOP,
                                                                     lambda: account_agents.workflow_tool_open("minh")))
check("4. closed for lan (no use there)", not as_turn("lan", SHOP, lambda: account_agents.workflow_tool_open("lan")))
check("4. closed outside a turn", not account_agents.workflow_tool_open("minh"))
check("4. only the bundled plugin's tool", account_agents.is_tool_of_plugin("javis_workflow", "javis-workflow", "bundled")
      and not account_agents.is_tool_of_plugin("javis_workflow", "fake", "user"))
plug = (ROOT / "system" / "plugins" / "javis-workflow" / "plugin.py").read_text(encoding="utf-8")
check("4. the plugin's second wall asks workflow use", "account_agents.allowed_in(who, account_agents.WORKFLOW, "
      "account_agents.USE" in plug)

# ---- 5. persona, chats, the list ----
tf = tasks.TasksFeature.__new__(tasks.TasksFeature)
job = {"id": "j1", "user_id": "minh", "metadata": {"agent": {"slug": "ban-hang"}}}
check("5. an account's job given to an agent it may use runs as it",
      "Ban hang" in tf._account_persona(job, str(SHOP), "minh"))
job2 = {"id": "j2", "user_id": "lan", "metadata": {"agent": {"slug": "ban-hang"}}}
check("5. ... not when it may not", tf._account_persona(job2, str(SHOP), "lan") == "")
check("5. a job with no agent: plain", tf._account_persona({"id": "j3"}, str(SHOP), "minh") == "")
it = account_agents.items("minh", SHOP)
check("5. the list holds only what it may use", [a["slug"] for a in it["agents"]] == ["ban-hang", "ke-toan"]
      and [w["slug"] for w in it["workflows"]] == ["chot-don"], it)
check("5. ... with no edit or delete on items it did not make", [(a["edit"], a["delete"]) for a in it["agents"]]
      == [(False, False), (False, False)], it)
check("5. a brain it may not open lists nothing", account_agents.items("lan", SHOP)["agents"] == [])
check("5. delete refused without the right", account_agents.delete_item("minh", SHOP, "agent", "ban-hang") == "forbidden"
      and (SHOP / "agents" / "ban-hang.md").exists())
check("5. a bad slug is a bad request", account_agents.delete_item("minh", SHOP, "agent", "../x") == "bad_request")


def session_for(user, pw):
    client = TestClient(main.app)
    r = client.post("/auth/login", data={"username": user, "password": pw}, headers={"host": "localhost"})
    return client, r.status_code


H = {"host": "localhost"}
minh_cl, st = session_for("minh", "matkhau-minh-1")
lan_cl, st2 = session_for("lan", "matkhau-lan-1")
check("5. the accounts sign in", st == 200 and st2 == 200, (st, st2))
r = minh_cl.get("/me/agents?brain=" + str(SHOP), headers=H)
check("5. GET /me/agents", r.status_code == 200 and [a["slug"] for a in r.json()["agents"]] == ["ban-hang", "ke-toan"]
      and r.json().get("brain") == "Shop", r.text)
r = minh_cl.get("/me/agents?brain=*", headers=H)
check("5. every brain it may open, its default one closed to it: each item names its brain", r.status_code == 200
      and [a["slug"] for a in r.json()["agents"]] == ["ban-hang", "ke-toan"]
      and {a["brain_ui"] for a in r.json()["agents"]} == {"path:" + str(SHOP.resolve())}
      and [w["brain_name"] for w in r.json()["workflows"]] == ["Shop"], r.text)
r = lan_cl.get("/me/agents?brain=*", headers=H)
check("5. ... nothing of a brain it may not open", r.status_code == 200 and not [
    a for part in ("agents", "workflows") for a in r.json()[part] if a["brain_name"] == "Shop"], r.text)
r = lan_cl.get("/me/agents?brain=" + str(SHOP), headers=H)
check("5. a brain it may not open: 403", r.status_code == 403, r.text)
r = minh_cl.post("/me/sessions/new", json={"brain": str(SHOP), "agent": "ban-hang"}, headers=H)
sid = r.json().get("id") if r.status_code == 200 else ""
check("5. a chat with a partner it may use", r.status_code == 200 and sid, r.text)
r = minh_cl.post("/me/sessions/new", json={"brain": str(SHOP), "agent": "chot-don"}, headers=H)
check("5. a partner it may not use (or that is no agent): 404", r.status_code == 404, r.text)
check("5. ... and the reason is about the item, not a chat", "Mục này" in r.text or "This item" in r.text, r.text)
r = minh_cl.post("/me/sessions/new", json={"brain": str(SHOP), "agent": "../x"}, headers=H)
check("5. a bad slug: 400", r.status_code == 400, r.text)
again = minh_cl.post("/me/sessions/new", json={"brain": str(SHOP), "agent": "ban-hang"}, headers=H).json()
check("5. ... its empty chat with that partner is handed back, not doubled", again.get("id") == sid
      and again.get("reused") is True, again)
other = minh_cl.post("/me/sessions/new", json={"brain": str(SHOP), "agent": "ke-toan"}, headers=H).json()
check("5. ... another partner gets its own", other.get("id") and other["id"] != sid, other)
check("5. ... named after the partner", main.get_store().get_session(sid).get("title") == "Ban hang")
check("5. the partner block of that chat", "Ban hang" in str(main._member_partner("minh", sid, str(SHOP))))
AGENT.discard(("minh", "agent", "use", "ban-hang"))
check("5. taken back: the chat does not run as it", main._member_partner("minh", sid, str(SHOP)) is None)
AGENT.add(("minh", "agent", "use", "ban-hang"))
r = minh_cl.post("/me/agents/delete", json={"brain": str(SHOP), "what": "agent", "slug": "ban-hang"}, headers=H)
check("5. delete without the right: 404", r.status_code == 404 and (SHOP / "agents" / "ban-hang.md").exists(), r.text)
r = minh_cl.post("/me/agents/delete", json={"brain": str(SHOP), "what": "agent", "slug": "ke-toan"}, headers=H)
check("5. delete with the right, of an item it did not make: 404", r.status_code == 404
      and (SHOP / "agents" / "ke-toan.md").exists(), r.text)
owner_cl, _s = session_for("admin", OWNER_PW)
check("5. the owner keeps its pages: 400 here", owner_cl.get("/me/agents", headers=H).status_code == 400)

# ---- 6. a channel handed to one person ----
check("6. no holder call: nobody", channel_holder.holder("telegram:111") == "")
pctx = plugins_host.PluginContext("biz", "pack", plugins_host.STATE_DIR, None)
user_ctx = plugins_host.PluginContext("biz", "user", plugins_host.STATE_DIR, None)
try:
    user_ctx.register_channel_holder(lambda cid: "minh")
    check("6. a user plugin may not register a holder", False)
except PermissionError:
    check("6. a user plugin may not register a holder", True)
HOLD = {"telegram:111": "minh", "telegram:222": "lan", "telegram:333": "owner"}


def holder_fn(cid):
    if cid == "telegram:boom":
        raise RuntimeError("broken")
    return HOLD.get(cid, "")


pctx.register_channel_holder(holder_fn)
check("6. the provider's holder", channel_holder.holder("telegram:111") == "minh")
check("6. a holder that does not see the chats is nobody", channel_holder.holder("telegram:222") == "")
check("6. the owner is never a holder", channel_holder.holder("telegram:333") == "")
check("6. a call that raises is nobody", channel_holder.holder("telegram:boom") == "")
accounts.set_status("minh", accounts.LOCKED)
check("6. a locked holder is nobody", channel_holder.holder("telegram:111") == "")
accounts.set_status("minh", accounts.ACTIVE)
minh_cl, _st = session_for("minh", "matkhau-minh-1")    # a lock ends its sessions
access.clear_provider()
access.set_provider(provider, "other", kinds=["inbox", "agent", "channel_account"])
check("6. another provider: nobody", channel_holder.holder("telegram:111") == "" and not channel_holder.active())
access.clear_provider()
access.set_provider(provider, "biz", kinds=["inbox", "agent"])
check("6. channel_account not declared: nobody", channel_holder.holder("telegram:111") == "")
access.set_provider(provider, "biz", kinds=["inbox", "agent", "channel_account"])
import inbox  # noqa: E402
before = len(inbox.danh_sach(limit=500, user="minh"))
check("6. a notice goes to the holder", channel_holder.notify("telegram:111", "Khach can nguoi"))
check("6. ... at most once a minute per channel", not channel_holder.notify("telegram:111", "Lan nua"))
time.sleep(0.5)
items_m = inbox.danh_sach(limit=500, user="minh")
check("6. ... in the holder's own bell", len(items_m) == before + 1 and "Khach can nguoi" in json.dumps(items_m,
                                                                                                    ensure_ascii=False),
      items_m)
check("6. ... not in the owner's", not any("Khach can nguoi" in json.dumps(x, ensure_ascii=False)
                                           for x in inbox.danh_sach(limit=500, user="owner")))
names = pctx.channel_accounts()
check("6. ctx.channel_accounts is a list of {id, name, channel}", isinstance(names, list)
      and all(set(x) == {"id", "name", "channel"} for x in names), names)

import chatbot_store  # noqa: E402
import chatbot_runtime  # noqa: E402
bots_saved = chatbot_store.list_bots
BOTS = [{"id": "b1", "name": "Bot shop", "enabled": False, "brain": str(SHOP), "agent": {"slug": "", "brain": str(SHOP)},
         "accounts": [{"id": "111", "channel": "telegram", "label": "@shop"}], "muc_quyen": "full", "token": "x"},
        {"id": "b2", "name": "Bot hai", "enabled": False,
         "accounts": [{"id": "111", "channel": "telegram"}, {"id": "222", "channel": "telegram"}]}]
chatbot_store.list_bots = lambda: [dict(b) for b in BOTS]
got = channel_holder.bots_of("minh")
check("6. bots_of: only bots whose every channel is handed", [b["id"] for b in got] == ["b1"], got)
check("6. ... with the safe fields only", "token" not in got[0] and "muc_quyen" not in got[0], got)
check("6. the owner gets none here", channel_holder.bots_of("owner") == [])
check("6. a patch naming another field is refused whole", channel_holder.clean_patch({"enabled": True,
                                                                                      "muc_quyen": "full"}) is None)
r = minh_cl.get("/me/channel-bots", headers=H)
check("6. GET /me/channel-bots", r.status_code == 200 and [b["id"] for b in r.json()["bots"]] == ["b1"]
      and [a["slug"] for a in r.json()["bots"][0]["agents"]] == ["ban-hang", "ke-toan"], r.text)
saved_get, saved_upd = chatbot_store.get_bot, chatbot_store.update_bot
PATCHES = []
chatbot_store.get_bot = lambda bid: next((dict(b) for b in BOTS if b["id"] == bid), None)
chatbot_store.update_bot = lambda bid, patch: (PATCHES.append((bid, dict(patch))) or (True, ""))
r = minh_cl.post("/me/channel-bots/b1", json={"muc_quyen": "full"}, headers=H)
check("6. an owner-only field: 400", r.status_code == 400 and not PATCHES, r.text)
r = minh_cl.post("/me/channel-bots/b2", json={"agent_slug": "ban-hang"}, headers=H)
check("6. a bot not wholly handed: 404", r.status_code == 404 and not PATCHES, r.text)
r = minh_cl.post("/me/channel-bots/b1", json={"agent_slug": "chot-don"}, headers=H)
check("6. a partner it may not use: 403", r.status_code == 403 and not PATCHES, r.text)
r = minh_cl.post("/me/channel-bots/b1", json={"agent_slug": "ban-hang"}, headers=H)
check("6. a partner it may use is saved", r.status_code == 200 and PATCHES == [("b1", {"agent_slug": "ban-hang"})],
      r.text)
r = lan_cl.post("/me/channel-bots/b1", json={"agent_slug": "ban-hang"}, headers=H)
check("6. another account: 404", r.status_code == 404, r.text)
chatbot_store.list_bots, chatbot_store.get_bot, chatbot_store.update_bot = bots_saved, saved_get, saved_upd

# the hook in the owner's notices
calls = []
saved_notify = channel_holder.notify
channel_holder.notify = lambda cid, text, **kw: calls.append((cid, text)) or True
chatbot_runtime._notify_holder({"id": "b1", "accounts": []}, {"account_id": "111", "_kenh": "telegram"})
channel_holder.notify = saved_notify
check("6. the owner's notice of a bot also asks the holder", calls and calls[0][0] == "telegram:111", calls)

# ---- 7. page slots ----
for bad in ("/ext/other/x.js", "/ext/biz/../x.js", "/ext/biz/x.css", "https://e.com/x.js"):
    try:
        pctx.register_page_slot("chatbot.channel_account", bad)
        check(f"7. refused: {bad}", False)
    except ValueError:
        check(f"7. refused: {bad}", True)
try:
    pctx.register_page_slot("models.ai", "/ext/biz/x.js")
    check("7. an unknown slot is refused", False)
except ValueError:
    check("7. an unknown slot is refused", True)
pctx.register_page_slot("chatbot.channel_account", "/ext/biz/kenh.js")
check("7. listed", page_slots.listing() == [{"slot": "chatbot.channel_account", "plugin": "biz", "src": "/ext/biz/kenh.js"}])
check("7. served to the owner", owner_cl.get("/ui/page-slots", headers=H).json().get("slots") == page_slots.listing())
check("7. not to an account", minh_cl.get("/ui/page-slots", headers=H).status_code == 403)
for fn in reversed(pctx._on_unload):
    fn()
check("7. unload removes the slot and the holder", page_slots.listing() == [] and channel_holder.holder("telegram:111") == "")

if _fails:
    print(f"\nFAILED: {_fails}")
    raise SystemExit(1)
print("\nALL OK")
