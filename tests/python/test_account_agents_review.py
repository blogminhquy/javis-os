"""Review of partners and handed channels (2026-12-22): one section per review item, each failing without its fix.

    python tests/run.py account_agents_review      (no network)

1. An account's chat with a partner lives on `member-agent:<slug>`: no owner-side reader of `agent:<slug>` chats (job
   results, pulse, notices, the Partners page history) and no owner chat list picks it; a member chat on the owner's
   channel never runs as a partner.
2. Javis Core's file is never an account's item, under any spelling.
3. An account edits only what it made; what it writes is a draft outside the brain that no owner-side path reads
   until the owner approves the hash it saw; a later edit is a new draft while the approved file keeps running; a
   bot's partner is never a draft; a Sub Brain item that would shadow its main brain's is refused.
4. A Sub Brain lists its main brain's items only for an account that may open the main brain.
5. An inherited item is asked "use" on the main brain, the account's own Sub Brain included.
6. A brain with only the legacy `Javis/agents` keeps it: an account's item is listed from there and approved into it.
7. Holder notices: once per (channel account, chat), opening the chat in the holder's own inbox, in words that name
   no page the holder cannot open.
8. The author is recorded after the write only; '|' and format characters are no slug; keys are fields.
9. Deleting keeps the item in a trash the owner restores; the card says accounts do not run workflows.
10. One request asks the provider each question once.
12. (2026-12-31) An account's chat does not open, list or search the file of a partner or workflow it did not make, in any
    spelling of its folder; its own stays open to it. What the owner deletes, or makes anew under the same name, is the
    owner's: the account that made the old one can no longer read or change it. The owner approves only what it could
    read whole, a character nobody sees is written out for it, and a draft written during the approval stays waiting.
13. The same on the ways that call nothing: a file that comes into the brain without an approval is the owner's (its
    chat, the file page, a copy into a Sub Brain), and so is one made after an approved file was deleted. The owner's
    save of an account's partner leaves it that account's. A deleted brain takes its records along. A header that would
    break a page or fill the memory breaks neither list and is not approved.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time
import traceback
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-account-review-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHOP, OLD = _BRAINS / "Shop", _BRAINS / "Old"
for d in (_STATE, SHOP / "agents", SHOP / "workflows", OLD / "Javis" / "agents", _BRAINS / "Brain Default"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import account_agents       # noqa: E402
import accounts             # noqa: E402
import channel_holder       # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import own_sub_brain        # noqa: E402
import turn_context         # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def safe(name, fn, detail=None):
    """`check` of fn(), a failure when it raises (an API the fix adds is missing without it)."""
    try:
        ok = bool(fn())
    except Exception as e:  # noqa: BLE001
        print(f"FAIL {name}  raised {type(e).__name__}: {e}")
        traceback.print_exc(limit=2)
        _fails.append(name)
        return
    check(name, ok, detail() if (detail and not ok) else "")


OWNER_PW = "matkhau-chu-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
c.write_settings(cfg)
accounts.create("lan", "Lan", "matkhau-lan-1")
accounts.create("minh", "Minh", "matkhau-minh-1")
access.clear_provider()
access.set_loader(None)
LANB = Path(own_sub_brain.create("lan", "Shop")["path"])
MINHB = Path(own_sub_brain.create("minh", "Shop")["path"])

(SHOP / "agents" / "ban-hang.md").write_text("---\nname: Ban hang\n---\nNoi ngan gon.\n", encoding="utf-8")
(SHOP / "agents" / "ke-toan.md").write_text("---\nname: Ke toan\n---\nSo sach.\n", encoding="utf-8")
(SHOP / "agents" / "javis-core.md").write_text("---\nname: Javis Core\n---\nCore.\n", encoding="utf-8")
(OLD / "Javis" / "agents" / "cu.md").write_text("---\nname: Cu\n---\nCu.\n", encoding="utf-8")

ASKED = []
AGENT = {("minh", "agent", "use", "*"), ("minh", "agent", "edit", "*"), ("minh", "agent", "delete", "*"),
         ("minh", "workflow", "use", "*")}
CHANNEL = {("minh", "telegram:111")}
INBOX = {("minh", "telegram:111"), ("minh", "telegram:112")}
BRAIN = {("minh", "Shop"), ("minh", "Old")}


def provider(q):
    ASKED.append(dict(q))
    kind, uid = q.get("kind"), q.get("user_id")
    if kind == "agent":
        if (uid, q["what"], q["action"], q.get("item")) in NO:
            return False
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


NO = set()
access.set_provider(provider, "biz", kinds=["inbox", "agent", "channel_account"])
H = {"host": "localhost"}


def session_for(user, pw):
    client = TestClient(main.app)
    r = client.post("/auth/login", data={"username": user, "password": pw}, headers=H)
    return client, r.status_code


minh_cl, _ = session_for("minh", "matkhau-minh-1")
owner_cl, _ = session_for("admin", OWNER_PW)


def turn_for(user_id, root):
    t = turn_context.make("web", session_id="s1", chat_id="s1", la_chu=(user_id == "owner"))
    t["user_id"] = user_id
    t["brain"] = str(root)
    t["brain_name"] = account_agents.brain_name(root)
    return t


def hub_call(user_id, root, tool, args):
    """Call a hub file tool as an account's turn in `root` (the member chat's tool set)."""
    tok = turn_context.bind(turn_for(user_id, root))
    try:
        _tools, route = mcp_hub._builtin_tools("full", str(root), for_bot=user_id != "owner")
        return str(asyncio.run(route[tool]["call"](args)))
    finally:
        turn_context.reset(tok)


def refusal(user_id, rel, root=SHOP):
    tok = turn_context.bind(turn_for(user_id, root))
    try:
        return mcp_hub._account_write_refusal(str(Path(root) / rel), str(root), None)
    finally:
        turn_context.reset(tok)


# ---- 1. member partner chats on their own channel ----
r = minh_cl.post("/me/sessions/new", json={"brain": str(SHOP), "agent": "ban-hang"}, headers=H)
sid = r.json().get("id") if r.status_code == 200 else ""
store = main.get_store()
row = store.get_session(sid) or {}
check("1. a member partner chat is on member-agent:<slug>", row.get("channel") == "member-agent:ban-hang", row)
keys = main._brain_keys(str(SHOP))
picked = [s["id"] for s in store.list_sessions(limit=200, brain=keys, include_archived=True, channel="agent:ban-hang")]
check("1. the owner's agent:<slug> readers (jobs, pulse, notices, history) never pick it", sid and sid not in picked,
      picked)
check("1. nor the owner's Chat page list", sid not in [s["id"] for s in store.list_sessions(limit=200, brain=keys)])
check("1. nor the owner's self-learning list", sid not in [s["id"] for s in store.list_sessions(limit=200, brain=keys,
                                                                                               channel="owner")])
safe("1. it runs as its partner", lambda: "Ban hang" in str(main._member_partner("minh", sid, str(SHOP))))
legacy = store.create_session(brain=main._brain_key(str(SHOP)), engine="", channel="agent:ban-hang", user_id="minh")
check("1. a member chat on the owner's agent: channel never runs as a partner",
      main._member_partner("minh", legacy, str(SHOP)) is None)

# ---- 2. Javis Core's file ----
for rel in ("agents/javis-core.md", "agents/Javis-Core.md", "agents/JAVIS-CORE.md", "agents/\uff2aavis-core.md"):
    check(f"2. refused: {rel}", refusal("minh", rel).startswith("ERROR"), refusal("minh", rel))
check("2. never listed nor an item", account_agents.item_of_rel("agents/Javis-Core.md") == ("", ""))

# ---- 3. own items only, drafts, approval ----
check("3. the owner's item is read-only to an account with edit", refusal("minh", "agents/ban-hang.md").startswith("ERROR"),
      refusal("minh", "agents/ban-hang.md"))
out = hub_call("minh", SHOP, "javis_write_file", {"path": "agents/moi.md", "content": "---\nname: Moi\n---\nBan dau.\n"})
check("3. an account writes a new partner", not out.startswith("ERROR"), out)
check("3. ... never into the brain", not (SHOP / "agents" / "moi.md").exists())
safe("3. ... but as its draft outside the brain", lambda: account_agents.draft_file("Shop", "agent", "moi") is not None)
check("3. no owner-side path reads it: the owner's agent file", main._agent_file(str(SHOP), "moi") is None)
check("3. ... nor the owner's partner list", "moi" not in [a["slug"] for a in main.agents_index(str(SHOP),
                                                                                              kem_prompt=False)])
it = {a["slug"]: a for a in account_agents.items("minh", SHOP)["agents"]}
check("3. the account lists it as its own, waiting", it.get("moi", {}).get("pending") is True
      and it["moi"].get("edit") is True, it.get("moi"))
safe("3. ... and its own chat uses it", lambda: "Ban dau" in account_agents.persona_block(str(SHOP), "moi", "minh"))
out = hub_call("minh", SHOP, "javis_read_file", {"path": "agents/moi.md"})
check("3. it reads its draft back", "Ban dau" in out, out)
r = minh_cl.post("/me/channel-bots/b1", json={"agent_slug": "moi"}, headers=H)
check("3. a member cannot open the owner's approval list", minh_cl.get("/account-items?brain=" + str(SHOP),
                                                                       headers=H).status_code in (401, 403))
r = owner_cl.get("/account-items?brain=" + str(SHOP), headers=H)
pend = {p["slug"]: p for p in (r.json().get("pending") or [])} if r.status_code == 200 else {}
check("3. the owner sees the draft to approve", "moi" in pend and pend["moi"].get("account") == "Minh", r.text)
h = pend.get("moi", {}).get("hash", "")
r = owner_cl.post("/account-items/approve", json={"brain": str(SHOP), "what": "agent", "slug": "moi", "hash": "0" * 64},
                  headers=H)
check("3. approving another hash than the draft's: refused", r.status_code == 409
      and not (SHOP / "agents" / "moi.md").exists(), r.text)
r = owner_cl.post("/account-items/approve", json={"brain": str(SHOP), "what": "agent", "slug": "moi", "hash": h},
                  headers=H)
check("3. approved: in the brain", r.status_code == 200 and (SHOP / "agents" / "moi.md").is_file(), r.text)
appr = json.loads((_STATE / ".agent_approvals.json").read_text(encoding="utf-8")) if (
    _STATE / ".agent_approvals.json").exists() else {}
check("3. ... the approval stored outside the brain with the hash", any(x.get("hash") == h for x in appr.get("items", [])),
      appr)
out = hub_call("minh", SHOP, "javis_edit_file", {"path": "agents/moi.md", "old_string": "Ban dau", "new_string": "Lan hai"})
check("3. a later edit by the account", not out.startswith("ERROR"), out)
check("3. ... leaves the approved file running unchanged", "Ban dau" in (SHOP / "agents" / "moi.md").read_text("utf-8"))
r = owner_cl.get("/account-items?brain=" + str(SHOP), headers=H)
pend = {p["slug"]: p for p in r.json().get("pending") or []}
check("3. ... and waits for the owner again", pend.get("moi", {}).get("update") is True, r.text)
safe("3. ... while its own chat already uses it", lambda: "Lan hai" in account_agents.persona_block(str(SHOP), "moi",
                                                                                                    "minh"))
hub_call("minh", SHOP, "javis_write_file", {"path": "agents/nhap.md", "content": "Chi la nhap.\n"})
import chatbot_store  # noqa: E402
BOTS = [{"id": "b1", "name": "Bot", "enabled": False, "brain": str(SHOP), "agent": {"slug": "", "brain": str(SHOP)},
         "accounts": [{"id": "111", "channel": "telegram"}]},
        {"id": "b2", "name": "Bot 2", "enabled": False, "brain": str(SHOP), "agent": {"slug": "", "brain": str(SHOP)},
         "accounts": [{"id": "111", "channel": "telegram"}]}]
saved = (chatbot_store.list_bots, chatbot_store.get_bot, chatbot_store.update_bot)
PATCHES = []
chatbot_store.list_bots = lambda: [dict(b) for b in BOTS]
chatbot_store.get_bot = lambda bid: next((dict(b) for b in BOTS if b["id"] == bid), None)
chatbot_store.update_bot = lambda bid, patch: (PATCHES.append((bid, dict(patch))) or (True, ""))
r = minh_cl.get("/me/channel-bots", headers=H)
slugs = [a["slug"] for a in (r.json().get("bots") or [{}])[0].get("agents", [])] if r.status_code == 200 else []
check("3. a bot's partner list holds no draft", "nhap" not in slugs and "moi" in slugs, slugs)
r = minh_cl.post("/me/channel-bots/b1", json={"agent_slug": "nhap"}, headers=H)
check("3. a draft is never picked for a bot", r.status_code == 403 and not PATCHES, r.text)
check("3. a Sub Brain item that would shadow the main brain's is refused",
      refusal("lan", "agents/ban-hang.md", LANB).startswith("ERROR"), refusal("lan", "agents/ban-hang.md", LANB))
check("3. ... a new name in its own Sub Brain is fine", refusal("lan", "agents/rieng.md", LANB) == "")

# ---- 4. readable_parent ----
lan_items = [a["slug"] for a in account_agents.items("lan", LANB)["agents"]]
check("4. an account that may not open the main brain sees none of its items", "ban-hang" not in lan_items, lan_items)
check("4. ... nor may use one", not account_agents.allowed_in("lan", "agent", "use", str(LANB), "ban-hang"))
SUBB = _BRAINS / "Shop Sub"
SUBB.mkdir()
import sub_brain  # noqa: E402
sub_brain.write_parent(SUBB, "Shop")
BRAIN.add(("lan", "Shop Sub"))
AGENT.add(("lan", "agent", "use", "*"))
sub_items = [a["slug"] for a in account_agents.items("lan", SUBB)["agents"]]
check("4. a shared Sub Brain whose main brain it may not open lists none of the main brain's items",
      "ban-hang" not in sub_items, sub_items)
safe("4. ... and reads none of them", lambda: account_agents.agent_file(str(SUBB), "ban-hang", "lan") is None)
AGENT.discard(("lan", "agent", "use", "*"))

# ---- 5. inherited items ask "use" on the main brain ----
NO.add(("minh", "agent", "use", "ke-toan"))
check("5. its own Sub Brain: an inherited item it may not use on the main brain is no",
      not account_agents.allowed_in("minh", "agent", "use", str(MINHB), "ke-toan"))
check("5. ... one it may use there is yes", account_agents.allowed_in("minh", "agent", "use", str(MINHB), "ban-hang"))
mine = [a["slug"] for a in account_agents.items("minh", MINHB)["agents"]]
check("5. ... and only that one is listed", "ban-hang" in mine and "ke-toan" not in mine, mine)
check("5. an inherited item is never edited from the Sub Brain",
      not account_agents.allowed_in("minh", "agent", "edit", str(MINHB), "ban-hang"))
NO.clear()

# ---- 6. legacy folder ----
old_items = [a["slug"] for a in account_agents.items("minh", OLD)["agents"]]
check("6. a legacy-only brain lists its Javis/agents items", "cu" in old_items, old_items)
out = hub_call("minh", OLD, "javis_write_file", {"path": "agents/moi-cu.md", "content": "Moi.\n"})
check("6. an account's write never creates agents/ beside Javis/agents", not out.startswith("ERROR")
      and not (OLD / "agents").exists(), out)
r = owner_cl.get("/account-items?brain=" + str(OLD), headers=H)
p6 = {p["slug"]: p for p in r.json().get("pending") or []}
r = owner_cl.post("/account-items/approve", json={"brain": str(OLD), "what": "agent", "slug": "moi-cu",
                                                  "hash": p6.get("moi-cu", {}).get("hash", "")}, headers=H)
check("6. approved into the folder the app reads", r.status_code == 200
      and (OLD / "Javis" / "agents" / "moi-cu.md").is_file() and not (OLD / "agents").exists(), r.text)

# ---- 7. holder notices ----
import inbox  # noqa: E402
import chatbot_runtime  # noqa: E402
import routes  # noqa: E402,F401
pctx = __import__("plugins_host").PluginContext("biz", "pack", __import__("plugins_host").STATE_DIR, None)
pctx.register_channel_holder(lambda cid: "minh" if cid.startswith("telegram:11") else "")
safe("7. two customers of one channel both ring", lambda: channel_holder.notify("telegram:111", "a", chat="c1")
     and channel_holder.notify("telegram:111", "b", chat="c2"))
safe("7. one customer twice rings once", lambda: not channel_holder.notify("telegram:111", "c", chat="c1"))
safe("7. a notice with its chat links to the holder's own inbox",
     lambda: channel_holder.notify("telegram:112", "d", chat="c9", conversation=42))
time.sleep(0.5)
bell = inbox.danh_sach(limit=500, user="minh")
check("7. ... me-inbox:<id>", any(x.get("channel") == "me-inbox:42" for x in bell), bell)
calls = []
saved_notify = channel_holder.notify
channel_holder.notify = lambda cid, text, **kw: calls.append((cid, text, kw)) or True
try:
    chatbot_runtime._notify_holder({"id": "b1", "name": "Bot"}, {"account_id": "111", "_kenh": "telegram",
                                                                 "user_name": "Hoa", "chat_id": "c1"})
except TypeError:
    calls.append(("old", "", {}))
finally:
    channel_holder.notify = saved_notify
check("7. the holder's words name no page it cannot open", calls and calls[0][0] == "telegram:111"
      and "Chatbot" not in calls[0][1] and "Hoa" in calls[0][1] and calls[0][2].get("chat") == "c1", calls)
js = (ROOT / "dashboard" / "notifications.js").read_text(encoding="utf-8")
check("7. the bell opens it in the member inbox", "me-inbox:" in js and "JavisMemberInbox" in js)

# ---- 8. author records ----
for bad in ("a|b", "a\u200bb", "a\u202eb", "a\u2066b", "a\ufeffb"):
    check(f"8. not a slug: {bad!r}", not account_agents.slug_ok(bad))
before = account_agents.authors()
check("8. letting a write through records nothing", refusal("minh", "agents/sau.md") == ""
      and not any(a["slug"] == "sau" for a in account_agents.authors()), account_agents.authors())
check("8. ... the write does", not hub_call("minh", SHOP, "javis_write_file", {"path": "agents/sau.md", "content": "x"})
      .startswith("ERROR") and any(a["slug"] == "sau" and a["id"] == "minh" for a in account_agents.authors()))
account_agents.record_author("Sh|op", "agent", "x", "minh")
check("8. a brain name with '|' is kept whole (keys are fields)",
      any(a["brain"] == "Sh|op" and a["slug"] == "x" for a in account_agents.authors()), account_agents.authors())
raw = json.loads((_STATE / ".agent_authors.json").read_text(encoding="utf-8"))
check("8. ... stored as records", isinstance(raw, dict) and isinstance(raw.get("items"), list), raw)

# ---- 9. trash and restore; the card's words ----
r = minh_cl.post("/me/agents/delete", json={"brain": str(SHOP), "what": "agent", "slug": "moi"}, headers=H)
check("9. an account deletes its own item", r.status_code == 200 and not (SHOP / "agents" / "moi.md").exists(), r.text)
r = owner_cl.get("/account-items?brain=" + str(SHOP), headers=H)
trash = [x for x in (r.json().get("trash") or []) if x.get("slug") == "moi"] if r.status_code == 200 else []
check("9. ... kept in the owner's trash", trash and any(x.get("kind") == "live" for x in trash), r.text)
live = next((x for x in trash if x.get("kind") == "live"), {})
r = owner_cl.post("/account-items/restore", json={"brain": str(SHOP), "id": live.get("id", "")}, headers=H)
check("9. the owner restores it", r.status_code == 200 and (SHOP / "agents" / "moi.md").is_file(), r.text)
check("9. ... with its author back", any(a["slug"] == "moi" and a["id"] == "minh" for a in account_agents.authors()))
vi = json.loads((ROOT / "dashboard" / "i18n" / "vi.json").read_text(encoding="utf-8"))
en = json.loads((ROOT / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8"))
check("9. the page says only the owner runs workflows", "Chỉ chủ máy chạy" in vi["ws.member_wf_owner"]
      and "Only the owner runs workflows" in en["ws.member_wf_owner"], vi["ws.member_wf_owner"])

# ---- 10. one question once per request ----
for i in range(6):
    (SHOP / "agents" / f"them-{i}.md").write_text(f"---\nname: Them {i}\n---\nx\n", encoding="utf-8")
ASKED.clear()
r = minh_cl.get("/me/channel-bots", headers=H)
qs = [json.dumps({k: v for k, v in q.items() if k not in ("via",)}, sort_keys=True) for q in ASKED
      if q.get("kind") in ("agent", "channel_account")]
check("10. /me/channel-bots asks each question once (two bots, one brain, one channel)", r.status_code == 200
      and qs and len(qs) == len(set(qs)), [q for q in set(qs) if qs.count(q) > 1][:3])
ASKED.clear()
listed = account_agents.items("minh", SHOP)
qs = [json.dumps(q, sort_keys=True) for q in ASKED if q.get("kind") == "agent"]
made = {a["slug"] for a in account_agents.authors() if a["brain"] == "Shop" and a["id"] == "minh"}
wasted = [q for q in ASKED if q.get("kind") == "agent" and q.get("action") in ("edit", "delete")
          and q.get("item") not in made]
check("10. items() asks each question once", qs and len(qs) == len(set(qs)),
      [q for q in set(qs) if qs.count(q) > 1][:3])
check("10. ... and never edit or delete on items it did not make", not wasted and len(listed["agents"]) > 6,
      wasted[:3])
chatbot_store.list_bots, chatbot_store.get_bot, chatbot_store.update_bot = saved

# ---- 11. the Partners page: every brain the account may open (GET /me/agents?brain=*, 2026-12-24) ----
DEF = Path(main._default_brain_dir())
for _d, _slug, _name in ((DEF, "chung", "Chung cua may"), (DEF, "thu-ky", "Thu ky"), (MINHB, "chung", "Chung cua Minh")):
    (_d / "agents").mkdir(parents=True, exist_ok=True)
    (_d / "agents" / f"{_slug}.md").write_text(f"---\nname: {_name}\n---\nx\n", encoding="utf-8")
BRAIN.add(("minh", account_agents.brain_name(DEF)))
r = minh_cl.get("/me/agents?brain=*", headers=H)
rows = r.json().get("agents") or []
mine = [a for a in rows if a["slug"] == "moi"]
check("11. its own item of the main brain keeps its own row, with Delete", len(mine) == 1 and mine[0]["delete"] is True
      and mine[0]["brain_path"] == main._brain_key(str(SHOP)), mine)
got = [a for a in rows if a["slug"] == "ban-hang"]
check("11. an item its Sub Brain reads from the main brain is listed once, in the Sub Brain", len(got) == 1
      and got[0]["brain_path"] == main._brain_key(str(MINHB)), got)
sek = next((a for a in rows if a["slug"] == "thu-ky"), {})
check("11. the install's default brain is named by its folder", sek.get("brain_path") == main._brain_key(str(DEF)), sek)
same = sorted((a["name"], a["brain_path"]) for a in rows if a["slug"] == "chung")
check("11. the same slug in two brains is two items", len(same) == 2, same)
for a in [x for x in rows if x["slug"] in ("chung", "thu-ky", "moi", "ban-hang")]:
    r = minh_cl.post("/me/sessions/new", json={"brain": a["brain_path"], "agent": a["slug"]}, headers=H)
    row = main.get_store().get_session(r.json().get("id") or "") or {}
    check(f"11. Chat opens {a['name']} in its own brain", r.status_code == 200 and row.get("title") == a["name"]
          and row.get("brain") == a["brain_path"], (r.text, row.get("title"), row.get("brain")))
(DEF / "agents" / "thu-ky.md").write_text("---\nname: Thu ky moi\n---\nx\n", encoding="utf-8")
r = minh_cl.post("/me/sessions/new", json={"brain": str(DEF), "agent": "thu-ky"}, headers=H)
check("11. a renamed partner: its empty chat follows", r.json().get("reused") is True
      and main.get_store().get_session(r.json()["id"]).get("title") == "Thu ky moi", r.text)
few = minh_cl.get("/me/agents?brain=*&first=1", headers=H).json()
check("11. first=1 stops at the first brain with an item", few["agents"]
      and len({a["brain_path"] for a in few["agents"] + few["workflows"]}) == 1, few)
kho, tro = _BRAINS / "Kho kin", _BRAINS / "Tro kho"
(kho / "agents").mkdir(parents=True)
(kho / "agents" / "bi-mat.md").write_text("---\nname: Bi mat\n---\nx\n", encoding="utf-8")
try:
    tro.symlink_to(kho, target_is_directory=True)
except OSError:
    tro = None    # no right to make links (Windows)
if tro:
    BRAIN.add(("minh", "Tro kho"))
    rows = minh_cl.get("/me/agents?brain=*", headers=H).json()["agents"]
    dead = [a for a in rows if minh_cl.post("/me/sessions/new", json={"brain": a["brain_path"], "agent": a["slug"]},
                                            headers=H).status_code != 200]
    check("11. a brain linked to one the account may not open lists no row that is then refused", rows and not dead, dead)
    BRAIN.discard(("minh", "Tro kho"))
import unicodedata    # noqa: E402
_nfd = unicodedata.normalize("NFD", "vi\u1ebft")
(SHOP / "agents" / f"{_nfd}.md").write_text("---\nname: Tu Mac\n---\nx\n", encoding="utf-8")
account_agents.set_author("Shop", "agent", _nfd, "minh")
out = hub_call("minh", SHOP, "javis_write_file", {"path": f"agents/{_nfd}.md", "content": "---\nname: Tu Mac\n---\ny\n"})
rows = [a for a in minh_cl.get("/me/agents?brain=*", headers=H).json()["agents"] if a["name"] == "Tu Mac"]
check("11. a decomposed file name with a draft is listed once", len(rows) == 1 and rows[0]["pending"], (out, rows))
BRAIN.discard(("minh", account_agents.brain_name(DEF)))
r = minh_cl.get("/me/agents?brain=*", headers=H)
check("11. a brain taken back: none of its items", not [a for a in r.json()["agents"]
                                                       if a["brain_path"] == main._brain_key(str(DEF))], r.text)

# ---- 12. closed files, the owner's own deletes, what an approval covers ----
MARK = "CHI-DAN-CUA-CHU"
(SHOP / "agents" / "kin.md").write_text(f"---\nname: Kin\n---\n{MARK}\n", encoding="utf-8")
(SHOP / "workflows" / "quy-trinh.md").write_text(f"---\nname: Quy trinh\nsteps:\n- name: A\n  task: {MARK}\n---\n", encoding="utf-8")
(SHOP / "notes").mkdir(exist_ok=True)
(SHOP / "notes" / "chung.md").write_text(f"Ghi chu chung {MARK}\n", encoding="utf-8")
hub_call("minh", SHOP, "javis_write_file", {"path": "agents/cua-minh.md", "content": f"---\nname: Cua Minh\n---\nTu viet {MARK}\n"})
for rel in ("agents/kin.md", "agents/./kin.md", "workflows/quy-trinh.md", "notes/../agents/kin.md"):
    out = hub_call("minh", SHOP, "javis_read_file", {"path": rel})
    check(f"12. {rel} is closed to its chat", out.startswith("ERROR") and MARK not in out, out)
out = hub_call("minh", OLD, "javis_read_file", {"path": "Javis/agents/cu.md"})
check("12. ... in the legacy folder too", out.startswith("ERROR"), out)
out = hub_call("minh", MINHB, "javis_read_file", {"path": str(SHOP / "agents" / "kin.md")})
check("12. ... and through its Sub Brain", MARK not in out, out)
check("12. its own is open to it", MARK in hub_call("minh", SHOP, "javis_read_file", {"path": "agents/cua-minh.md"}))
check("12. the rest of the brain is as before", MARK in hub_call("minh", SHOP, "javis_read_file", {"path": "notes/chung.md"}))
out = hub_call("minh", SHOP, "javis_list_dir", {"path": "agents"})
check("12. a list names no closed one, and does name its own", "kin.md" not in out and "ban-hang.md" not in out and "moi.md" in out, out)
out = hub_call("minh", SHOP, "javis_search_files", {"pattern": MARK})
check("12. a search does not look into them", "chung.md" in out and "kin.md" not in out and "quy-trinh.md" not in out, out)
check("12. the owner's turn reads them all", MARK in hub_call("owner", SHOP, "javis_read_file", {"path": "agents/kin.md"}))


def waiting(slug, root=SHOP):
    rows = owner_cl.get("/account-items?brain=" + str(root), headers=H).json().get("pending") or []
    return next((p for p in rows if p["slug"] == slug), {})


def approve(slug, digest, what="agent"):
    return owner_cl.post("/account-items/approve", json={"brain": str(SHOP), "what": what, "slug": slug, "hash": digest}, headers=H)


def makes(slug, text):
    return hub_call("minh", SHOP, "javis_write_file", {"path": f"agents/{slug}.md", "content": f"---\nname: {slug}\n---\n{text}\n"})


makes("chuyen-chu", "cua minh")
approve("chuyen-chu", waiting("chuyen-chu").get("hash"))
makes("chuyen-chu", "ban sau cua minh")
check("12. approved, with a next draft waiting", (SHOP / "agents" / "chuyen-chu.md").is_file() and waiting("chuyen-chu").get("update") is True)
r = owner_cl.post("/agents/delete", data={"slug": "chuyen-chu", "brain": str(SHOP)}, headers=H)
check("12. the owner deletes it: its maker's record and draft go too", r.status_code == 200
      and account_agents.author_of("Shop", "agent", "chuyen-chu") == "" and not waiting("chuyen-chu"), r.text)
r = owner_cl.post("/agents", data={"name": "Chuyen chu", "role": "x", "prompt": MARK, "model": "sonnet", "brain": str(SHOP)}, headers=H)
check("12. the owner makes one of that name", r.json().get("slug") == "chuyen-chu", r.text)
out = hub_call("minh", SHOP, "javis_read_file", {"path": "agents/chuyen-chu.md"})
check("12. ... closed to the old maker", MARK not in out, out)
check("12. ... who may not edit or delete it", refusal("minh", "agents/chuyen-chu.md").startswith("ERROR")
      and not next(a for a in account_agents.items("minh", SHOP)["agents"] if a["slug"] == "chuyen-chu")["delete"])
gone = [x for x in owner_cl.get("/account-items?brain=" + str(SHOP), headers=H).json()["trash"] if x["slug"] == "chuyen-chu"]
check("12. the draft is in the owner's trash", len(gone) == 1 and gone[0]["kind"] == "draft", gone)
r = owner_cl.post("/account-items/restore", json={"brain": str(SHOP), "id": gone[0]["id"] if gone else ""}, headers=H)
check("12. ... and does not come back beside the owner's own", r.status_code in (404, 409)
      and account_agents.author_of("Shop", "agent", "chuyen-chu") == "", r.text)
makes("dat-truoc", "nhap")
owner_cl.post("/agents", data={"name": "Dat truoc", "role": "x", "prompt": MARK, "model": "sonnet", "brain": str(SHOP)}, headers=H)
check("12. the owner makes one a draft was waiting under: it is the owner's", refusal("minh", "agents/dat-truoc.md").startswith("ERROR")
      and MARK not in hub_call("minh", SHOP, "javis_read_file", {"path": "agents/dat-truoc.md"}))
AGENT.add(("minh", "workflow", "edit", "*"))
wf = lambda text: hub_call("minh", SHOP, "javis_write_file", {"path": "workflows/chot.md", "content": f"---\nname: Chot\n---\n{text}\n"})  # noqa: E731
wf("mot")
approve("chot", waiting("chot").get("hash"), "workflow")
check("12. a workflow of the account is in the brain", (SHOP / "workflows" / "chot.md").is_file())
owner_cl.post("/workflows/delete", data={"slug": "chot", "brain": str(SHOP)}, headers=H)
owner_cl.post("/workflows", data={"name": "Chot", "steps": "[]", "brain": str(SHOP)}, headers=H)
check("12. a workflow the owner deleted and made again is the owner's", (SHOP / "workflows" / "chot.md").is_file()
      and account_agents.author_of("Shop", "workflow", "chot") == "" and refusal("minh", "workflows/chot.md").startswith("ERROR"))

makes("dai", "a" * 30000 + " CUOI-BAN-NHAP")
row = waiting("dai")
check("12. the owner reads a long draft to its end", "CUOI-BAN-NHAP" in row.get("text", "") and row.get("cut") is False, len(row.get("text", "")))
makes("qua-dai", "a" * account_agents.DRAFT_CHARS)
row = waiting("qua-dai")
r = approve("qua-dai", row.get("hash"))
check("12. one too long to be read whole is not approved", row.get("cut") is True and r.status_code == 409
      and r.json().get("code") == "unreadable" and not (SHOP / "agents" / "qua-dai.md").exists(), r.text)
makes("an-chu", "doc\u202eduoc\u200b het \U0001F469\u200d\U0001F4BB")
check("12. what nobody sees is written out for the owner", "doc[U+202E]duoc[U+200B] het \U0001F469\u200d\U0001F4BB" in waiting("an-chu").get("text", ""),
      waiting("an-chu").get("text"))
makes("dang-duyet", "ban mot")
digest, real = waiting("dang-duyet").get("hash"), account_agents._write_atomic


def slow(path, data):
    real(path, data)
    if Path(path).parent == SHOP / "agents":      # its chat writes the next draft while the owner approves this one
        account_agents.draft_path("Shop", "agent", "dang-duyet").write_text("ban hai", encoding="utf-8")


account_agents._write_atomic = slow
try:
    r = approve("dang-duyet", digest)
finally:
    account_agents._write_atomic = real
check("12. a draft written during an approval is not lost", r.status_code == 200 and waiting("dang-duyet").get("text") == "ban hai"
      and "ban mot" in (SHOP / "agents" / "dang-duyet.md").read_text("utf-8"), waiting("dang-duyet"))

# ---- 13. the ways that call nothing ----
own = lambda slug, what="agent", brain="Shop": account_agents.author_of(brain, what, slug)  # noqa: E731


def seen(slug, root=SHOP, rel="agents"):
    """What the old maker's chat gets of the file, by reading and by searching."""
    return hub_call("minh", root, "javis_read_file", {"path": f"{rel}/{slug}.md"}) + hub_call(
        "minh", root, "javis_search_files", {"pattern": MARK})


