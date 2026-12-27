"""The Models page of an account that is not the owner (2026-12-27, member_models.py, GET and POST /me/models).

    python tests/run.py member_models      (no network, no vendor sign-in)

Contract:
1. Only while a plugin runs AI accounts for staff: without one the page is off and nothing can be saved. The owner is
   sent to the owner's page.
2. The page lists the cards the person's turns can run on, in the order they do: a card with an AI account they may use,
   and the card the install runs first. Never a name, plan, quota or token of an account that is not theirs.
3. The usage order, the model and effort of each card, the background card and the account order are each person's own:
   the owner's settings and other people's pages do not move, and the turn runs on what the page says.
4. Nothing a page saves grants anything: a card or model the person may not pick is refused, and a grant taken back
   later falls back to the install's choice on the next turn.
5. Background work: on an account shared with the person before one they signed in themselves, on the card they chose
   for it, and only offered when their role runs background work.
6. The choices keep their shape on disk; POST /me/prefs does not take them.
"""
from _paths import ROOT, SERVER  # noqa: F401
import json
import os
import tempfile
import time
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-member-models-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import config as cfgmod   # noqa: E402

OWNER_NAME, OWNER_PW = "admin", "matkhau-chu-1"
_s = cfgmod.read_settings()
_s["auth"] = {"username": OWNER_NAME, **dict(zip(("password_hash", "salt"), cfgmod.hash_password(OWNER_PW)))}
cfgmod.write_settings(_s)

import access             # noqa: E402
import accounts           # noqa: E402
import ai_accounts        # noqa: E402
import main               # noqa: E402
import member_models      # noqa: E402
import model_routing      # noqa: E402
import plan_accounts      # noqa: E402
import user_prefs         # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- the install: Claude Code first (signed out here), three OpenRouter keys, one Groq key, an extra ChatGPT account ----
SECRET = "Gmail rieng cua chu"
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    m = cfg["model"]
    m["main"] = {"provider": "openrouter", "model": "owner/big"}
    m["order"] = ["openrouter", "groq", "openai-oauth"]
    m["profiles"] = {"openrouter": {"model": "owner/big", "reasoning": "high"},
                     "groq": {"model": "g-owner", "reasoning": ""}}
    model_routing.save_accounts(m, "openrouter", [
        {"id": "acc_shared01", "label": SECRET, "enabled": True, "key": "sk-or-v1-shared000001"},
        {"id": "acc_lan00001", "label": "Key của Lan", "enabled": True, "key": "sk-or-v1-lan000000001"},
        {"id": "acc_private1", "label": "Riêng của chủ", "enabled": True, "key": "sk-or-v1-private00001"}],
        "openrouter_key")
    model_routing.save_accounts(m, "groq", [
        {"id": "acc_groq0001", "label": "Groq chủ", "enabled": True, "key": "gsk_owner0000001"}], "groq_api_key")
    ai_accounts.put(m, "openrouter", "acc_lan00001", "lan")
    m["catalog"] = {"openrouter": ["owner/big", "a/one", "b/two"], "groq": ["g-owner", "g-two"]}
    cfgmod.write_settings(cfg)

for uid, name in (("lan", "Lan"), ("hung", "Hùng")):
    accounts.create(uid, name)
    accounts.set_password(uid, f"matkhau-{uid}-1")

MODELS = {"lan": {"openrouter", "groq"}, "hung": set()}           # cards whose every model is granted
ONLY = {}                                                         # {uid: {(card, model)}}: single models
SHARED = {"openrouter|acc_shared01": {"lan", "hung"}, "groq|acc_groq0001": {"lan"}}
BACKGROUND = {"lan": "loop"}


