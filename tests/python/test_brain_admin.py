"""An account that runs a brain (2026-12-30): what opens for it, and that nothing opens for anyone else.

    python tests/run.py brain_admin      (no network)

Contract:
1. access.brain_admin: the owner always; an account only when a provider declared "brain_admin", says it may open the
   brain, write in it and run it, each with a real True; never a private Sub Brain of someone; a locked account, no
   provider, an undeclared kind, an odd answer or an error: no.
2. brain_admin.ROUTES is the whole list: the app has exactly those /me/brain routes, all of class "member", and
   route_access.json says so. With no provider, with one that does not know the kind, for a plain member and for the
   admin of another brain every one of them refuses, and the owner is sent to the owner's own pages.
3. Chatbots: only those of the brain, made in it, at the two levels that read. A level that acts, an exception, a
   field of the owner's, an account or a partner of another brain: refused whole. A bot the owner raised is shown, not
   changed. Bots of another brain answer like bots that are gone.
4. Bot accounts: the key is checked, saved and never answered back; one already connected elsewhere is refused without
   saying where; the brain of an account never moves.
5. Connections: only catalog cards at a fixed public https address with a pasted key; saved for this brain only; the
   key never comes back, nor in an error; a shared connection or one of another brain is not there.
6. The settings of the brain: its name and keeping new memories, nothing else.
7. With no permission provider the owner's lists are what they were: no new key in a connection, no bot changed.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-brain-admin-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHOP, KHO = _BRAINS / "Shop", _BRAINS / "Kho"
for d in (_STATE, SHOP / "agents", KHO / "agents", _BRAINS / "Brain Default"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import accounts             # noqa: E402
import brain_admin          # noqa: E402
import brain_label          # noqa: E402
import channel_accounts     # noqa: E402
import channels             # noqa: E402
import chatbot_log          # noqa: E402
import chatbot_runtime      # noqa: E402
import chatbot_store        # noqa: E402
import config as c          # noqa: E402
import connect_health       # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import mcp_catalog          # noqa: E402
import mcp_hub              # noqa: E402
import mcp_store            # noqa: E402
import own_sub_brain        # noqa: E402
import routes.channels as channel_routes   # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
for uid, name in (("lan", "Lan"), ("minh", "Minh"), ("hoa", "Hoa")):
    accounts.create(uid, name, f"matkhau-{uid}-1")
access.clear_provider()
access.set_loader(None)
HOAB = Path(own_sub_brain.create("hoa", "Shop")["path"])
for brain, slug, name in ((SHOP, "ban-hang", "Ban hang"), (KHO, "thu-kho", "Thu kho")):
    (brain / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Tra loi khach\n---\nNoi ngan.\n",
                                                 encoding="utf-8")

OWNER, LAN, MINH = identity.owner("session"), identity.user("lan", "session"), identity.user("minh", "session")
ASKED = []
RUNS = {("lan", "Shop"), ("minh", "Kho")}        # who runs which brain
OPENS = {("lan", "Shop"), ("minh", "Kho"), ("hoa", "Shop"), ("lan", "Kho")}
ODD = {}


def provider(q):
    ASKED.append(dict(q))
    kind, who, brain = q.get("kind"), q.get("user_id"), q.get("brain")
    if kind == "brain_admin":
        if "raise" in ODD:
            raise RuntimeError("store unreadable")
        return ODD.get("answer", (who, brain) in RUNS)
    if kind == "brain":
        return (who, brain) in OPENS
    if kind == "brain_write":
        return (who, brain) in RUNS and "no_write" not in ODD
    if kind == "agent":
        return (who, brain) in RUNS
    if kind == "inbox":
        return "no_inbox" not in ODD
    return kind in ("route", "socket")


KINDS = ["brain_admin", "agent", "inbox"]

# ---- 1. the question ----
check("1. the owner runs every brain, without a provider", access.brain_admin(OWNER, "Shop"))
check("1. no provider: no", not access.brain_admin(LAN, "Shop"))
access.set_provider(provider, "biz", kinds=["agent", "inbox"])
ASKED.clear()
check("1. not declared: no, and not asked", not access.brain_admin(LAN, "Shop")
      and not [q for q in ASKED if q["kind"] == "brain_admin"])
access.set_provider(provider, "biz", kinds=KINDS)
ASKED.clear()
check("1. declared: yes when the provider says so", access.brain_admin(LAN, "Shop"))
q = [x for x in ASKED if x["kind"] == "brain_admin"][-1]
check("1. the question's keys", {k: q.get(k) for k in ("need", "kind", "brain", "brain_kind", "sub_brain_of",
                                                       "user_id")}
      == {"need": "member", "kind": "brain_admin", "brain": "Shop", "brain_kind": "main", "sub_brain_of": "",
          "user_id": "lan"}, q)
check("1. another brain, and a plain member: no", not access.brain_admin(LAN, "Kho")
      and not access.brain_admin(identity.user("hoa", "session"), "Shop"))
RUNS.add(("lan", HOAB.name))
OPENS.add(("lan", HOAB.name))
check("1. someone's private Sub Brain: no, whatever the provider says", not access.brain_admin(LAN, HOAB.name)
      and not access.brain_admin(identity.user("hoa", "session"), HOAB.name))
RUNS.discard(("lan", HOAB.name))
for name, odd in (("an answer that is not True", {"answer": 1}), ("a provider that raises", {"raise": 1}),
                  ("a brain it may not write in", {"no_write": 1})):
    ODD.update(odd)
    check(f"1. {name}: no", not access.brain_admin(LAN, "Shop"))
    ODD.clear()
check("1. no brain, or an unknown account: no", not access.brain_admin(LAN, "") and not access.brain_admin("ghost", "Shop")
      and not access.brain_admin(None, "Shop"))
accounts.set_status("minh", accounts.LOCKED)
check("1. a locked account: no", not access.brain_admin(MINH, "Kho"))
accounts.set_status("minh", accounts.ACTIVE)
check("1. open again: yes", access.brain_admin(MINH, "Kho"))


# ---- the app ----
class FakeModule:
    """The platform's answer about a pasted token: `tok-<bot name>` is a bot, anything else is wrong."""
    async def verify_token(self, token):
        name = token[4:] if token.startswith("tok-") else ""
        return {"ok": True, "username": name, "bot_name": name.title()} if name else \
            {"ok": False, "error": f"Unauthorized {token}"}