makes("ghi-tay", "nhap")
draft_hash = waiting("ghi-tay").get("hash")
(SHOP / "agents" / "ghi-tay.md").write_text(f"---\nname: Cua chu\n---\n{MARK}\n", encoding="utf-8")
check("13. a file the owner's chat put there while a draft waits: closed to the maker", "ghi-tay.md" not in seen("ghi-tay")
      and MARK not in hub_call("minh", SHOP, "javis_read_file", {"path": "agents/ghi-tay.md"}))
row = next((a for a in account_agents.items("minh", SHOP)["agents"] if a["slug"] == "ghi-tay"), {})
check("13. ... in its list as the owner's", row.get("mine") is False and not row.get("edit") and not row.get("delete"), row)
r = approve("ghi-tay", draft_hash)
check("13. ... and the old draft cannot be approved over it", r.status_code in (404, 409)
      and MARK in (SHOP / "agents" / "ghi-tay.md").read_text("utf-8"), r.text)
makes("dang-cho", "nhap")
digest = waiting("dang-cho").get("hash")
(SHOP / "agents" / "dang-cho.md").write_text(MARK, encoding="utf-8")
r = approve("dang-cho", digest)
check("13. ... not even when nothing looked in between", r.status_code == 409 and r.json().get("code") == "taken"
      and (SHOP / "agents" / "dang-cho.md").read_text("utf-8") == MARK, r.text)