def provider(q):
    uid, kind = q.get("user_id"), q.get("kind")
    if kind == "ai_account":
        if q.get("action") == "add":
            return True
        return q.get("holder") == uid or uid in SHARED.get(f"{q.get('provider')}|{q.get('account')}", ())
    if kind == "model":
        return q.get("provider") in MODELS.get(uid, ()) or (q.get("provider"), q.get("model")) in ONLY.get(uid, ())
    if kind == "background":
        return BACKGROUND.get(uid) in {"reminder": ("reminder", "loop"), "loop": ("loop",)}[q.get("level")]
    return kind in ("route", "socket")


access.set_provider(provider, name="fake", kinds=("ai_account", "background"))


def login(name, pw):
    c = TestClient(main.app)
    assert c.post("/auth/login", data={"username": name, "password": pw}).json().get("ok")
    return c


owner_c, lan, hung = login(OWNER_NAME, OWNER_PW), login("lan", "matkhau-lan-1"), login("hung", "matkhau-hung-1")


def owner_choices():
    now = cfgmod.read_settings()["model"]
    return {k: json.dumps(now.get(k), sort_keys=True) for k in ("main", "order", "profiles", "reasoning", "auxiliary",
                                                                "accounts", "catalog")}


install = owner_choices()


def page(c=lan):
    return c.get("/me/models").json()


def ids(d):
    return [x["id"] for x in d["cards"]]


def card(d, prov):
    return next((x for x in d["cards"] if x["id"] == prov), {})


def runs(uid, **kw):
    """(card, model) a turn of this person runs on now, from the same function the chat asks."""
    cfg_, prov, _kind, _key, model, why = main._member_engine(uid, cfgmod.read_settings(), **kw)
    return prov, model_routing.profile(cfg_, prov)["model"], why


# ---- 1. off without a plugin ----
check("1. no plugin for staff accounts: the page is off", page() == {"ok": True, "on": False, "cards": [], "more": []})
check("1. ... and saves nothing", lan.post("/me/models", json={"order": ["groq"]}).status_code == 403
      and user_prefs.get("lan") == {})
ai_accounts.set_hooks("fake", lambda *a: None, lambda *a: None)
check("1. the owner is sent to the owner's page", owner_c.get("/me/models").status_code == 400
      and owner_c.post("/me/models", json={"order": ["groq"]}).status_code == 400)
check("1. nobody without a sign-in", TestClient(main.app).get("/me/models").status_code in (401, 403))

# ---- 2. the page ----
d = page()
check("2. the cards the person can run, in the install's order", d["on"] is True and ids(d) == ["openrouter", "groq"], ids(d))
check("2. the card the chat runs on, and the install's first card", d["chat"] == "openrouter" and d["first"] == "openrouter")
c = card(d, "openrouter")
check("2. what the card runs is the owner's until they pick", (c["model"], c["reasoning"], c["follow"], c["granted"],
                                                               c["ready"]) == ("owner/big", "high", True, True, True), c)
check("2. only accounts they may use, own ones named", [(a["id"], a["mine"], a.get("label")) for a in c["accounts"]]
      == [("acc_shared01", False, None), ("acc_lan00001", True, "Key của Lan")], c["accounts"])
check("2. the account the chat takes now", [a["chat"] for a in c["accounts"]] == [True, False])
text = lan.get("/me/models").text
check("2. never a name or key that is not theirs", SECRET not in text and "sk-or" not in text and "gsk_" not in text
      and "acc_private1" not in text and "Groq chủ" not in text)
h = page(hung)
check("2. a person with no model grant sees the install's card, locked", ids(h) == ["openrouter"]
      and card(h, "openrouter")["granted"] is False and card(h, "openrouter")["model"] == "owner/big", h)
SHARED["groq|acc_groq0001"].add("hung")
h = page(hung)
check("2. a shared card whose models are not theirs is listed and cannot be moved", ids(h) == ["openrouter", "groq"]
      and card(h, "groq")["move"] is False and card(h, "groq")["granted"] is False, h)
check("2. ... and is not what their chat falls to by choice",
      hung.post("/me/models", json={"order": ["groq", "openrouter"]}).status_code == 400)