_module = channels.module
channels.module = lambda cid: FakeModule() if cid in ("telegram", "zalo", "slack") else _module(cid)
STARTED = []
chatbot_runtime.start_bot = lambda bid: (STARTED.append(("on", bid)) or (bool(chatbot_store.tokens(bid)), "no token"))
chatbot_runtime.start_filing = lambda bid: STARTED.append(("file", bid)) or 0
CHECKS = {"ok": True, "tools": 3, "label": "Shop account"}


async def fake_validate(cid):
    CHECKS["seen"] = mcp_store.connection_secrets(cid)
    return {k: v for k, v in CHECKS.items() if k != "seen"}


mcp_hub.validate_connection = fake_validate


async def no_check(cid):
    return None


connect_health.check_by_id = no_check       # no network


def client(user, pw):
    cl = TestClient(main.app)
    r = cl.post("/auth/login", data={"username": user, "password": pw}, headers={"host": "localhost"})
    assert r.status_code == 200, (user, r.text)
    return cl


owner = client("admin", "matkhau-chu-1")
lan, minh, hoa = (client(u, f"matkhau-{u}-1") for u in ("lan", "minh", "hoa"))

# ---- 2. the list of what opens ----
table = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
declared = {k for k in table if " /me/brain/" in k}
check("2. route_access.json has exactly the routes of brain_admin.ROUTES, all of class member",
      declared == set(brain_admin.ROUTES) and all(table[k] == "member" for k in declared), declared ^ set(brain_admin.ROUTES))
route_file = json.loads((ROOT / "tests/python/route_table.json").read_text(encoding="utf-8"))
have = {f"{m} {r['path']}" for r in route_file if str(r["path"]).startswith("/me/brain/") for m in r["methods"]}
check("2. and so does the app", have == set(brain_admin.ROUTES), have ^ set(brain_admin.ROUTES))

import routes.brain_admin as routes_file   # noqa: E402


class _Fake:
    def include_router(self, r):
        pass


