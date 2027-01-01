"""Model and effort in the chat box of an account that is not the owner (2026-12-31, /me/chat/models and the pick routes
of /me/sessions/{id}).

    python tests/run.py member_chat_pick      (no network, no vendor sign-in)

Contract:
1. The picker gets only the cards the owner granted, plus the card the person's chats run on, marked as not theirs to
   change when it is the owner's choice. Never a key, an account name or an account id. It needs no plugin page.
2. A person with no grant picks nothing: both routes refuse, and a refused pick makes no chat.
3. A pick holds for its chat only: other chats, the person's Models page, other people and the owner's settings do not
   move. The effort goes with the card of that chat.
4. It is asked about again on every turn: a grant taken back, or a card whose accounts are no longer for the person,
   runs the chat as the person's other ones, and the pick counts again once it is allowed again.
5. Only the account's own chats: the owner's, another account's and an unknown one answer 404 and do not change. A chat
   the page names before its first message is made for that account, on a brain it may open.
6. A new chat opens on the model the person picked most in that brain; the page's suggestion is no vote and never
   replaces a pick. A new chat with a partner opens on the last pick made with it.
7. The route view says "out of quota" or "cannot run", never which sign-in or lock is behind it.
8. The turns of the page and of a linked channel run on the pick.
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-member-pick-"))
for d in (_TMP / "state", _TMP / "brains" / "Work" / "agents", _TMP / "brains" / "Secret"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import config as cfgmod   # noqa: E402

OWNER_NAME, OWNER_PW = "admin", "matkhau-chu-1"
_s = cfgmod.read_settings()
_s["auth"] = {"username": OWNER_NAME, **dict(zip(("password_hash", "salt"), cfgmod.hash_password(OWNER_PW)))}
cfgmod.write_settings(_s)

import access             # noqa: E402
import accounts           # noqa: E402
import ai_accounts        # noqa: E402
import identity           # noqa: E402
import main               # noqa: E402
import member_models      # noqa: E402
import model_routing      # noqa: E402
import user_prefs         # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


SECRET = "Gmail rieng cua chu"
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    m = cfg["model"]
    m["main"] = {"provider": "openrouter", "model": "owner/big"}
    m["order"] = ["openrouter", "groq"]
    m["profiles"] = {"openrouter": {"model": "owner/big", "reasoning": "high"},
                     "groq": {"model": "g-owner", "reasoning": "medium"}}
    model_routing.save_accounts(m, "openrouter", [
        {"id": "acc_shared01", "label": SECRET, "enabled": True, "key": "sk-or-v1-shared000001"}], "openrouter_key")
    model_routing.save_accounts(m, "groq", [
        {"id": "acc_groq0001", "label": SECRET, "enabled": True, "key": "gsk_owner0000001"}], "groq_api_key")
    m["catalog"] = {"openrouter": ["owner/big", "a/one", "b/two"], "groq": ["g-owner", "g-two"]}
    cfgmod.write_settings(cfg)

for uid, name in (("lan", "Lan"), ("hung", "Hùng")):
    accounts.create(uid, name)
    accounts.set_password(uid, f"matkhau-{uid}-1")

CARDS = {"lan": {"openrouter", "groq"}, "hung": set()}
ONLY = {}
SHARED = {"openrouter|acc_shared01": {"lan", "hung"}, "groq|acc_groq0001": {"lan", "hung"}}
BRAINS = {"Work"}


def provider(q):
    uid, kind = q.get("user_id"), q.get("kind")
    if kind == "ai_account":
        return q.get("holder") == uid or uid in SHARED.get(f"{q.get('provider')}|{q.get('account')}", ())
    if kind == "model":
        return q.get("provider") in CARDS.get(uid, ()) or (q.get("provider"), q.get("model")) in ONLY.get(uid, ())
    if kind == "brain":
        return q.get("brain") in BRAINS
    return kind in ("route", "socket", "channel", "agent", "partner")


access.set_provider(provider, name="fake", kinds=("ai_account",))


def login(name, pw):
    c = TestClient(main.app)
    assert c.post("/auth/login", data={"username": name, "password": pw}).json().get("ok")
    return c


owner_c, lan, hung = login(OWNER_NAME, OWNER_PW), login("lan", "matkhau-lan-1"), login("hung", "matkhau-hung-1")
WORK = str(_TMP / "brains" / "Work")
store = main.get_store()


def owner_choices():
    now = cfgmod.read_settings()["model"]
    return json.dumps({k: now.get(k) for k in ("main", "order", "profiles", "reasoning", "auxiliary", "accounts", "catalog")},
                      sort_keys=True)


install = owner_choices()


def models(c=lan):
    return c.get("/me/chat/models").json()["model"]


def picks(m):
    return [p["id"] for p in m["providers"] if p["configured"]]


def pick(c, sid, prov, model, **kw):
    return c.post(f"/me/sessions/{sid}/model", data={"provider": prov, "model": model, "brain": WORK, **kw})


def effort(c, sid, level, **kw):
    return c.post(f"/me/sessions/{sid}/reasoning", data={"level": level, "brain": WORK, **kw})


def meta(c, sid):
    return c.get(f"/me/sessions/{sid}/meta")


def runs(uid, sid=None):
    """(card, model, effort) the next turn of this chat runs on, from the function the turn itself asks."""
    row = store.get_session(sid) if sid else None
    cfg_, prov, _k, _key, model, why = main._member_engine(uid, cfgmod.read_settings(), chat=row)
    return (prov, model, main._chat_reasoning(cfg_, prov)) if not why else why


# ---- 1. what the picker gets ----
d = models()
check("1. the granted cards, in the order the person's chats use them", picks(d) == ["openrouter", "groq"], d)
check("1. ... and what those chats run on", d["main"] == {"provider": "openrouter", "model": "owner/big", "mine": True}
      and d["reasoning"] == "high" and d["providers"][0]["is_main"] is True, d)
check("1. each card says the effort it runs at", [p["reasoning"] for p in d["providers"]] == ["high", "medium"], d)
text = lan.get("/me/chat/models").text + hung.get("/me/chat/models").text
check("1. never a key, an account name or its id", not [x for x in (SECRET, "sk-or", "gsk_", "acc_", "_key") if x in text], text)
check("1. the names of a card, with no plugin page for staff", ai_accounts.ready() is False
      and lan.get("/me/models", params={"provider": "groq"}).json() == {"ok": True, "models": ["g-owner", "g-two"]}
      and lan.get("/me/models").json()["on"] is False)
h = models(hung)
check("1. no grant: the card their chats run on, not theirs to change", picks(h) == [] and h["providers"] == [
    {"id": "openrouter", "label": h["providers"][0]["label"], "configured": False, "is_main": True, "reasoning": "high"}]
      and h["main"] == {"provider": "openrouter", "model": "owner/big", "mine": False}, h)
check("1. ... and no names", hung.get("/me/models", params={"provider": "openrouter"}).json()["models"] == [])
for path in ("/me/chat/models", "/me/chat/route", "/me/sessions/x/meta"):
    check(f"1. {path}: the owner has their own, a stranger none", owner_c.get(path).status_code == 400
          and TestClient(main.app).get(path).status_code in (401, 403))

# ---- 2. no grant, no pick ----
r1, r2 = pick(hung, "hung-new", "openrouter", "a/one"), effort(hung, "hung-new", "low")
check("2. a person with no grant picks neither model nor effort", (r1.status_code, r2.status_code) == (403, 403), r2.text)
check("2. ... not even the owner's own model", pick(hung, "hung-new", "openrouter", "owner/big").status_code == 403)
check("2. ... and no chat was made", store.get_session("hung-new") is None)
ONLY["hung"] = {("openrouter", "b/two")}
check("2. one granted model: that one only", picks(models(hung)) == ["openrouter"]
      and pick(hung, "hung-1", "openrouter", "a/one").status_code == 403
      and pick(hung, "hung-1", "groq", "g-two").status_code == 403
      and pick(hung, "hung-1", "openrouter", "b/two").json()["ok"] is True and runs("hung", "hung-1")[1] == "b/two")
for label, prov, model in (("an unknown card", "nope", "x"), ("a card with no sign-in here", "openai", "gpt-9"),
                           ("a model name with a bad shape", "openrouter", "-rf")):
    check(f"2. refused: {label}", pick(lan, "lan-bad", prov, model).status_code == 403
          and store.get_session("lan-bad") is None)
check("2. refused: an unknown effort", effort(lan, "lan-bad", "turbo").status_code == 400
      and store.get_session("lan-bad") is None)

# ---- 3. one chat only ----
check("3. a pick before the first message makes the chat", pick(lan, "lan-1", "groq", "g-two").json()
      == {"ok": True, "pinned_provider": "groq", "pinned_model": "g-two"})
check("3. ... it belongs to the person, on the brain on screen", store.session_user("lan-1") == "lan"
      and store.get_session("lan-1")["brain"] == main._brain_key(WORK))
check("3. its turns run on it, at the effort of that card", runs("lan", "lan-1") == ("groq", "g-two", "medium"), runs("lan", "lan-1"))
check("3. other chats do not", runs("lan") == ("openrouter", "owner/big", "high"), runs("lan"))
check("3. an effort for that chat", effort(lan, "lan-1", "low").json()["pinned_reasoning"] == "low"
      and runs("lan", "lan-1") == ("groq", "g-two", "low") and runs("lan")[2] == "high", runs("lan", "lan-1"))
effort(lan, "lan-2", "ultra")
check("3. an effort alone goes on the card the chat runs on", runs("lan", "lan-2") == ("openrouter", "owner/big", "ultra"),
      runs("lan", "lan-2"))
d = meta(lan, "lan-1").json()
check("3. the chat says what was picked in it", (d["pinned_provider"], d["pinned_model"], d["pinned_reasoning"], d["pin_ok"])
      == ("groq", "g-two", "low", True) and d["route"]["fallback"] is False and d["route"]["model"] == "g-two", d)
check("3. nothing of it is saved for the person, for others or for the owner", user_prefs.get("lan") == {}
      and runs("hung")[1] == "owner/big" and owner_choices() == install, (user_prefs.get("lan"), runs("hung")))
user_prefs.update("lan", {"main_model": {"provider": "groq", "model": "g-two"}})
pick(lan, "lan-3", "openrouter", "a/one")
check("3. over the person's own Models page too, and that page keeps its choice", runs("lan", "lan-3")[:2]
      == ("openrouter", "a/one") and runs("lan")[:2] == ("groq", "g-two"), (runs("lan", "lan-3"), runs("lan")))
main._PIN_LIMITED.clear()
real_ready = main._route_ready
main._route_ready = lambda m, p: p != "openrouter" and real_ready(m, p)
check("3. the card picked rests: the next one of the person answers, with its own model and effort",
      runs("lan", "lan-3") == ("groq", "g-two", "medium"), runs("lan", "lan-3"))
main._route_ready = real_ready
user_prefs.update("lan", {"main_model": None})
check("3. given back: as the other chats", pick(lan, "lan-3", "", "").json()["ok"] is True
      and runs("lan", "lan-3") == ("openrouter", "owner/big", "high"), runs("lan", "lan-3"))

# ---- 4. asked again on every turn ----
CARDS["lan"].discard("groq")
check("4. the grant taken back: the chat runs as the person's other ones", runs("lan", "lan-1")
      == ("openrouter", "owner/big", "high"), runs("lan", "lan-1"))
d = meta(lan, "lan-1").json()
check("4. ... and says the pick does not count now, without naming it", d["pin_ok"] is False
      and (d["pinned_provider"], d["pinned_model"], d["pinned_reasoning"]) == (None, None, None) and "g-two" not in json.dumps(d)
      and d["route"]["model"] == "owner/big" and d["route"]["fallback"] is False, d)
ONLY["lan"] = {("groq", "g-owner")}
check("4. another model of that card is no stand-in", runs("lan", "lan-1")[:2] == ("openrouter", "owner/big"))
ONLY["lan"] = set()
CARDS["lan"].add("groq")
check("4. granted again, it counts again", runs("lan", "lan-1") == ("groq", "g-two", "low"))
pick(lan, "lan-4", "groq", "g-two")
CARDS["lan"].discard("groq")
check("4. an effort picked while the model does not count goes to the one that answers",
      effort(lan, "lan-4", "low").json()["ok"] is True and runs("lan", "lan-4") == ("openrouter", "owner/big", "low")
      and meta(lan, "lan-4").json()["pinned_reasoning"] == "low" and meta(lan, "lan-4").json()["pin_ok"] is True, runs("lan", "lan-4"))
CARDS["lan"].add("groq")
SHARED["groq|acc_groq0001"].discard("lan")
check("4. no account of that card for the person: not listed, not picked, not run", picks(models()) == ["openrouter"]
      and pick(lan, "lan-9", "groq", "g-two").status_code == 403 and runs("lan", "lan-1")[0] == "openrouter")
SHARED["groq|acc_groq0001"].add("lan")
took, CARDS["lan"] = CARDS["lan"], set()
check("4. every grant taken back: the effort of a chat goes too", runs("lan", "lan-2") == ("openrouter", "owner/big", "high")
      and meta(lan, "lan-2").json()["pinned_reasoning"] is None, runs("lan", "lan-2"))
CARDS["lan"] = took
accounts.set_status("lan", accounts.LOCKED)
check("4. a locked account picks nothing", pick(lan, "lan-1", "openrouter", "a/one").status_code in (401, 403)
      and store.get_session("lan-1")["pinned_model"] == "g-two")
accounts.set_status("lan", accounts.ACTIVE)
lan = login("lan", "matkhau-lan-1")

# ---- 5. whose chat ----
store.create_session(brain=main._brain_key(WORK), session_id="owners", user_id=identity.OWNER_ID)
for sid in ("owners", "hung-1"):
    was = store.get_session(sid)
    got = (meta(lan, sid).status_code, pick(lan, sid, "groq", "g-two").status_code, effort(lan, sid, "low").status_code)
    check(f"5. {sid}: not found, and not changed", got == (404, 404, 404) and store.get_session(sid) == was, got)
check("5. an unknown chat", meta(lan, "nobody").status_code == 404
      and lan.post("/me/sessions/nobody/model", data={"provider": "groq", "model": "g-two"}).status_code == 404
      and lan.post("/me/sessions/nobody/reasoning", data={"level": "low"}).status_code == 404)
check("5. giving back a pick makes no chat", pick(lan, "lan-e", "", "").status_code == 404
      and effort(lan, "lan-e", "").status_code == 404 and store.get_session("lan-e") is None)
check("5. a new chat on a brain that is not theirs", pick(lan, "lan-s", "groq", "g-two",
      brain=str(_TMP / "brains" / "Secret")).status_code == 403 and store.get_session("lan-s") is None)
check("5. an id that is not a plain one", pick(lan, "a.b", "groq", "g-two").status_code == 404
      and store.get_session("a.b") is None)
user_prefs.update("lan", {"default_brain": WORK})
pick(lan, "lan-d", "openrouter", "a/one", brain="brain")
check("5. \"brain\" is the person's own default", (store.get_session("lan-d") or {}).get("brain") == main._brain_key(WORK))

# ---- 6. what a new chat opens on ----
for sid in ("lan-1", "lan-3", "lan-4", "lan-d"):
    store.delete(sid)
r = lan.get("/me/chat/route", params={"brain": WORK}).json()
check("6. nothing picked yet: the person's own first card", (r["provider"], r["model"], r.get("preferred"))
      == ("openrouter", "owner/big", None), r)
for i, (prov, model) in enumerate((("groq", "g-two"), ("openrouter", "a/one"), ("groq", "g-two"))):
    pick(lan, f"lan-v{i}", prov, model)
r = lan.get("/me/chat/route", params={"brain": "brain"}).json()
check("6. the model picked most in that brain", (r["provider"], r["model"], r.get("preferred")) == ("groq", "g-two", True), r)
r = hung.get("/me/chat/route", params={"brain": WORK}).json()
check("6. another person's picks do not count, and one pick away from a model they cannot pick back holds no new chat",
      (r["provider"], r["model"], r.get("preferred")) == ("openrouter", "owner/big", None)
      and ("openrouter", "b/two") in store.frequent_chat_models(main._brain_keys(WORK), "hung")
      and models(hung)["main"]["mine"] is False, r)
check("6. ... and their chat goes back to it", runs("hung", "hung-1")[1] == "b/two"
      and pick(hung, "hung-1", "", "").json()["ok"] is True and runs("hung", "hung-1")[1] == "owner/big")
CARDS["lan"].discard("groq")
r = lan.get("/me/chat/route", params={"brain": WORK}).json()
check("6. ... while it is still granted: else the next one", (r["provider"], r["model"], r.get("preferred"))
      == ("openrouter", "a/one", True), r)
CARDS["lan"].add("groq")
check("6. the suggestion is kept in the new chat", pick(lan, "lan-auto", "openrouter", "b/two", automatic="1").json()["ok"] is True
      and runs("lan", "lan-auto")[1] == "b/two")
check("6. ... never over a pick", pick(lan, "lan-v0", "openrouter", "b/two", automatic="1").status_code == 409
      and runs("lan", "lan-v0")[1] == "g-two")
check("6. ... and is no vote", ("openrouter", "b/two") not in store.frequent_chat_models(main._brain_keys(WORK), "lan"))
CARDS["lan"].discard("groq")
check("6. ... and one taken back since the page asked holds nothing up", pick(lan, "lan-late", "groq", "g-two", automatic="1").json()
      == {"ok": True, "pinned_provider": None, "pinned_model": None} and store.get_session("lan-late") is None)
CARDS["lan"].add("groq")
(_TMP / "brains" / "Work" / "agents" / "ke-toan.md").write_text(
    "---\nname: Kế toán\ndescription: Sổ sách\n---\nBạn là kế toán.\n", encoding="utf-8")
real_allowed, main.account_agents.allowed_in = main.account_agents.allowed_in, lambda *a, **k: True


def with_partner():
    sid = lan.post("/me/sessions/new", json={"brain": WORK, "agent": "ke-toan"}).json()["id"]
    store.append_message(sid, "user", "x")
    return sid


a = with_partner()
check("6. a chat with a partner runs on the person's model until they pick one", runs("lan", a)[:2] == ("openrouter", "owner/big"))
pick(lan, a, "groq", "g-two")
effort(lan, a, "low")
b = with_partner()
check("6. the next chat with it opens on that pick", a != b and runs("lan", b) == ("groq", "g-two", "low"), runs("lan", b))
CARDS["lan"].discard("groq")
c = with_partner()
check("6. ... while it is granted", store.get_session(c)["pinned_provider"] is None and runs("lan", c)[0] == "openrouter")
CARDS["lan"].add("groq")
main.account_agents.allowed_in = real_allowed

# ---- 7. what the route view says ----
KEYS = {"provider", "model", "name", "selected_provider", "selected_model", "selected_name", "fallback", "reasoning",
        "pin_ok", "limited", "reason", "until", "content"}
main._route_ready = lambda m, p: p != "groq" and real_ready(m, p)
r = meta(lan, "lan-v0").json()["route"]
check("7. the card picked cannot run: which one answers, and no reason beyond that", r["fallback"] is True
      and r["provider"] == "openrouter" and r["selected_model"] == "g-two" and r["reason"] == "unavailable"
      and set(r) <= KEYS, r)
until = time.time() + 3600
real_state, main._member_card_state = main._member_card_state, lambda m, p, rows: (p != "groq", int(until) if p == "groq" else 0)
r = meta(lan, "lan-v0").json()["route"]
check("7. out of quota: until when", r["reason"] == "quota" and int(r["until"]) == int(until)
      and r["limited"] == {"groq": int(until)} and set(r) <= KEYS, r)
main._member_card_state, main._route_ready = real_state, real_ready

# ---- 8. the turns ----
seen = []


async def answer(principal, sid, text_, root, mid, tag, prov, key, model, mcfg, **kw):
    seen.append((sid, prov, model, main._chat_reasoning(mcfg, prov)))
    return "ok", "ok", model, []


frames = []


async def say(uid, obj):
    frames.append(obj)


async def reply(obj):
    frames.append(obj)


async def turn(sid, uid="lan"):
    await main._member_message(identity.user(uid, "session"), {"message": "hi", "session_id": sid, "brain": WORK}, reply)
    ent = main._MEMBER_RUNNING.get(sid)
    if ent and ent.get("task"):
        await ent["task"]

real_answer, main._member_answer = main._member_answer, answer
real_send, main._member_send = main._member_send, say
effort(lan, "lan-v0", "xhigh")
asyncio.run(turn("lan-v0"))
check("8. a message runs on the model and effort of its chat", seen[-1:] == [("lan-v0", "groq", "g-two", "xhigh")], (seen, frames))
check("8. ... and the page hears which model answers", [(f["model"], f["fallback"]) for f in frames if f.get("type") == "route"]
      == [("g-two", False)], frames)
frames.clear()
asyncio.run(turn("lan-plain"))
check("8. a chat with no pick runs as before, and says nothing", seen[-1] == ("lan-plain", "openrouter", "owner/big", "high")
      and not [f for f in frames if f.get("type") == "route"], (seen[-1], frames))
CARDS["lan"].discard("groq")
frames.clear()
asyncio.run(turn("lan-v0"))
check("8. taken back between two messages: the next turn does not use it", seen[-1][1:] == ("openrouter", "owner/big", "high")
      and [f["pin_ok"] for f in frames if f.get("type") == "route"] == [False], (seen[-1], frames))
CARDS["lan"].add("groq")
real_ch = access.channel_allowed
access.channel_allowed = lambda *a, **k: True
main.channel_links.set_session("telegram", "777", "lan", "lan-v0")
real_of, main.channel_links.session_of = main.channel_links.session_of, lambda ch, raw: "lan-v0"
asyncio.run(main._member_channel_turn("lan", "telegram", "777", "hi"))
check("8. a linked channel runs its chat on the same pick", seen[-1] == ("lan-v0", "groq", "g-two", "xhigh"), seen[-1])
access.channel_allowed, main.channel_links.session_of = real_ch, real_of
check("8. a turn of the owner in someone's chat stamps no model on it", "if _stamp and store.session_user(conv_sid) == "
      "identity.OWNER_ID:" in (Path(SERVER) / "main.py").read_text(encoding="utf-8"))
main._member_answer, main._member_send = real_answer, real_send

# ---- the pure part ----
base = {"main_model": {"provider": "a", "model": "a1"}, "ai": {"order": ["a", "b"], "cards": {"b": {"reasoning": "low"}}}}
got = member_models.for_chat(base, {"provider": "c", "model": "c1"}, "", lambda: "a")
check("9. the pick leads, the person's cards keep their order and models", member_models.order(got) == ["c", "a", "b"]
      and member_models.choice(got, "a")["model"] == "a1" and member_models.choice(got, "c") == {"model": "c1", "reasoning": ""}, got)
check("9. an effort alone goes on the lead card", member_models.choice(member_models.for_chat(base, {}, "ultra", lambda: "a"), "a")
      == {"model": "a1", "reasoning": "ultra"})
check("9. nothing picked: the same choices, and the stored ones never change", member_models.for_chat(base, {}, "", lambda: "a") == base
      and base["ai"]["cards"] == {"b": {"reasoning": "low"}} and base["main_model"]["provider"] == "a")

print()
if _fails:
    print("FAIL:", len(_fails), _fails)
    raise SystemExit(1)
print("OK test_member_chat_pick")