SHARED["groq|acc_groq0001"].discard("hung")
check("2. the model list holds what they may pick", lan.get("/me/models", params={"provider": "groq"}).json()["models"]
      == ["g-owner", "g-two"] and hung.get("/me/models", params={"provider": "groq"}).json()["models"] == [])
ONLY["hung"] = {("openrouter", "b/two")}
check("2. one granted model: only that one in the list",
      hung.get("/me/models", params={"provider": "openrouter"}).json()["models"] == ["b/two"])

# ---- 3. each person's own choices ----
d = lan.post("/me/models", json={"order": ["groq", "openrouter"]}).json()
check("3. the new order is the page's and the chat's", ids(d) == ["groq", "openrouter"] and d["chat"] == "groq", ids(d))
check("3. ... and the turn's", runs("lan") == ("groq", "g-owner", ""), runs("lan"))
check("3. the other person's page did not move", ids(page(hung)) == ["openrouter"] and runs("hung")[0] == "openrouter")
check("3. the owner's settings did not move", owner_choices() == install)
d = lan.post("/me/models", json={"card": {"provider": "openrouter", "model": "a/one", "reasoning": "low"}}).json()
check("3. a model and effort on a card below the first", (card(d, "openrouter")["model"], card(d, "openrouter")["reasoning"],
                                                         card(d, "openrouter")["follow"]) == ("a/one", "low", False), d)
check("3. ... the first card still leads", runs("lan")[:2] == ("groq", "g-owner"))
d = lan.post("/me/models", json={"order": ["openrouter", "groq"]}).json()
check("3. moved up, it keeps the model they picked", runs("lan")[:2] == ("openrouter", "a/one"), runs("lan"))
got = main._member_model_cfg("lan", cfgmod.read_settings())
check("3. ... and the effort", main._chat_reasoning(got, "openrouter") == "low", got.get("reasoning"))
lan.post("/me/models", json={"card": {"provider": "openrouter", "model": "b/two"}})
check("3. a new model on the first card", runs("lan")[:2] == ("openrouter", "b/two"))
lan.post("/me/models", json={"order": ["groq", "openrouter"]})
lan.post("/me/models", json={"order": ["openrouter", "groq"]})
check("3. two moves later the model is still theirs", runs("lan")[:2] == ("openrouter", "b/two"), runs("lan"))
lan.post("/me/models", json={"card": {"provider": "openrouter", "model": "", "reasoning": ""}})
check("3. giving the model back follows the owner again", runs("lan")[:2] == ("openrouter", "owner/big"))
d = lan.post("/me/models", json={"accounts": {"provider": "openrouter", "order": ["acc_lan00001", "acc_shared01"]}}).json()
check("3. their own account goes first", [a["id"] for a in card(d, "openrouter")["accounts"]]
      == ["acc_lan00001", "acc_shared01"] and card(d, "openrouter")["accounts"][0]["chat"] is True, d)
with ai_accounts.acting_as("lan"):
    first = model_routing.usable_accounts(cfgmod.read_settings()["model"], "openrouter", "openrouter_key")
check("3. ... in the rotation too", [a["id"] for a in first] == ["acc_lan00001", "acc_shared01"], first)
with ai_accounts.acting_as("hung"):
    other = model_routing.usable_accounts(cfgmod.read_settings()["model"], "openrouter", "openrouter_key")
check("3. ... not in someone else's", [a["id"] for a in other] == ["acc_shared01"])
check("3. an account order grants nothing", lan.post("/me/models", json={"accounts": {
    "provider": "openrouter", "order": ["acc_private1", "acc_lan00001"]}}).status_code == 200 and "acc_private1" not in
    [a["id"] for a in card(page(), "openrouter")["accounts"]])