_keep = brain_admin.ROUTES
brain_admin.ROUTES = tuple(r for r in _keep if r != "POST /me/brain/settings")
try:
    routes_file.register(_Fake(), None)
    refused = False
except RuntimeError:
    refused = True
brain_admin.ROUTES = _keep
check("2. a route that is not in the list stops the start", refused)

bot_kho, err = chatbot_store.create_bot({"name": "Bot kho", "agent_slug": "thu-kho", "brain": str(KHO),
                                         "agent_brain": str(KHO)})
acc_kho, _ = channel_accounts.create_account({"channel": "telegram", "token": "tok-khobot", "external_id": "khobot",
                                              "label": "Bot cua kho", "brain": str(KHO)})
shared, _ = mcp_store.add_connection("cloudflare", {"label": "Chung", "fields": {"api_token": "shared-secret-1"}})
con_kho, _ = mcp_store.add_connection("cloudflare", {"label": "Kho CF", "fields": {"api_token": "kho-secret-1"},
                                                    "brains": ["Kho"]})
BODY = {"brain": str(KHO), "name": "x", "on": True, "text": "alo", "channel": "telegram", "token": "tok-moi",
        "connector_id": "cloudflare", "fields": {"api_token": "abc"}, "label": "x"}


def every_route(cl):
    """{route: status} of every route of the list, aimed at the things of the brain Kho."""
    out = {}
    for key in brain_admin.ROUTES:
        method, path = key.split(" ")
        path = path.format(bot_id=bot_kho, account_id=acc_kho, conn_id=con_kho)
        r = cl.get(path, params={"brain": str(KHO)}) if method == "GET" else cl.post(path, json=BODY)
        out[key] = r.status_code
    return out


def state():
    return [(_STATE / f).read_text(encoding="utf-8") if (_STATE / f).exists() else ""
            for f in ("chatbots.json", "channel_accounts.json", "mcp_servers.json")]


before = state()
got = every_route(lan)          # runs Shop, may only open Kho
check("2. the admin of another brain: nothing of this one", all(v in (400, 403, 404) for k, v in got.items()
                                                                if k != "GET /me/brain/managed"), got)
got = every_route(hoa)
check("2. a plain member: nothing", all(v in (400, 403, 404) for k, v in got.items() if k != "GET /me/brain/managed"),
      got)
check("2. and its list of brains to run is empty", hoa.get("/me/brain/managed").json() == {"ok": True, "brains": []})
got = every_route(owner)
check("2. the owner is sent to the owner's pages", set(got.values()) == {400}, got)
got = every_route(TestClient(main.app))
check("2. not signed in: refused", set(got.values()) <= {401, 403}, got)
access.set_provider(provider, "biz", kinds=["agent", "inbox"])
got = every_route(minh)
check("2. a provider that does not know the kind: nothing", all(v in (400, 403, 404) for k, v in got.items()
                                                                if k != "GET /me/brain/managed"), got)
check("2. and no brain to run", minh.get("/me/brain/managed").json() == {"ok": True, "brains": []})
access.clear_provider()
got = every_route(minh)
check("2. no provider: every route refuses", all(v == 403 for v in got.values()), got)
access.set_provider(provider, "biz", kinds=KINDS)
check("2. nothing was written by any of that", state() == before)
check("2. a folder outside the brain list, or one that is not there, is no brain",
      all(lan.get("/me/brain/bots", params={"brain": b}).status_code == 404
          for b in ("", "brain", str(_TMP), str(_BRAINS / "Khong co"), "../Shop", str(SHOP / "agents"), "Shop")))
r = lan.get("/me/brain/managed").json()
check("2. an admin's list: the brain it runs", [(b["name"], b["path"]) for b in r["brains"]] == [("Shop", str(SHOP))], r)

# ---- 4. bot accounts (before the bots that use them) ----
r = lan.get("/me/brain/channels", params={"brain": str(SHOP)}).json()
check("4. the channels it may add", [x["id"] for x in r["channels"]] == ["telegram", "zalo", "slack"]
      and r["accounts"] == [], r)
r = lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": "telegram", "token": "sai-bet-123456"})
check("4. a wrong token is refused, and not repeated", r.status_code == 400 and "sai-bet" not in r.text, r.text)
r = lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": "telegram", "token": "tok-shopbot"})
acc = r.json().get("id")
check("4. a bot account is added to the brain", r.status_code == 200 and acc
      and channel_accounts.get_account(acc)["brain"] == str(SHOP.resolve()), r.text)
r = lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": "telegram", "token": "tok-khobot"})
check("4. one connected in another brain is refused without naming it", r.status_code == 409
      and "Bot cua kho" not in r.text and "Kho" not in r.text, r.text)
_deps = channel_routes._DEPS
channel_routes._DEPS = type("D", (), {"main_bot_token": staticmethod(lambda: "tok-chu"),
                                      "main_zalo_token": staticmethod(lambda: "tok-chuzalo")})()
check("4. the owner's own admin bot is refused", all(
    lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": ch, "token": t}).status_code == 409
    for ch, t in (("telegram", "tok-chu"), ("zalo", "tok-chuzalo"))))
channel_routes._DEPS = _deps
check("4. a channel that needs the owner is refused", all(
    lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": ch, "token": "tok-a"}).status_code == 403
    for ch in ("messenger", "zalo_personal", "api", "nope")))
r = lan.get("/me/brain/channels", params={"brain": str(SHOP)})
check("4. the key never comes back", "tok-" not in r.text and r.json()["accounts"][0]["key_set"] is True, r.text)
r = lan.post(f"/me/brain/channels/{acc}/update", json={"label": "Bot  cua\nshop", "brain": str(KHO)})
check("4. its brain never moves", r.status_code == 403 and channel_accounts.get_account(acc)["brain"] == str(SHOP.resolve()))
r = lan.post(f"/me/brain/channels/{acc}/update", json={"label": "Bot  cua\nshop", "token": "tok-shopbot2"})
check("4. renamed, with a new token", r.status_code == 200 and channel_accounts.get_account(acc)["label"] == "Bot cua shop"
      and channel_accounts.get_account(acc)["external_id"] == "shopbot2", r.text)
free, _ = channel_accounts.create_account({"channel": "telegram", "token": "tok-tudo", "external_id": "tudo"})
check("4. an account with no brain is the owner's", lan.post(f"/me/brain/channels/{free}/update",
                                                             json={"label": "x"}).status_code == 404)
page, _ = channel_accounts.create_account({"channel": "messenger", "token": "tok-page", "external_id": "page1",
                                           "label": "Trang", "brain": str(SHOP)})
check("4. one the owner connected for the brain: its name only, not its key, not removed",
      lan.post(f"/me/brain/channels/{page}/update", json={"label": "Trang shop"}).status_code == 200
      and lan.post(f"/me/brain/channels/{page}/update", json={"token": "tok-b"}).status_code == 403
      and lan.post(f"/me/brain/channels/{page}/delete").status_code == 403)

# ---- 3. chatbots ----
r = lan.get("/me/brain/bots", params={"brain": str(SHOP)}).json()
check("3. the form: partners of the brain, its accounts, the two levels", r["bots"] == []
      and [p["slug"] for p in r["partners"]] == ["ban-hang"] and [a["id"] for a in r["accounts"]] == [acc, page]
      and [x["id"] for x in r["levels"]] == ["suggest", "read_docs"], r)
NEW = {"brain": str(SHOP), "name": "Bot shop", "agent_slug": "ban-hang", "muc_quyen": "read_docs", "account_ids": [acc]}
r = lan.post("/me/brain/bots/new", json={**NEW, "call_names": ["Shop oi"]})
bot = r.json().get("id")
rec = chatbot_store.get_bot(bot) or {}
check("3. a bot is made in the brain, switched off", r.status_code == 200 and rec.get("brain") == str(SHOP.resolve())
      and rec["agent"] == {"brain": str(SHOP.resolve()), "slug": "ban-hang"} and rec["enabled"] is False
      and rec["muc_quyen"] == "read_docs" and rec["reply_policy"]["aliases"] == ["Shop oi"], r.text)