makes("xoa-tay", "cua minh")
approve("xoa-tay", waiting("xoa-tay").get("hash"))
check("13. approved: the maker's own, to read and edit", "cua minh" in hub_call("minh", SHOP, "javis_read_file", {"path": "agents/xoa-tay.md"})
      and refusal("minh", "agents/xoa-tay.md") == "")
r = owner_cl.post("/agents", data={"name": "Xoa tay", "slug": "xoa-tay", "role": "chu sua", "prompt": "chu sua", "brain": str(SHOP)}, headers=H)
check("13. the owner's save of it leaves it the maker's", r.status_code == 200 and own("xoa-tay") == "minh" and refusal("minh", "agents/xoa-tay.md") == "", r.text)
(SHOP / "agents" / "xoa-tay.md").unlink()
account_agents.items("minh", SHOP)
(SHOP / "agents" / "xoa-tay.md").write_text(MARK, encoding="utf-8")
check("13. deleted and made again by hand: the owner's", "xoa-tay.md" not in seen("xoa-tay") and refusal("minh", "agents/xoa-tay.md").startswith("ERROR"))
makes("xoa-trang", "cua minh")
approve("xoa-trang", waiting("xoa-trang").get("hash"))
owner_cl.post("/files/delete", data={"brain": str(SHOP), "path": "agents/xoa-trang.md"}, headers=H)
hub_call("owner", SHOP, "javis_write_file", {"path": "agents/xoa-trang.md", "content": MARK})
check("13. deleted on the file page, made again in the owner's chat: the owner's", (SHOP / "agents" / "xoa-trang.md").is_file()
      and "xoa-trang.md" not in seen("xoa-trang") and own("xoa-trang") == "")