# ---- 4. refused, and taken back ----
for label, body in (("a card they may not use", {"order": ["openai", "openrouter"]}),
                    ("an unknown card", {"order": ["nope"]}), ("nothing", {}), ("an empty order", {"order": []}),
                    ("a model of a card that is not theirs", {"card": {"provider": "openai", "model": "gpt-9"}}),
                    ("a bad effort", {"card": {"provider": "openrouter", "reasoning": "turbo"}}),
                    ("a model with a bad shape", {"card": {"provider": "openrouter", "model": "-rf"}}),
                    ("a background card that is not theirs", {"background": "openai"}),
                    ("accounts of an unknown card", {"accounts": {"provider": "nope", "order": []}}),
                    ("accounts that are not a list", {"accounts": {"provider": "groq", "order": "x"}})):
    before = user_prefs.get("lan")
    r = lan.post("/me/models", json=body)
    check(f"4. refused: {label}", r.status_code == 400 and user_prefs.get("lan") == before, r.text)
check("4. all of that later, the owner's settings are the same", owner_choices() == install)
check("4. a person held to the owner's model cannot change it",
      hung.post("/me/models", json={"card": {"provider": "openrouter", "model": "a/one"}}).status_code == 400)
check("4. ... but may pick the one granted to them", hung.post("/me/models", json={
    "card": {"provider": "openrouter", "model": "b/two"}}).status_code == 200 and runs("hung")[:2] == ("openrouter", "b/two"),
      runs("hung"))
ONLY["hung"] = set()
check("4. taken back: the owner's model on the next turn", runs("hung")[:2] == ("openrouter", "owner/big"))
lan.post("/me/models", json={"order": ["groq", "openrouter"]})
MODELS["lan"].discard("groq")
check("4. a card taken back: the install's first card again", runs("lan")[0] == "openrouter", runs("lan"))
check("4. ... and it cannot lead any more", card(page(), "groq").get("move") is False)
MODELS["lan"].add("groq")
SHARED["groq|acc_groq0001"].discard("lan")
check("4. its only account taken back: the next card they can run", runs("lan")[0] == "openrouter" and ids(page())
      == ["openrouter"], (runs("lan"), ids(page())))
SHARED["groq|acc_groq0001"].add("lan")

# ---- 5. background work ----
lan.post("/me/models", json={"order": ["openrouter", "groq"]})
d = page()
rows = card(d, "openrouter")["accounts"]
check("5. background is offered, automatic on the person's first card", d["background"] == {
    "may": True, "card": "openrouter", "picked": ""}, d["background"])
check("5. it runs on the shared account although their own goes first in chat",
      [(a["id"], a["chat"], a["bg"]) for a in rows] == [("acc_lan00001", True, False), ("acc_shared01", False, True)], rows)
d = lan.post("/me/models", json={"background": "groq"}).json()
check("5. a card of their choice", d["background"] == {"may": True, "card": "groq", "picked": "groq"}
      and runs("lan", background=True)[0] == "groq" and runs("lan")[0] == "openrouter", d["background"])
SHARED["groq|acc_groq0001"].discard("lan")
check("5. that card can no longer run: back to automatic", runs("lan", background=True)[0] == "openrouter")
SHARED["groq|acc_groq0001"].add("lan")
lan.post("/me/models", json={"background": ""})
check("5. switched off: automatic", page()["background"]["picked"] == "" and runs("lan", background=True)[0] == "openrouter")
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    cfg["model"]["auxiliary"] = {"provider": "groq", "model": "g-owner"}
    cfgmod.write_settings(cfg)
check("5. the owner's background model stays when their order still starts with the owner's first card",
      runs("lan", background=True)[0] == "groq", runs("lan", background=True))
lan.post("/me/models", json={"card": {"provider": "openrouter", "model": "b/two"}})
check("5. ... a main model of their own takes it along", runs("lan", background=True)[:2] == ("openrouter", "b/two"),
      runs("lan", background=True))
took, MODELS["lan"] = MODELS["lan"], set(MODELS["lan"]) - {"openrouter"}
check("5. ... and once that model is taken back, the owner's background model again", runs("lan", background=True)[0]
      == "groq", runs("lan", background=True))