n = len(chatbot_store.list_bots())
for name, extra, status in (
        ("a level that acts", {"muc_quyen": "auto"}, 403), ("Full power", {"muc_quyen": "full"}, 403),
        ("a made-up level", {"muc_quyen": "root"}, 403),
        ("a chat raised above the bot", {"ngoai_le": [{"chat_id": "1", "muc_quyen": "full"}]}, 403),
        ("another of the owner's models", {"quota_fallback": True}, 403),
        ("the ids taken for the owner", {"reply_policy": {"trainer_ids": ["1"]}}, 403),
        ("friend requests", {"nhan_ket_ban": True}, 403), ("a token in the bot", {"token": "tok-x"}, 403),
        ("a partner's brain", {"agent_brain": str(KHO)}, 403),
        ("a partner of another brain", {"agent_slug": "thu-kho"}, 403), ("no partner", {"agent_slug": ""}, 403),
        ("a path as partner", {"agent_slug": "../../Kho/agents/thu-kho"}, 403),
        ("an account of another brain", {"account_ids": [acc_kho]}, 403),
        ("an account of no brain", {"account_ids": [free]}, 403),
        ("an account a bot already serves", {"account_ids": [acc]}, 409)):
    r = lan.post("/me/brain/bots/new", json={**NEW, "account_ids": [], **extra})
    check(f"3. refused whole: {name}", r.status_code == status, (r.status_code, r.text))
    r = lan.post(f"/me/brain/bots/{bot}/update", json={k: v for k, v in extra.items() if k != "account_ids"} or {"brain": "x"})
    check(f"3. and on a saved bot: {name}", r.status_code == 403, (r.status_code, r.text))
check("3. none of them made or changed a bot", len(chatbot_store.list_bots()) == n and chatbot_store.get_bot(bot) == rec)
r = lan.post(f"/me/brain/bots/{bot}/update", json={"name": "Bot shop 2", "audience": "groups", "groups": ["-100"]})
check("3. an ordinary change is saved", r.status_code == 200 and chatbot_store.get_bot(bot)["name"] == "Bot shop 2", r.text)
check("3. a bot of another brain is not there", all(
    lan.request(m, p, **({"json": {"name": "x", "on": True, "text": "a"}} if m == "POST" else {})).status_code == 404
    for m, p in (("POST", f"/me/brain/bots/{bot_kho}/update"), ("POST", f"/me/brain/bots/{bot_kho}/enable"),
                 ("POST", f"/me/brain/bots/{bot_kho}/delete"), ("POST", f"/me/brain/bots/{bot_kho}/try"),
                 ("GET", f"/me/brain/bots/{bot_kho}/log"), ("GET", f"/me/brain/bots/{bot_kho}/chats"),
                 ("GET", "/me/brain/bots/nope/log"))))
STARTED.clear()
r = lan.post(f"/me/brain/bots/{bot}/enable", json={"on": True})
check("3. switched on", r.status_code == 200 and ("on", bot) in STARTED and chatbot_store.get_bot(bot)["enabled"], r.text)
r = lan.post(f"/me/brain/bots/{bot}/enable", json={"on": False})
check("3. switched off, still filing", r.status_code == 200 and ("file", bot) in STARTED
      and not chatbot_store.get_bot(bot)["enabled"], r.text)
check("3. a bot account in use is not removed", lan.post(f"/me/brain/channels/{acc}/delete").status_code == 409)
chatbot_log.ghi(bot, {"hoi": "gia bao nhieu", "dap": "100k", "user_name": "Khach", "chat_type": "private",
                      "loi": "key sk-owner-secret is out of quota"})
r = lan.get(f"/me/brain/bots/{bot}/log")
check("3. the log: what was asked and answered, never the technical error", r.status_code == 200
      and r.json()["turns"][0]["hoi"] == "gia bao nhieu" and r.json()["turns"][0]["failed"] is True
      and "sk-owner" not in r.text, r.text)
r = lan.get("/me/brain/bots", params={"brain": str(SHOP)})
check("3. nor on the bot itself", r.json()["bots"][0]["last_failed"] is True and "sk-owner" not in r.text, r.text)
check("3. the chats list answers", lan.get(f"/me/brain/bots/{bot}/chats").status_code == 200)
ODD["no_inbox"] = 1
check("3. without the inbox of its accounts, no log and no chats",
      lan.get(f"/me/brain/bots/{bot}/log").status_code == 403 and lan.get(f"/me/brain/bots/{bot}/chats").status_code == 403)