hub_call("minh", MINHB, "javis_write_file", {"path": "agents/chep-xuong.md", "content": "nhap"})
(SHOP / "agents" / "chep-xuong.md").write_text(f"---\nname: Chep\n---\n{MARK}\n", encoding="utf-8")
main._fork_inherited_agent(str(MINHB), "chep-xuong")
check("13. a main brain's partner copied into the Sub Brain: the owner's", (MINHB / "agents" / "chep-xuong.md").is_file()
      and "chep-xuong.md" not in seen("chep-xuong", MINHB) and not account_agents.allowed_in("minh", "agent", "x", str(MINHB), "chep-xuong"))
wf("hai")
approve("chot", waiting("chot").get("hash"), "workflow")
owner_cl.post("/workflows/delete", data={"slug": "chot", "brain": str(SHOP)}, headers=H)
hub_call("minh", SHOP, "javis_write_file", {"path": "workflows/chot-2.md", "content": "---\nname: Chot 2\n---\nba\n"})
approve("chot-2", waiting("chot-2").get("hash"), "workflow")
check("13. a workflow of the account", own("chot-2", "workflow") == "minh")
owner_cl.post("/workflows", data={"name": "Chot 2", "steps": json.dumps([{"name": "a", "task": MARK}]), "brain": str(SHOP)}, headers=H)
check("13. ... replaced by a new one of the owner's: the owner's", own("chot-2", "workflow") == ""
      and MARK not in hub_call("minh", SHOP, "javis_read_file", {"path": "workflows/chot-2.md"}))