MODELS["lan"] = took
lan.post("/me/models", json={"card": {"provider": "openrouter", "model": ""}})
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    cfg["model"]["auxiliary"] = json.loads(install["auxiliary"])
    cfgmod.write_settings(cfg)
check("5. a role with no background work is not offered it", page(hung)["background"] == {"may": False, "card": "",
                                                                                         "picked": ""})
check("5. ... and cannot choose it", hung.post("/me/models", json={"background": "openrouter"}).status_code == 400)

# ---- 6. an own plan account on a card the owner never signed in ----
ACC = "acc_lanclaude"
main._routing_connected_ids_real = main._routing_connected_ids
main._routing_connected_ids = lambda s: ["openrouter", "groq"]
main._plan_cli_found = lambda prov: prov in ("anthropic-cli", "openai-oauth")
MODELS["lan"].add("anthropic-cli")
check("6. plan cards to sign in to", [x["id"] for x in page()["more"]] == ["anthropic-cli", "openai-oauth"], page()["more"])
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    ai_accounts.put(cfg["model"], "anthropic-cli", ACC, "lan")
    plan_accounts.add(cfg["model"], "anthropic-cli", ACC, "Gmail của Lan")
    cfgmod.write_settings(cfg)
plan_accounts.save_claude_token(plan_accounts.home("anthropic-cli", ACC), "sk-ant-oat01-" + "x" * 90)
d = page()
c = card(d, "anthropic-cli")
check("6. the card is there with their account only", [(a["id"], a["mine"], a["label"]) for a in c.get("accounts", [])]
      == [(ACC, True, "Gmail của Lan")] and c["move"] is True, c)
check("6. its token's end is told, never the token", c["accounts"][0]["token_days"] > 300
      and "sk-ant" not in lan.get("/me/models").text)
check("6. it may lead their order", lan.post("/me/models", json={"order": ["anthropic-cli", "openrouter"]}).status_code
      == 200 and runs("lan")[0] == "anthropic-cli", runs("lan"))
check("6. nobody else sees it", "anthropic-cli" not in ids(page(hung)))
MODELS["hung"].add("anthropic-cli")
check("6. nor may they run on it", runs("hung")[0] != "anthropic-cli"
      and "anthropic-cli" not in main._member_connected_ids("hung", cfgmod.read_settings()))
SHARED["anthropic-cli|" + ACC] = {"hung"}
c = card(page(hung), "anthropic-cli")
check("6. shared with a person: a fallback of theirs too, though the owner's first account is signed out",
      [(a["id"], a["mine"]) for a in c.get("accounts", [])] == [(ACC, False)] and c["move"] is True
      and "label" not in c["accounts"][0] and hung.post("/me/models", json={"order": ["anthropic-cli"]}).status_code == 200
      and runs("hung")[0] == "anthropic-cli", (c, runs("hung")))
SHARED.pop("anthropic-cli|" + ACC)
check("6. and gone with the share", "anthropic-cli" not in ids(page(hung)) and runs("hung")[0] != "anthropic-cli",
      runs("hung"))
MODELS["hung"].discard("anthropic-cli")
# Account 1 of ChatGPT is signed out, shared with Lan all the same, and Lan signed in one of their own.
GPT, MINE = "openai-oauth", "acc_langpt01"
MODELS["lan"].add(GPT)
SHARED[GPT + "|main"] = {"lan"}
check("6. account 1 signed out: no card on it alone", GPT not in ids(page()))
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    ai_accounts.put(cfg["model"], GPT, MINE, "lan")
    plan_accounts.add(cfg["model"], GPT, MINE, "ChatGPT của Lan")
    cfgmod.write_settings(cfg)