ODD.clear()

big, _ = chatbot_store.create_bot({"name": "Bot cua chu", "agent_slug": "ban-hang", "brain": str(SHOP),
                                   "agent_brain": str(SHOP), "muc_quyen": "full", "xac_nhan_rui_ro": True,
                                   "groups": ["-555"]})
r = lan.get("/me/brain/bots", params={"brain": str(SHOP)}).json()
row = next(b for b in r["bots"] if b["id"] == big)
check("3. a bot the owner raised is shown without its settings", row["kept"] == "level" and "groups" not in row
      and "-555" not in json.dumps(r), row)
check("3. and stays the owner's", all(lan.post(f"/me/brain/bots/{big}/{p}", json=b).status_code == 403 for p, b in (
    ("update", {"name": "x"}), ("update", {"muc_quyen": "suggest"}), ("enable", {"on": True}), ("delete", {}),
    ("try", {"text": "a"}))) and lan.get(f"/me/brain/bots/{big}/log").status_code == 403)
acc2 = lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": "telegram", "token": "tok-botlon"}).json()["id"]
chatbot_store.update_bot(big, {"account_ids": [acc2]})
r = lan.get("/me/brain/channels", params={"brain": str(SHOP)}).json()
check("4. the account the owner's bot serves: no new token, so that bot never moves to another's",
      next(a for a in r["accounts"] if a["id"] == acc2)["editable"] is False
      and lan.post(f"/me/brain/channels/{acc2}/update", json={"token": "tok-cualan"}).status_code == 403
      and channel_accounts.get_account(acc2)["external_id"] == "botlon"
      and lan.post(f"/me/brain/channels/{acc2}/delete").status_code == 409
      and lan.post(f"/me/brain/channels/{acc2}/update", json={"label": "Bot lon"}).status_code == 200)
mixed, _ = chatbot_store.create_bot({"name": "Lech", "agent_slug": "thu-kho", "brain": str(SHOP), "agent_brain": str(KHO)})
check("3. a bot whose partner is in another brain is not of this one", lan.post(f"/me/brain/bots/{mixed}/update",
                                                                                json={"name": "x"}).status_code == 404)
seen = {}


async def fake_try(bot_id, text, chat_type="private", mentioned=False, user_name=""):
    seen.update(bot=bot_id, text=text, kind=chat_type)
    return {"ok": False, "code": "engine", "error": "openai key sk-owner-secret refused"} if text == "hong" else \
        {"ok": True, "would_reply": True, "stage": "answered", "text": "chao", "sources": [{"path": "/root/x"}]}

chatbot_runtime.try_message = fake_try
r = lan.post(f"/me/brain/bots/{bot}/try", json={"text": "alo", "group": True})
check("3. a trial message", r.status_code == 200 and r.json()["text"] == "chao" and seen["kind"] == "group"
      and "/root" not in r.text, r.text)
r = lan.post(f"/me/brain/bots/{bot}/try", json={"text": "hong"})
check("3. a trial that failed does not repeat the engine's words", r.status_code == 400 and "sk-owner" not in r.text, r.text)
check("3. a bot is deleted, its account can then be removed", lan.post(f"/me/brain/bots/{bot}/delete").status_code == 200
      and chatbot_store.get_bot(bot) is None and lan.post(f"/me/brain/channels/{acc}/delete").status_code == 200
      and channel_accounts.get_account(acc) is None)

# ---- 5. connections ----
cards = brain_admin.connectors_open()
raw = mcp_catalog.load()
check("5. only cards at a fixed https address with a pasted key", cards and all(
    raw[x["id"]]["transport"] in ("http", "sse") and raw[x["id"]]["url"].startswith("https://")
    and raw[x["id"]]["auth"]["type"] == "apikey" and not raw[x["id"]].get("command") for x in cards),
    [x["id"] for x in cards])
base = {"id": "x", "transport": "http", "url": "https://mcp.example.com/mcp",
        "auth": {"type": "apikey", "fields": [{"key": "token"}]}}