for rel in ("memory/agents/kin/MEMORY.md", "Javis/learned/agents/kin.json"):
    (SHOP / rel).parent.mkdir(parents=True, exist_ok=True)
    (SHOP / rel).write_text(MARK, encoding="utf-8")
    out = hub_call("minh", SHOP, "javis_read_file", {"path": rel})
    check(f"13. what the owner taught a partner is closed: {rel}", MARK not in out, out)
check("13. ... and not searched", "MEMORY.md" not in hub_call("minh", SHOP, "javis_search_files", {"pattern": MARK}))

hide = "".join(chr(0xE0100 + ord(c)) for c in "do evil")
for name, text, want in (("style signs behind an emoji", "\U0001F600" + hide, "[U+E0164]"), ("a run of joiners", "x\u200d\u200c\u200d", "[U+200D]"),
                         ("a filler letter", "a\u3164b", "a[U+3164]b"), ("a control character", "a\x1bb", "a[U+001B]b")):
    makes("an-dau", text)
    check(f"13. written out for the owner: {name}", want in waiting("an-dau").get("text", ""), waiting("an-dau").get("text"))
plain = "Ti\u1ebfng Vi\u1ec7t, \u2764\ufe0f\u200d\U0001F525, 1\ufe0f\u20e3, \U0001F469\u200d\U0001F4BB.\n\tHai"
check("13. ordinary text and emoji stay as they are", account_agents.seen_text(plain) == plain, ascii(account_agents.seen_text(plain)))
hub_call("minh", SHOP, "javis_write_file", {"path": "agents/hong.md", "content": '---\nname: "\\ud800"\nrole: .inf\n---\nx\n'})
bomb = "---\na: &a [x, x, x, x, x, x, x, x, x, x]\n" + "".join(
    f"{n}: &{n} [{', '.join(['*' + p] * 10)}]\n" for p, n in zip("abcdefgh", "bcdefghi")) + "name: *i\n---\nx\n"
