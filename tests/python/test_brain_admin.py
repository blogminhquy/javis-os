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
8. What an account made says who made it and works while that account runs the brain; then it sleeps until the owner (or
   the brain's next admin) switches it on or saves it. The owner's own turns use such a connection only once the owner
   took it over. C1 and C4: a deleted brain takes them off, they never answer from another brain, and a brain made
   again under that name finds nothing of them; the plugins hear of it once. C2: a log, a list of chats or of who waits
   goes by the inbox of the channel account it came in on. C5: no name that reads like another brain's. C6, C9: its
   name and its being there stay in its brain. C7: a known event, one line per change, a ceiling. C8: limits hold
   under parallel requests.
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

from concurrent.futures import ThreadPoolExecutor  # noqa: E402

import access               # noqa: E402
import accounts             # noqa: E402
import brain_admin          # noqa: E402
import brain_ident          # noqa: E402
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
REAL_START, REAL_TRY = chatbot_runtime.start_bot, chatbot_runtime.try_message
chatbot_runtime.start_bot = lambda bid: (STARTED.append(("on", bid)) or (bool(chatbot_store.tokens(bid)), "no token"))
chatbot_runtime.start_filing = lambda bid: STARTED.append(("file", bid)) or 0
CHECKS = {"ok": True, "tools": 3, "label": "Shop account"}


async def fake_validate(cid):
    CHECKS["seen"] = mcp_store.connection_secrets(cid)
    return {k: v for k, v in CHECKS.items() if k != "seen"}


real_validate, mcp_hub.validate_connection = mcp_hub.validate_connection, fake_validate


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
chatbot_log.ghi(bot, {"hoi": "gia bao nhieu", "dap": "100k", "user_name": "Khach", "chat_type": "private", "acc": f"telegram:{acc}",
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

# ---- 8. what an account made: whose it is, how long it works, what a deleted brain leaves ----
import asyncio               # noqa: E402
import shutil                # noqa: E402
import time                  # noqa: E402
import git_brain             # noqa: E402
import made_by               # noqa: E402
import mcp_client            # noqa: E402
import security_log          # noqa: E402
import turn_context          # noqa: E402
import voice_ear             # noqa: E402

access.set_provider(provider, "biz", kinds=KINDS)
for old in chatbot_store.list_bots():
    chatbot_store.delete_bot(old["id"])
for old in channel_accounts.list_accounts():
    channel_accounts.delete_account(old["id"])
for old in mcp_store.list_connections():
    mcp_store.delete_connection(old["id"])
REPLIES = []


async def fake_answer(engine, meta, progress=None, channel="", bot=None):
    REPLIES.append(bot["id"])
    if "leave" in ODD:
        RUNS.discard(("lan", "Shop"))      # the right goes while the engine composes
    return {"text": "Xin chao"}


class FakeBot:
    """A transport that only says it runs."""
    def __init__(self, token, *a, **k):
        self.token, self.state, self.last_error = token, "running", ""

    def __getattr__(self, name):
        return lambda *a, **k: None


chatbot_runtime.try_message = REAL_TRY
chatbot_runtime._lop_kenh = lambda ch: FakeBot
_was_deps = dict(chatbot_runtime._deps)
chatbot_runtime._deps.update(answer=fake_answer, brain_root=main._brain_root,
                             read_agent=lambda b, slug: main._read_md(main._agent_read_path(b, slug)))


def make(cl, brain, slug, token, name="Bot", on=True):
    """(account, bot) an admin makes in its brain, the bot switched on, open to private chats."""
    a = cl.post("/me/brain/channels/new", json={"brain": str(brain), "channel": "telegram", "token": token}).json()["id"]
    b = cl.post("/me/brain/bots/new", json={"brain": str(brain), "name": name, "agent_slug": slug, "account_ids": [a],
                                            "muc_quyen": "read_docs", "audience": "all", "confirm_all": True}).json()["id"]
    if on:
        cl.post(f"/me/brain/bots/{b}/enable", json={"on": True})
    return a, b


def says(bot_id, account_id, text="con hang khong", chat="77"):
    """What a customer who writes gets back."""
    meta = {"chat_id": chat, "chat_type": "private", "user_id": chat, "user_name": "Khach", "account_id": account_id,
            "message_id": str(len(REPLIES) + 1)}
    return asyncio.run(chatbot_runtime._make_answer_fn(bot_id)(text, meta)).get("text") or ""


def maker(rec):
    return (rec or {}).get("made_by")


def bots_of_owner(brain=""):
    return {b["id"]: b for b in owner.get("/chatbots", params={"brain": str(brain)}).json()["bots"]}


acc, bot = make(lan, SHOP, "ban-hang", "tok-lanbot", "Bot cua Lan")
con = lan.post("/me/brain/connections/new", json={"brain": str(SHOP), "connector_id": "cloudflare", "label": "Rieng",
                                                  "fields": {"api_token": "lan-secret-1"}}).json()["id"]
born = {"id": "lan", "created": accounts.since("lan")}
check("8. what an account makes says who made it", born["created"] and maker(chatbot_store.get_bot(bot)) == born
      and maker(channel_accounts.get_account(acc)) == born and maker(mcp_store.get_connection(con)) == born)
own, _ = chatbot_store.create_bot({"name": "Bot cua chu", "agent_slug": "ban-hang", "brain": str(SHOP),
                                   "agent_brain": str(SHOP), "audience": "all", "xac_nhan_rui_ro": True,
                                   "token": "tok-chubot", "channel": "telegram"})
own_acc = chatbot_store.account_ids_of(chatbot_store.get_bot(own))[0]
check("8. what the owner makes carries nothing", all("made_by" not in x for x in (
    chatbot_store.get_bot(own), channel_accounts.get_account(own_acc))))
rows = bots_of_owner(SHOP)
check("8. the owner's list says who made it, and nothing on the owner's own", rows[bot]["maker"] == {"name": "Lan", "asleep": ""}
      and rows[bot]["enabled"] is True and "maker" not in rows[own], rows[bot].get("maker"))
rows = {a["id"]: a for a in owner.get("/channels/accounts", params={"brain": str(SHOP)}).json()["accounts"]}
check("8. so does the list of bot accounts", rows[acc]["maker"]["name"] == "Lan" and "maker" not in rows[own_acc])
check("8. it answers while its maker runs the brain", says(bot, acc) == "Xin chao" and says(own, own_acc) == "Xin chao",
      chatbot_log.doc(bot, 3))

# C3: the right goes
RUNS.discard(("lan", "Shop"))
n = len(REPLIES)
check("C3. the right is gone: it does not answer, nothing is composed or logged", says(bot, acc) == "" and len(REPLIES) == n
      and len(chatbot_log.doc(bot, 50)) == 1)
check("C3. it does not start, and says why", REAL_START(bot) == (False, chatbot_runtime.asleep_reason(chatbot_store.get_bot(bot)))
      and chatbot_store.get_bot(bot)["enabled"] is True)
row = bots_of_owner(SHOP)[bot]
check("C3. the owner sees it asleep, and why", row["maker"] == {"name": "Lan", "asleep": "left"} and row["enabled"] is False)
check("C3. a trial says so", owner.post(f"/chatbots/{bot}/try", data={"text": "alo"}).json().get("code") == "asleep")
check("C3. the owner's bot goes on", says(own, own_acc) == "Xin chao")
check("C3. its connection sleeps", made_by.connection_asleep(mcp_store.get_connection(con)) == "left")
row = next(x for x in owner.get("/connect/catalog").json()["connections"] if x["id"] == con)
check("C3. and reads as switched off", row["enabled"] is False and row["maker"] == {"name": "Lan", "asleep": "left"})
RUNS.add(("lan", "Shop"))
check("C3. the right is back: it answers again", says(bot, acc) == "Xin chao")
ODD["leave"] = 1
n = len(chatbot_log.doc(bot, 50))
check("C3. the right goes while the answer is composed: it is not sent", says(bot, acc) == ""
      and len(chatbot_log.doc(bot, 50)) == n)
ODD.clear()
RUNS.add(("lan", "Shop"))
WAITS = []


async def leaves_while_waiting(seconds):
    WAITS.append(seconds)
    RUNS.discard(("lan", "Shop"))


_was_sleep, chatbot_runtime._reply_sleep = chatbot_runtime._reply_sleep, leaves_while_waiting
got = asyncio.run(chatbot_runtime._make_answer_fn(bot, reply_delay=True)("con hang khong", {
    "chat_id": "78", "chat_type": "private", "user_id": "78", "user_name": "Khach", "account_id": acc, "message_id": "w1"}))
check("D4. the right goes while the answer waits its turn to be sent: it is not sent", len(WAITS) == 1 and not got.get("text"), got)
chatbot_runtime._reply_sleep = _was_sleep
RUNS.add(("lan", "Shop"))


async def rounds():
    """The running bots before the right goes, after the next round, and after it is back."""
    out, was = [], chatbot_runtime.start_bot
    chatbot_runtime.start_bot = REAL_START
    REAL_START(bot), REAL_START(own)
    for has in (True, False, True):
        (RUNS.add if has else RUNS.discard)(("lan", "Shop"))
        chatbot_runtime.check_makers()
        out.append((bot in chatbot_runtime._RUNNING or bot in chatbot_runtime._FILING, own in chatbot_runtime._RUNNING))
    chatbot_runtime.check_makers()
    chatbot_runtime.stop_bot(bot), chatbot_runtime.stop_bot(own)
    chatbot_runtime.start_bot = was
    return out


check("C3. polling stops with the right and starts again with it, the owner's never stops",
      asyncio.run(rounds()) == [(True, True), (False, True), (True, True)])
accounts.set_status("lan", accounts.LOCKED)
check("C3. a locked account's bot is asleep", says(bot, acc) == "")
accounts.set_status("lan", accounts.ACTIVE)
lan = client("lan", "matkhau-lan-1")

lent = lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": "telegram", "token": "tok-muon"}).json()["id"]
r = lan.post(f"/me/brain/bots/{own}/update", json={"account_ids": [own_acc, lent]})
check("C3. an admin adds its account to the owner's bot", r.status_code == 200 and says(own, lent) == "Xin chao", r.text)
RUNS.discard(("lan", "Shop"))
check("C3. the right is gone: silent on that account, answering on the owner's", says(own, lent) == ""
      and says(own, own_acc) == "Xin chao")
r = owner.post(f"/chatbots/{own}/update", data={"name": "Bot cua chu"})
check("8. the owner saves it: the account is the owner's from then on", r.status_code == 200
      and "made_by" not in channel_accounts.get_account(lent) and says(own, lent) == "Xin chao")
r = owner.post(f"/chatbots/{bot}/enable", data={"on": "1"})
check("8. the owner switches a sleeping one on: the owner's, with its account", r.status_code == 200
      and "made_by" not in chatbot_store.get_bot(bot) and "made_by" not in channel_accounts.get_account(acc)
      and says(bot, acc) == "Xin chao", r.text)
RUNS.add(("lan", "Shop"))
acc_l, bot_l = make(lan, SHOP, "ban-hang", "tok-lan2", "Bot hai")
RUNS.discard(("lan", "Shop"))
RUNS.add(("minh", "Shop")), OPENS.add(("minh", "Shop"))
row = next(b for b in minh.get("/me/brain/bots", params={"brain": str(SHOP)}).json()["bots"] if b["id"] == bot_l)
r = minh.post(f"/me/brain/bots/{bot_l}/enable", json={"on": True})
check("8. the next admin of the brain sees it asleep; switching it on makes it that one's", row["state"] == "asleep"
      and r.status_code == 200 and maker(chatbot_store.get_bot(bot_l))["id"] == "minh"
      and maker(channel_accounts.get_account(acc_l))["id"] == "minh" and says(bot_l, acc_l) == "Xin chao", r.text)
RUNS.discard(("minh", "Shop"))
RUNS.add(("lan", "Shop"))
accounts.create("tam", "Tam", "matkhau-tam-1")
RUNS.add(("tam", "Shop")), OPENS.add(("tam", "Shop"))
tam = client("tam", "matkhau-tam-1")
acc_t, bot_t = make(tam, SHOP, "ban-hang", "tok-tam", "Bot tam")
accounts.remove("tam")
accounts.create("tam", "Tam moi", "matkhau-tam-2")
if accounts.since("tam") == maker(chatbot_store.get_bot(bot_t))["created"]:
    made_by._change("bot", lambda b: b["id"] == bot_t and (b["made_by"].update(created="2001-01-01T00:00:00Z"), True)[1])
check("8. the same id given to someone else later does not wake it", says(bot_t, acc_t) == ""
      and bots_of_owner(SHOP)[bot_t]["maker"]["name"] != "Tam moi", bots_of_owner(SHOP)[bot_t]["maker"])

# C2: the inbox of its accounts, not of its bot
chatbot_runtime._ghi_nhom_cho(bot_l, {"chat_id": "-9", "chat_type": "group", "chat_title": "Nhom kin", "account_id": acc_l})
HIDDEN = set()
_plain, key_l = provider, f"telegram:{acc_l}"


def picky(q):
    return q.get("channel_account") not in HIDDEN if q.get("kind") == "inbox" else _plain(q)


access.set_provider(picky, "biz", kinds=KINDS)
seen_log = lan.get(f"/me/brain/bots/{bot_l}/log")
check("C2. with the inbox of the account: its log and who waits", seen_log.status_code == 200 and seen_log.json()["turns"]
      and any(b["waiting"] for b in lan.get("/me/brain/bots", params={"brain": str(SHOP)}).json()["bots"]), seen_log.text)
HIDDEN.add(key_l)


def of_lan():
    """What an admin without that inbox still gets of it."""
    page = lan.get("/me/brain/bots", params={"brain": str(SHOP)}).json()["bots"]
    got = [lan.get(f"/me/brain/bots/{bot_l}/{p}") for p in ("log", "chats")]
    return json.dumps([next(b for b in page if b["id"] == bot_l)["waiting"]]
                      + [x.json() if x.status_code == 200 else {} for x in got], ensure_ascii=False)


check("C2. without it: no log, no chats, nobody who waits", not any(w in of_lan() for w in ("con hang", "Nhom kin", "-9")), of_lan())
fresh = lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": "telegram", "token": "tok-thay"}).json()["id"]
for ids in ([], [fresh]):
    lan.post(f"/me/brain/bots/{bot_l}/update", json={"account_ids": ids})
    check(f"C2. taking the account off the bot opens nothing ({len(ids)} other)",
          not any(w in of_lan() for w in ("con hang", "Nhom kin", "-9")), of_lan())
chatbot_log.ghi(bot_l, {"hoi": "dong cu", "dap": "x", "chat_type": "private"})
check("C2. a row that does not say its account is the owner's alone", "dong cu" not in of_lan()
      and "dong cu" in owner.get(f"/chatbots/{bot_l}/log").text)
access.set_provider(provider, "biz", kinds=KINDS)

# Connections: the owner's own turns, C6, C9
DIALLED = []


async def fake_discover(conns, bo_qua=None):
    tools, route = [], {}
    for x in conns:
        fn = f"mcp__{x['namespace']}__docs"
        DIALLED.append(x["label"])
        tools.append({"fn": fn, "server": x["namespace"], "name": "docs", "description": "d",
                      "schema": {"type": "object", "properties": {}}})
        route[fn] = {"conn": x, "tool": "docs", "spec": {"key": x["id"], "url": x["url"], "headers": x["headers"]}}
    return tools, route
_was_discover, mcp_client.discover_resolved = mcp_client.discover_resolved, fake_discover
both, _ = mcp_store.add_connection("cloudflare", {"label": "Chung", "fields": {"api_token": "shared-secret-2"}})


def dialled(vault, who=""):
    DIALLED.clear()
    mcp_hub.invalidate_cache()
    was, mcp_hub._hub_account = mcp_hub._hub_account, lambda: who
    try:
        asyncio.run(mcp_hub._discover_all_cached("full", vault_root=str(vault), include_plugins=False))
    finally:
        mcp_hub._hub_account = was
    return sorted(DIALLED)


check("8. the owner's turns leave the connection alone, in its brain too", dialled(SHOP) == ["Chung"] == dialled(KHO), DIALLED)
check("C6. its name is not among the words of speech recognition", voice_ear._mcp_labels() == ["Chung"], voice_ear._mcp_labels())
conn = mcp_store.get_connection(con)
was = mcp_hub._hub_account
mcp_hub._hub_account = lambda: "lan"
check("8. people of its brain use it", mcp_hub._not_ours(conn) == "" and [c["id"] for c in mcp_hub._used_in([conn], str(SHOP))] == [con]
      and mcp_hub._used_in([conn], str(KHO)) == [])
RUNS.discard(("lan", "Shop"))
check("C3. not once its maker no longer runs the brain", mcp_hub._not_ours(conn) and mcp_hub._used_in([conn], str(SHOP)) == [])
RUNS.add(("lan", "Shop"))
mcp_hub._hub_account = was
mcp_store.delete_connection(both)
check("C9. one brain's connection switches nothing on elsewhere, nor for the owner", mcp_hub._has_connections() is False
      and all(mcp_hub.claude_config_path("full", vault_root=str(d)) is None for d in (KHO, SHOP)))
r = owner.post("/connect/update", json={"id": con, "label": "Rieng moi"})
check("8. a new name alone does not take it over", r.json()["ok"] and maker(mcp_store.get_connection(con))["id"] == "lan")
r = owner.post("/connect/update", json={"id": con, "take_over": True, "enabled": True})
check("8. the owner's button does: used by the owner's turns in that brain", r.json()["ok"]
      and "made_by" not in mcp_store.get_connection(con) and dialled(SHOP) == ["Rieng moi"] and dialled(KHO) == []
      and mcp_hub.claude_config_path("full", vault_root=str(SHOP)) and mcp_hub.claude_config_path("full", vault_root=str(KHO)) is None)
r = lan.post(f"/me/brain/connections/{con}/update", json={"fields": {"api_token": "lan-secret-2"}})
check("8. and a new key of the admin's takes it out of them again", r.status_code == 200
      and maker(mcp_store.get_connection(con))["id"] == "lan" and dialled(SHOP) == [], r.text)

# C5: names
for name in ("Kho", "kho", "KHO ", "Khó", "\u212aho", "Kh\u043e", "brain default", "Bráin  Default"):
    r = lan.post("/me/brain/settings", json={"brain": str(SHOP), "name": name})
    check(f"C5. not a name for this brain: {ascii(name)}", r.status_code == 409 and "Kho" not in r.text, r.text)
check("C5. a free name is fine, its own too", all(
    lan.post("/me/brain/settings", json={"brain": str(SHOP), "name": x}).status_code == 200 for x in ("Tiem banh", "Shop")))

# C7: the security log
LOG = _STATE / "security_log.jsonl"


def noted():
    return sum('"brain_changed_by_account"' in line for line in LOG.read_text(encoding="utf-8").splitlines()) if LOG.exists() else 0


check("C7. the event is a known one, with words in both languages", "brain_changed_by_account" in security_log.EVENTS and all(
    "sec.ev.brain_changed_by_account" in json.loads((ROOT / f"dashboard/i18n/{x}.json").read_text(encoding="utf-8")) for x in ("vi", "en")))
n = noted()
for _ in range(5):
    lan.post(f"/me/brain/channels/{fresh}/update", json={"label": "Mot ten"})
check("C7. a change is one line, the same save again none", noted() - n <= 1, noted() - n)
for i in range(routes_file.MAX_NOTES + 15):
    lan.post(f"/me/brain/channels/{fresh}/update", json={"label": f"Ten {i}"})
n = noted()
lan.post(f"/me/brain/channels/{fresh}/update", json={"label": "Ten nua"})
check("C7. an account cannot fill it", noted() == n and channel_accounts.get_account(fresh)["label"] == "Ten nua", (n, noted()))

# C8: a limit counted where it is written
_max = brain_admin.MAX_ACCOUNTS
brain_admin.MAX_ACCOUNTS = len([a for a in channel_accounts.list_accounts()
                                if brain_ident.same_brain(a.get("brain"), str(SHOP))]) + 2


def one_more(i):
    return lan.post("/me/brain/channels/new", json={"brain": str(SHOP), "channel": "telegram", "token": f"tok-nhieu{i}"}).status_code


with ThreadPoolExecutor(12) as pool:
    got = list(pool.map(one_more, range(12)))
check("C8. twelve at once, two places: two are made", got.count(200) == 2, got)
brain_admin.MAX_ACCOUNTS = _max

# C1, C4: the brain is deleted
HEARD = []
owner.post("/brains/delete", data={"name": HOAB.name, "confirm": HOAB.name})      # its Sub Brain goes first
made_by.on_brain_deleted("test", HEARD.append)
made_by.on_brain_deleted("broken", lambda name: 1 / 0)
(_BRAINS / "Brain Default" / "agents").mkdir(exist_ok=True)
(_BRAINS / "Brain Default" / "agents" / "ban-hang.md").write_text("---\nname: Cua chu\n---\nNoi bo.\n", encoding="utf-8")
lan.post(f"/me/brain/bots/{bot_l}/update", json={"account_ids": [acc_l]})
lan.post(f"/me/brain/bots/{bot_l}/enable", json={"on": True})
before_log = chatbot_log.doc(bot_l, 50)
# D1, D2: the owner's own there too: a bot on its own account, one on an account with no brain, a connection it took over
acc_o = channel_accounts.create_account({"channel": "telegram", "token": "tok-cua-chu", "external_id": "cua_chu", "label": "Cua chu",
                                      "brain": str(SHOP)})[0]
acc_n = channel_accounts.create_account({"channel": "telegram", "token": "tok-khong-brain", "external_id": "khong_brain",
                                      "label": "Khong brain"})[0]
own_bots = []
for name, acc in (("Bot cua chu", acc_o), ("Bot khong brain", acc_n)):
    bid, err = chatbot_store.create_bot({"name": name, "brain": str(SHOP), "agent_brain": str(SHOP), "agent_slug": "ban-hang",
                                         "account_ids": [acc], "muc_quyen": "suggest"})
    check(f"D2. the owner has {name} there", bool(bid), err)
    own_bots.append(bid)
con_o = lan.post("/me/brain/connections/new", json={"brain": str(SHOP), "connector_id": "google-maps",
                                                    "fields": {"api_key": "lan-secret-9"}}).json()["id"]
owner.post("/connect/update", json={"id": con_o, "take_over": True, "fields": {"api_key": "OWNER-secret-XYZ"}})
check("D1. the owner took a connection over", "made_by" not in mcp_store.get_connection(con_o)
      and mcp_store.brains_of(mcp_store.get_connection(con_o)) == ("Shop",))
KEY_SAID = "x" * 172 + " key OWNER-secret-XYZ is not valid"      # cut at 200 characters, the key would show its first half


async def lists(spec, fresh=False):
    return [{"name": mcp_catalog.get("google-maps")["validate"]["tool"]}]


async def refuses(spec, tool, args):
    return "ERROR:" + KEY_SAID


async def cannot_dial(spec, fresh=False):
    raise RuntimeError(KEY_SAID + "y" * 380)      # and so would the last 400 of this one


_pool = (mcp_client.pool.list_tools, mcp_client.pool.call_tool)
said = []
for mcp_client.pool.list_tools in (lists, cannot_dial):
    mcp_client.pool.call_tool = refuses
    said.append(str(asyncio.run(real_validate(con_o)).get("error")))
mcp_client.pool.list_tools, mcp_client.pool.call_tool = _pool
check("D5. what the service says of a key is cleaned before it is cut", all("***" in x for x in said) and not any(
    p in x for x in said for p in ("OWNER", "secret", "XYZ")), said)
own_before = [{k: v for k, v in chatbot_store.get_bot(b).items() if k != "accounts"} for b in own_bots]
r = owner.post("/brains/delete", data={"name": "Shop", "confirm": "Shop"})
check("C1. the owner deletes the brain", r.status_code == 200 and not SHOP.exists(), r.text)
check("8. the plugins hear of it once, one that fails stops nothing", HEARD == ["Shop"], HEARD)
recs = (chatbot_store.get_bot(bot_l), channel_accounts.get_account(acc_l), mcp_store.get_connection(con))
check("C1. what an account made there is off and marked, nothing is deleted", all(maker(x).get("gone") is True for x in recs)
      and not recs[0]["enabled"] and not recs[2]["enabled"] and chatbot_log.doc(bot_l, 50) == before_log)
check("D2. the owner's own bots go on as before", [{k: v for k, v in chatbot_store.get_bot(b).items() if k not in ("accounts", "old_brain")}
                                                   for b in own_bots] == own_before)
rec = mcp_store.get_connection(con_o)
check("D1. a connection the owner took over is off, and an ordinary one of the owner's", not rec["enabled"] and "brains" not in rec)
chatbot_store.set_enabled(bot_l, True)      # as if a turn were already on its way
n = len(REPLIES)
check("C1. it never answers from the default brain", says(bot_l, acc_l) == "" and len(REPLIES) == n)
chatbot_store.set_enabled(bot_l, False)
rows = bots_of_owner("brain")
check("C1. the owner finds it with the default brain, and why it sleeps", rows[bot_l]["maker"]["asleep"] == "gone", list(rows))
rows = {a["id"]: a for a in owner.get("/channels/accounts", params={"brain": "brain"}).json()["accounts"]}
check("C1. its account too", rows.get(acc_l, {}).get("maker", {}).get("asleep") == "gone", list(rows))
r = owner.post(f"/chatbots/{bot_l}/enable", data={"on": "1"})
check("C1. switching it on does not start it on the default brain", r.status_code == 400
      and not chatbot_store.get_bot(bot_l)["enabled"], r.text)

(SHOP / "agents").mkdir(parents=True)
(SHOP / "agents" / "ban-hang.md").write_text("---\nname: Ban hang moi\n---\nMoi.\n", encoding="utf-8")
main._brain_paths_changed()
mcp_hub.invalidate_cache()
pages = {p: lan.get(f"/me/brain/{p}", params={"brain": str(SHOP)}).json() for p in ("bots", "channels", "connections")}
check("C4. a brain made again under that name: its admin finds nothing of the old one", bot_l not in json.dumps(pages)
      and acc_l not in json.dumps(pages) and con not in json.dumps(pages), pages)
left_of_owner = own_bots + [acc_o, acc_n, con_o]
check("D1, D2. nor of the owner's: bots, accounts, connections", not any(x in json.dumps(pages) for x in left_of_owner), pages)
check("D2. nor their customers' chats", not {f"telegram:{acc_o}", f"telegram:{acc_n}"} & set(channel_accounts.keys_of_brain(str(SHOP))))
check("D1, D2. nor by asking for them", all(lan.request(m, p, **({"json": b} if m == "POST" else {})).status_code == 404 for m, p, b in (
    ("GET", f"/me/brain/bots/{own_bots[0]}/log", None), ("POST", f"/me/brain/bots/{own_bots[0]}/delete", {}),
    ("POST", f"/me/brain/channels/{acc_o}/update", {"label": "x"}), ("POST", f"/me/brain/connections/{con_o}/update", {"enabled": True}))))
r = owner.post(f"/chatbots/{own_bots[0]}/update", data={"name": "Bot cua chu", "agent_slug": "ban-hang", "brain": str(SHOP),
                                                        "agent_brain": str(SHOP)})
check("D2. once the owner saves its bot in the new brain, it is part of that one", r.status_code == 200
      and own_bots[0] in json.dumps(lan.get("/me/brain/bots", params={"brain": str(SHOP)}).json())
      and own_bots[1] not in json.dumps(lan.get("/me/brain/bots", params={"brain": str(SHOP)}).json()), r.text)
for b in own_bots:
    chatbot_store.delete_bot(b)
check("C4. nor by asking for it", all(lan.request(m, p, **({"json": b} if m == "POST" else {})).status_code == 404 for m, p, b in (
    ("GET", f"/me/brain/bots/{bot_l}/log", None), ("GET", f"/me/brain/bots/{bot_l}/chats", None),
    ("POST", f"/me/brain/bots/{bot_l}/enable", {"on": True}), ("POST", f"/me/brain/channels/{acc_l}/update", {"label": "x"}),
    ("POST", f"/me/brain/connections/{con}/update", {"enabled": True}), ("POST", f"/me/brain/connections/{con}/test", {}))))
check("C4. nor is the old connection used there", con not in mcp_store.ids_of_brain("Shop") and dialled(SHOP, "lan") == [], DIALLED)
r = lan.post("/me/brain/bots/new", json={"brain": str(SHOP), "name": "Muon", "agent_slug": "ban-hang", "account_ids": [acc_l]})
check("C4. nor can a new bot there take the old account", r.status_code in (403, 404), r.text)
r = owner.post(f"/chatbots/{bot_l}/update", data={"name": "Bot hai", "agent_slug": "ban-hang", "brain": str(SHOP), "agent_brain": str(SHOP)})
check("8. the owner saves it: the owner's again", r.status_code == 200 and "made_by" not in chatbot_store.get_bot(bot_l)
      and "made_by" not in channel_accounts.get_account(acc_l), r.text)
owner.post("/connect/toggle", json={"id": con})
rec = mcp_store.get_connection(con)
check("8. switching a connection of a deleted brain on makes it an ordinary one of the owner's", rec["enabled"]
      and "made_by" not in rec and "brains" not in rec, sorted(rec))

# the other way a brain is deleted: another machine deleted it
acc_g, bot_g = make(lan, SHOP, "ban-hang", "tok-maykhac", "Bot may khac")
con_g = lan.post("/me/brain/connections/new", json={"brain": str(SHOP), "connector_id": "cloudflare",
                                                    "fields": {"api_token": "lan-secret-3"}}).json()["id"]
HEARD.clear()
time.sleep(1.1)
mirror = _TMP / "mirror"
mirror.mkdir()
git_brain.write_tombstone(str(mirror), "Shop")
for _ in range(2):
    git_brain._apply_tombstones(str(_BRAINS), str(mirror), str(_STATE / "brain-trash"), ["Brain Default"])
check("C4. deleted from another machine: the same, and told once", not SHOP.exists() and HEARD == ["Shop"]
      and all(maker(x).get("gone") is True and not x.get("enabled") for x in (
          chatbot_store.get_bot(bot_g), mcp_store.get_connection(con_g))) and says(bot_g, acc_g) == "", HEARD)
made_by.forget_listener("test"), made_by.forget_listener("broken")
mcp_client.discover_resolved = _was_discover
chatbot_runtime._deps.clear()
chatbot_runtime._deps.update(_was_deps)

print()
if _fails:
    print("FAILED:", _fails)
    raise SystemExit(1)
print("ALL OK")