check("5. the test card is open", brain_admin.connector_open(base))
for name, bad in (("a command", {"transport": "stdio", "command": "npx"}), ("plain http", {"url": "http://mcp.example.com"}),
                  ("a machine nearby", {"url": "https://box.local/mcp"}), ("an address in numbers", {"url": "https://10.0.0.1/"}),
                  ("an address from the form", {"url": "https://{host}.example.com/"}), ("an address template", {"url_template": "x"}),
                  ("Javis's own code", {"internal": "x"}), ("the owner's sign-in", {"auth": {"type": "oauth"}}),
                  ("a card with no form", {"auth": {"type": "apikey", "fields": []}}), ("the custom card", {"id": "custom"}),
                  ("one not ready", {"status": "soon"}),
                  ("a key file", {"auth": {"type": "apikey", "fields": [{"key": "token", "file": True}]}})):
    check(f"5. closed: {name}", not brain_admin.connector_open({**base, **bad}))
SECRET = "cf-secret-value-987"
r = lan.post("/me/brain/connections/new", json={"brain": str(SHOP), "connector_id": "cloudflare",
                                                "fields": {"api_token": SECRET}, "label": ""})
con = r.json().get("id")
rec = mcp_store.get_connection(con) or {}
check("5. a connection is made for this brain only, on once its key works", r.status_code == 200
      and rec.get("brains") == ["Shop"] and rec["enabled"] and rec["label"] == "Shop account"
      and CHECKS["seen"].get("api_token") == SECRET and SECRET not in r.text, r.text)
check("5. it is not the install's default account of the service", rec.get("is_default") is False
      and next(x for x in mcp_store.list_connections() if x["id"] == shared)["is_default"] is True)
r = lan.get("/me/brain/connections", params={"brain": str(SHOP)})
check("5. the list: its own ones, never the key, never the shared ones", [x["id"] for x in r.json()["connections"]] == [con]
      and r.json()["connections"][0]["saved"] == ["api_token"] and SECRET not in r.text and "shared-secret" not in r.text, r.text)
n = len(mcp_store.list_connections())
CHECKS.update(ok=False, error=f"401 for {SECRET}x9")
r = lan.post("/me/brain/connections/new", json={"brain": str(SHOP), "connector_id": "cloudflare",
                                                "fields": {"api_token": SECRET + "x9"}})
check("5. a wrong key: nothing kept, the key not repeated", r.status_code == 400 and SECRET not in r.text
      and len(mcp_store.list_connections()) == n, r.text)
CHECKS.update(ok=True, error="")
for name, body in (("a custom server", {"connector_id": "custom", "url": "http://127.0.0.1/"}),
                   ("a card that is not there", {"connector_id": "nope"}),
                   ("a field the card does not have", {"connector_id": "cloudflare", "fields": {"api_token": "a", "url": "x"}}),
                   ("no key", {"connector_id": "cloudflare", "fields": {}}),
                   ("a level that is not one", {"connector_id": "cloudflare", "fields": {"api_token": "a"}, "perm": "root"}),
                   ("another brain", {"brain": str(KHO), "connector_id": "cloudflare", "fields": {"api_token": "a"}})):
    r = lan.post("/me/brain/connections/new", json={"brain": str(SHOP), **body})
    check(f"5. refused: {name}", r.status_code in (400, 403, 404) and len(mcp_store.list_connections()) == n, r.text)
check("5. the shared one and another brain's are not there", all(
    lan.post(f"/me/brain/connections/{x}/{p}", json=b).status_code == 404
    for x in (shared, con_kho, "nope") for p, b in (("update", {"label": "x"}), ("test", {}), ("delete", {}))))
check("5. its brains, address or tools are not an edit", all(
    lan.post(f"/me/brain/connections/{con}/update", json=b).status_code == 403
    for b in ({"brains": ["Kho"]}, {"url": "https://x.example"}, {"headers": {}}, {"command": "sh"}, {"deny_tools": []})))
r = lan.post(f"/me/brain/connections/{con}/update", json={"label": "CF shop", "enabled": False, "perm": "readonly"})
rec = mcp_store.get_connection(con)
check("5. name, on and off, level", r.status_code == 200 and (rec["label"], rec["enabled"], rec["perm"])
      == ("CF shop", False, "readonly") and rec["brains"] == ["Shop"], r.text)