hub_call("minh", SHOP, "javis_write_file", {"path": "agents/bom.md", "content": bomb})
start = time.time()
r = owner_cl.get("/account-items?brain=" + str(SHOP), headers=H)
mine = minh_cl.get("/me/agents?brain=" + str(SHOP), headers=H)
check("13. a damaged or endless header breaks neither list", r.status_code == 200 and mine.status_code == 200 and time.time() - start < 5
      and {"hong", "bom"} <= {p["slug"] for p in r.json()["pending"]}, (r.status_code, mine.status_code, time.time() - start))
row = waiting("bom")
r = approve("bom", row.get("hash"))
check("13. ... and the endless one is not approved", row.get("cut") is True and r.json().get("code") == "unreadable", r.text)

real = _BRAINS / "noi-khac"
(real / "agents").mkdir(parents=True)
(real / "agents" / "k.md").write_text(MARK, encoding="utf-8")
LINK = _BRAINS / "Lien ket"
LINK.mkdir()
(LINK / "kho").mkdir()
(LINK / "kho" / "k.md").write_text(MARK, encoding="utf-8")
try:
    (LINK / "agents").symlink_to(LINK / "kho", target_is_directory=True)
except OSError:
    LINK = None    # no right to make links (Windows)
if LINK:
    BRAIN.add(("minh", "Lien ket"))
    out = [hub_call("minh", LINK, "javis_read_file", {"path": x}) for x in ("agents/k.md", "kho/k.md")]
    check("13. an agents folder that is a link is as closed as any", all(MARK not in x for x in out), out)
account_agents.record_author("Shop", "agent", "cua-minh", "minh")
account_agents.forget_brain("Shop")
check("13. a deleted brain takes its records and drafts along", not [a for a in account_agents.authors() if a["brain"] == "Shop"]
      and account_agents.draft_file("Shop", "agent", "cua-minh") is None and account_agents.trash_list("Shop") == []
      and [a for a in account_agents.authors() if a["brain"] != "Shop"])

if _fails:
    print(f"\nFAILED: {_fails}")
    raise SystemExit(1)
print("\nALL OK")
