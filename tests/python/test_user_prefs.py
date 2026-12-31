"""Each account keeps its own menu order, voice, default brain and main model (user_prefs.py, 2026-12-15).

    python tests/run.py user_prefs      (no network)

Contract:
1. The store: one entry per account id, shape checked (menu item ids, an Edge voice and rate, a brain name, a
   provider and model), null clears a key, the owner has no entry, removing the account forgets its entry.
2. GET/POST /me/prefs are member routes. An account reads and changes only its own choices. A brain must be one it
   may open, a model one an account may run on here (a known engine with a confined path, an API engine with a key,
   a card signed in on this install) AND one the owner granted (access.model_allowed asks the provider
   {"kind": "model", "provider", "model"}): a turn on it spends the owner's key or plan.
   The owner is pointed to Settings and Models: the owner's choices stay install-wide.
3. A NEW chat of the account on the default ("brain") opens on its own default brain while it may still open it,
   else the install's; an existing chat keeps its brain. The turn runs on the account's own main model while that
   model can run here and is still granted, else on the install's. Both are checked again on every turn.
4. A voice note made during the account's turn uses its own voice and rate; the owner's turn uses Settings.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-user-prefs-"))
_STATE = _TMP / "state"
_BRAINS = _TMP / "brains"
for d in (_STATE, _BRAINS / "Work", _BRAINS / "Secret"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import turn_context         # noqa: E402
import user_prefs as up     # noqa: E402
import voice_note           # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
cfg.setdefault("model", {})["openrouter_key"] = "or-key"
cfg["voice"] = {"edge_voice": "vi-VN-HoaiMyNeural", "rate": "+5%"}
c.write_settings(cfg)
accounts.create("lan", "Lan")
accounts.create("minh", "Minh")
GRANT = {"lan": {"Work"}, "minh": set()}
MODEL_GRANT = {"lan": {"openrouter", "groq", "grok-cli"}, "minh": set()}
MODEL_ASKED = []


def provider(q):
    if q.get("kind") == "brain":
        return q.get("brain") in GRANT.get(q.get("user_id"), set())
    if q.get("kind") == "model":
        MODEL_ASKED.append(q)
        return q.get("provider") in MODEL_GRANT.get(q.get("user_id"), set())
    return q.get("kind") in ("route", "socket")


access.set_provider(provider, "test-user-prefs")

# ---- 1. the store ----
check("1. an account starts with no choices", up.get("lan") == {})
saved = up.update("lan", {"menu_order": ["chat", "tasks", "chat"], "voice": {"edge_voice": "en-US-AriaNeural",
                                                                            "rate": "-10%"}})
check("1. menu order kept once per item, in order", saved.get("menu_order") == ["chat", "tasks"], saved)
check("1. voice kept", saved.get("voice") == {"edge_voice": "en-US-AriaNeural", "rate": "-10%"}, saved)
check("1. one account's choices are not another's", up.get("minh") == {})
# D7 screen (2026-12-17): the menu holds plugin items ("ext:<slug>") too, and Back to the default order sends null.
check("1. a plugin's menu item can be ordered", up.clean({"menu_order": ["workspace", "ext:team-demo"]})["menu_order"]
      == ["workspace", "ext:team-demo"])
up.update("minh", {"menu_order": ["files", "home"]})
long_ext = "ext:" + "a" * 64
check("1. a plugin item with the longest slug can be ordered", up.clean({"menu_order": ["chat", long_ext]})["menu_order"]
      == ["chat", long_ext])
check("1. null clears the menu order", "menu_order" not in up.update("minh", {"menu_order": None}))
for label, bad in (("an unknown key", {"theme": "dark"}), ("a bad menu id", {"menu_order": ["../x"]}),
                   ("too many menu items", {"menu_order": [f"i{n}" for n in range(up.MENU_MAX + 1)]}),
                   ("a bad voice", {"voice": {"edge_voice": "<script>"}}), ("a bad rate", {"voice": {"rate": "fast"}}),
                   ("an extra voice key", {"voice": {"pitch": "+1Hz"}}),
                   ("a bad provider", {"main_model": {"provider": "../x", "model": ""}}),
                   ("a model starting with a dash", {"main_model": {"provider": "openrouter", "model": "-x"}}),
                   ("a model with a newline", {"main_model": {"provider": "openrouter", "model": "a\nb"}}),
                   ("a model too long", {"main_model": {"provider": "openrouter", "model": "m" * 121}}),
                   ("not an object", ["menu_order"])):
    try:
        up.clean(bad)
        check(f"1. {label} is refused", False)
    except up.PrefsError:
        check(f"1. {label} is refused", True)
check("1. a usual model id is kept", up.clean({"main_model": {"provider": "openrouter", "model": "openai/gpt-4o:free"}})
      == {"main_model": {"provider": "openrouter", "model": "openai/gpt-4o:free"}})
check("1. null clears a key", "voice" not in up.update("lan", {"voice": None}))
_good = up.path().read_bytes()
up.path().write_bytes(b"{not json")
try:
    up.update("minh", {"menu_order": ["chat"]})
    check("1. a store that cannot be read is not overwritten", False)
except up.PrefsError:
    check("1. a store that cannot be read is not overwritten", up.path().read_bytes() == b"{not json")
check("1. and reads as no choices", up.get("lan") == {})
up.path().write_bytes(_good)
try:
    up.update(identity.OWNER_ID, {"menu_order": ["chat"]})
    check("1. the owner has no entry", False)
except up.PrefsError:
    check("1. the owner has no entry", True)
check("1. the owner reads nothing from the store", up.get(identity.OWNER_ID) == {})
accounts.create("tam", "Tam")
up.update("tam", {"menu_order": ["chat"]})
accounts.remove("tam")
check("1. removing the account forgets its choices", up.get("tam") == {}, json.loads(up.path().read_text()))
accounts.create("tam", "Tam")
check("1. a new account with the same id starts clean", up.get("tam") == {})

# ---- 2. the routes ----
check("2. GET /me/prefs is a member route", access.route_class("GET", "/me/prefs") == access.MEMBER)
check("2. POST /me/prefs is a member route", access.route_class("POST", "/me/prefs") == access.MEMBER)
_LOCAL = {"host": "localhost"}


def client(user):
    return TestClient(main.app, cookies={"javis_session": c.new_session("", "", user=user)}, headers=_LOCAL)


lan, minh, owner = client("lan"), client("minh"), client("")
r = lan.get("/me/prefs")
check("2. an account reads its own choices", r.status_code == 200 and r.json()["prefs"].get("menu_order") ==
      ["chat", "tasks"], r.text)
check("2. and not another's", minh.get("/me/prefs").json().get("prefs") == {})
r = owner.post("/me/prefs", content=json.dumps({"menu_order": ["chat"]}))
check("2. the owner is pointed to Settings", r.status_code == 400, r.text)
check("2. the owner reads no account choices", owner.get("/me/prefs").json() == {"owner": True, "prefs": {}})
r = lan.post("/me/prefs", content=json.dumps({"default_brain": str(_BRAINS / "Work")}))
check("2. a brain the account may open is saved", r.status_code == 200 and r.json()["prefs"].get("default_brain")
      == str(_BRAINS / "Work"), r.text)
r = lan.post("/me/prefs", content=json.dumps({"default_brain": str(_BRAINS / "Secret")}))
check("2. a brain it may not open is refused", r.status_code == 400, r.text)
check("2. and the old choice stays", up.get("lan").get("default_brain") == str(_BRAINS / "Work"))
r = lan.post("/me/prefs", content=json.dumps({"default_brain": str(_TMP / "elsewhere")}))
check("2. a folder outside the brain list is refused", r.status_code == 400, r.text)
MODEL_ASKED.clear()
r = lan.post("/me/prefs", content=json.dumps({"main_model": {"provider": "openrouter", "model": "x/y"}}))
check("2. a granted API engine with a key is saved", r.status_code == 200, r.text)
check("2. the provider is asked about that engine and model", any(
    q.get("user_id") == "lan" and q.get("need") == "member" and q.get("provider") == "openrouter"
    and q.get("model") == "x/y" for q in MODEL_ASKED), MODEL_ASKED)
MODEL_GRANT["lan"].discard("openrouter")
r = lan.post("/me/prefs", content=json.dumps({"main_model": {"provider": "openrouter", "model": "o1-pro"}}))
check("2. an engine the owner did not grant is refused (it spends the owner's key)", r.status_code == 400, r.text)
check("2. and the old choice stays", up.get("lan").get("main_model") == {"provider": "openrouter", "model": "x/y"})
MODEL_GRANT["lan"].add("openrouter")
r = lan.post("/me/prefs", content=json.dumps({"main_model": {"provider": "groq", "model": ""}}))
check("2. an API engine with no key is refused", r.status_code == 400, r.text)
_real_connected = main._routing_connected_ids
check("2. (this install has no grok binary)", "grok-cli" not in _real_connected(c.read_settings()))
r = lan.post("/me/prefs", content=json.dumps({"main_model": {"provider": "grok-cli", "model": ""}}))
check("2. a plan engine not signed in on this install is refused", r.status_code == 400, r.text)
main._routing_connected_ids = lambda cfg: _real_connected(cfg) + ["grok-cli"]
main.member_chat.ENGINES = main.member_chat.ENGINES - {"grok-cli"}
r = lan.post("/me/prefs", content=json.dumps({"main_model": {"provider": "grok-cli", "model": ""}}))
check("2. an engine with no confined path is refused", r.status_code == 400, r.text)
main.member_chat.ENGINES = main.member_chat.ENGINES | {"grok-cli"}
r = lan.post("/me/prefs", content=json.dumps({"main_model": {"provider": "grok-cli", "model": ""}}))
check("2. a granted, signed-in plan engine with a confined path is saved (2026-12-14)", r.status_code == 200, r.text)
main._routing_connected_ids = _real_connected
check("3. a plan card signed out later falls back to the install's model",
      main._member_model_cfg("lan", c.read_settings()).get("main") == c.read_settings()["model"].get("main"))
r = lan.post("/me/prefs", content=json.dumps({"main_model": {"provider": "openrouter", "model": "x/y"}}))
r = lan.post("/me/prefs", content=json.dumps({"main_model": {"provider": "nope", "model": ""}}))
check("2. an unknown engine is refused", r.status_code == 400, r.text)
r = lan.post("/me/prefs", content=b"{" + b" " * (20 * 1024) + b"}")
check("2. an oversized body is refused", r.status_code == 400, r.text)
r = lan.post("/me/prefs", content=b"not json")
check("2. a body that is not JSON is refused", r.status_code == 400, r.text)
check("2. no session, no access", TestClient(main.app, headers=_LOCAL).get("/me/prefs").status_code in (401, 403))

# ---- 3. the account's turn ----
check("3. the account's default brain while it may open it", main._member_default_brain("lan") == str(_BRAINS /
                                                                                                    "Work"))
GRANT["lan"] = set()
check("3. a grant taken back falls back to the install's default", main._member_default_brain("lan") == "brain")
GRANT["lan"] = {"Work"}
check("3. no choice: the install's default", main._member_default_brain("minh") == "brain")
mcfg = c.read_settings().get("model", {})
picked = main._member_model_cfg("lan", c.read_settings())
check("3. the turn runs on the account's own model", picked.get("main") == {"provider": "openrouter",
                                                                             "model": "x/y"}, picked.get("main"))
check("3. the install's settings are not changed", c.read_settings()["model"].get("main") == mcfg.get("main"))
check("3. no choice: the install's model", main._member_model_cfg("minh", c.read_settings()) == mcfg)
c.update_settings({"model": {"openrouter_key": ""}})
check("3. a key removed later falls back to the install's model",
      main._member_model_cfg("lan", c.read_settings()).get("main") == mcfg.get("main"))
c.update_settings({"model": {"openrouter_key": "or-key"}})
MODEL_GRANT["lan"].discard("openrouter")
check("3. a grant taken back later falls back to the install's model",
      main._member_model_cfg("lan", c.read_settings()).get("main") == mcfg.get("main"))
MODEL_GRANT["lan"].add("openrouter")

# Through the real message path: a new chat on "brain" opens on the account's default and its model.
STARTED = []


async def fake_turn(principal, conv_sid, text, root, user_mid, tag, prov, api_key, api_model, mcfg, route=None):
    STARTED.append({"sid": conv_sid, "root": root, "prov": prov, "model": api_model})


main._member_turn = fake_turn
REPLIES = []


async def reply(obj):
    REPLIES.append(obj)


async def send(msg):
    await main._member_message(identity.user("lan", "session"), msg, reply)
    await asyncio.sleep(0.05)


asyncio.run(send({"message": "chào", "session_id": "lan-p-1", "client_msg_id": "p1", "brain": "brain"}))
run = STARTED[-1] if STARTED else {}
check("3. a new chat on the default opens on the account's brain", run.get("root") == str(_BRAINS / "Work"), REPLIES)
check("3. and runs on the account's model", run.get("prov") == "openrouter" and run.get("model") == "x/y", run)
store = main.get_store()
check("3. the chat remembers that brain", main._brain_root(store.get_session("lan-p-1")["brain"]) ==
      str(_BRAINS / "Work"), store.get_session("lan-p-1"))
up.update("lan", {"default_brain": None})
GRANT["lan"] = {"Work", "Secret"}
up.update("lan", {"default_brain": str(_BRAINS / "Secret")})
asyncio.run(send({"message": "nữa", "session_id": "lan-p-1", "client_msg_id": "p2", "brain": "brain"}))
check("3. an existing chat keeps its brain when the default changes",
      STARTED[-1].get("root") == str(_BRAINS / "Work"), STARTED[-1])
GRANT["lan"] = {"Work"}

# ---- 4. voice notes ----
def as_turn(user, fn):
    p = identity.owner("session") if user == identity.OWNER_ID else identity.user(user, "session")
    tok = turn_context.bind(identity.stamp_turn(turn_context.make("dashboard", session_id="s", chat_id="s"), p))
    try:
        return fn()
    finally:
        turn_context.reset(tok)


up.update("lan", {"voice": {"edge_voice": "en-US-AriaNeural", "rate": "-10%"}})
check("4. the account's turn speaks with its own voice",
      as_turn("lan", voice_note._chosen_edge_voice) == "en-US-AriaNeural")
check("4. and its own rate", as_turn("lan", voice_note.chosen_rate) == "-10%")
check("4. an account with no choice uses Settings", as_turn("minh", voice_note._chosen_edge_voice) ==
      "vi-VN-HoaiMyNeural")
check("4. the owner's turn uses Settings", as_turn(identity.OWNER_ID, voice_note._chosen_edge_voice) ==
      "vi-VN-HoaiMyNeural" and as_turn(identity.OWNER_ID, voice_note.chosen_rate) == "+5%")

print()
if _fails:
    print(f"FAIL: {len(_fails)}")
    raise SystemExit(1)
print("All checks passed")