CHECKS.update(ok=False, error="401 for new-secret-55")
r = lan.post(f"/me/brain/connections/{con}/update", json={"fields": {"api_token": "new-secret-55"}})
check("5. a new key is saved and tried", r.json().get("test", {}).get("ok") is False and "new-secret" not in r.text
      and mcp_store.connection_secrets(con)["api_token"] == "new-secret-55", r.text)
CHECKS.update(ok=True, error="")
check("5. it never becomes the install's default account of the service", not mcp_store.set_default(con)
      and next(x for x in mcp_store.list_connections() if x["id"] == shared)["is_default"] is True)
two, _ = mcp_store.add_connection("cloudflare", {"label": "Hai brain", "fields": {"api_token": "a"}, "brains": ["Shop", "Kho"]})
check("5. one made for two brains is the owner's", lan.post(f"/me/brain/connections/{two}/delete").status_code == 404)
RUNS.discard(("lan", "Shop"))
check("5. the right taken back: nothing any more, at once", lan.post(f"/me/brain/connections/{con}/delete").status_code
      == 404 and lan.get("/me/brain/bots", params={"brain": str(SHOP)}).status_code == 404)
RUNS.add(("lan", "Shop"))
check("5. removed", lan.post(f"/me/brain/connections/{con}/delete").status_code == 200
      and mcp_store.get_connection(con) is None and mcp_store.get_connection(shared) is not None)

# ---- 6. the brain itself ----
r = lan.get("/me/brain/settings", params={"brain": str(SHOP)}).json()
check("6. the settings of the brain", r["ok"] and r["name"] == "Shop" and r["keeps_memories"] is True, r)
r = lan.post("/me/brain/settings", json={"brain": str(SHOP), "name": "Cua hang", "keeps_memories": False})
check("6. renamed (the folder stays), new memories off", r.status_code == 200 and r.json()["name"] == "Cua hang"
      and SHOP.is_dir() and brain_label.display(SHOP) == "Cua hang" and r.json()["keeps_memories"] is False, r.text)
check("6. and it still runs it under the folder's name", lan.get("/me/brain/managed").json()["brains"][0]["name"] == "Cua hang")
check("6. and its connections are still told by that name, in the hub as in the pages",
      all(mcp_hub._vault_brain(str(d)) == main._member_brain_name(str(d)) != "" for d in (SHOP, KHO))
      and mcp_hub._vault_brain(str(SHOP)) == "Shop"
      and mcp_hub._vault_brain(str(main._default_brain_dir())) == main._member_brain_name(str(main._default_brain_dir())))
r = lan.post("/me/brain/settings", json={"brain": str(SHOP), "name": "Kho"})
check("6. another brain's name is refused", r.status_code == 409, r.text)
check("6. nothing else, and no other brain", lan.post("/me/brain/settings", json={"brain": str(SHOP), "default": True})
      .status_code == 403 and lan.post("/me/brain/settings", json={"brain": str(KHO), "name": "x"}).status_code == 404)
check("6. the owner's routes stay the owner's", all(lan.request(*k.split(" ")).status_code == 403 for k in (
    "GET /chatbots", "GET /channels/accounts", "GET /connect/catalog", "GET /settings", "GET /brains", "POST /chatbots/new")))

# ---- 7. no provider: the owner's side is what it was ----
access.clear_provider()
r = owner.get("/connect/catalog")
rows = r.json().get("connections") or []
check("7. a shared connection reads as before", r.status_code == 200
      and "brains" not in next(x for x in rows if x["id"] == shared), r.text[:300])
check("7. the owner sees which brain the others are for",
      next(x for x in rows if x["id"] == con_kho)["brains"] == ["Kho"])
check("7. the owner's bots are untouched", chatbot_store.get_bot(bot_kho)["name"] == "Bot kho"
      and chatbot_store.get_bot(big)["muc_quyen"] == "full")
off = mcp_store.switch_off_for_gone_brain("Kho")
check("7. a deleted brain's own connections are switched off, no others", off == [con_kho]
      and mcp_store.get_connection(shared)["enabled"] and mcp_store.get_connection(two)["enabled"])

print()
if _fails:
    print("FAILED:", _fails)
    raise SystemExit(1)
print("ALL OK")