(plan_accounts.home(GPT, MINE) / "auth.json").write_text(json.dumps({"tokens": {"access_token": "x.y.z"}}), encoding="utf-8")
lan.post("/me/models", json={"order": [GPT, "openrouter"]})
c = card(page(), GPT)
with ai_accounts.acting_as("lan"):
    now = plan_accounts.current(cfgmod.read_settings()["model"], GPT)
check("6. account 1 signed out: the turn takes their own, and account 1 is not listed", now == MINE
      and [(a["id"], a["chat"]) for a in c["accounts"]] == [(MINE, True)] and runs("lan")[0] == GPT, (now, c, runs("lan")))
main._routing_connected_ids = lambda s: ["openrouter", "groq", GPT]
check("6. account 1 signed in again: both, as the card orders them",
      [a["id"] for a in card(page(), GPT)["accounts"]] == ["main", MINE], card(page(), GPT))
# The owner's own mark on a card says nothing about an account of someone else.
main._PIN_LIMITED[GPT] = time.time() + 9000
SHARED.pop(GPT + "|main")
(plan_accounts.home(GPT, MINE) / "auth.json").unlink()
c = card(page(), GPT)
check("6. out of quota on the owner's account: not told on a card whose only account is signed out",
      c["until"] == 0 and c["ready"] is False and [(a["state"], a["until"]) for a in c["accounts"]] == [("out", 0)], c)
main._PIN_LIMITED.pop(GPT)
MODELS["lan"].discard(GPT)
lan.post("/me/models", json={"order": ["openrouter", "groq"]})
main._routing_connected_ids = main._routing_connected_ids_real

# ---- 6b. a card that cannot run says so, and a long catalog asks the provider's place once ----
paused, main.plan_ban.paused = main.plan_ban.paused, lambda prov: prov == "groq"
plain, main._route_ready = main._route_ready, lambda m, p: p != "groq" and plain(m, p)
c = card(page(), "groq")
check("6b. a card that cannot run: no account of it reads ready", c["ready"] is False
      and [a["state"] for a in c["accounts"]] == ["down"], c)
main.plan_ban.paused, main._route_ready = paused, plain
looked, whole = [0], access._current_provider


def counted():
    looked[0] += 1
    return whole()


access._current_provider = counted
many = [f"m/{i}" for i in range(400)]
check("6b. a list of models: the ones granted, one look-up of the provider",
      list(access.models_allowed("lan", "groq", many)) == many and looked[0] == 1
      and list(access.models_allowed("hung", "groq", many)) == [], looked)
ONLY["hung"] = {("groq", "m/7")}
check("6b. ... and each is asked by itself", list(access.models_allowed("hung", "groq", many)) == ["m/7"])
ONLY["hung"] = set()
access._current_provider = whole

# ---- 7. the shape on disk ----
for label, bad in (("an unknown part", {"theme": 1}), ("a bad card", {"order": ["../x"]}), ("not an object", ["x"]),
                   ("a bad effort", {"cards": {"groq": {"reasoning": "x"}}}),
                   ("an extra field on a card", {"cards": {"groq": {"key": "x"}}}),
                   ("a bad account id", {"accounts": {"groq": ["a b"]}}), ("a bad background", {"background": "X Y"})):
    try:
        user_prefs.clean({"ai": bad})
        check(f"7. refused: {label}", False)
    except user_prefs.PrefsError:
        check(f"7. refused: {label}", True)
check("7. empty parts are not kept", user_prefs.clean({"ai": {"order": [], "cards": {"groq": {"model": ""}}}}) == {"ai": None})
check("7. POST /me/prefs does not take them", lan.post("/me/prefs", json={"ai": {"order": ["groq"]}}).status_code == 400)
check("7. main_model set through /me/prefs is the first card", member_models.order({"main_model": {"provider": "groq"},
      "ai": {"order": ["openrouter", "groq"]}}) == ["groq", "openrouter"])

print()
if _fails:
    print("FAIL:", len(_fails), _fails)
    raise SystemExit(1)
print("OK test_member_models")
