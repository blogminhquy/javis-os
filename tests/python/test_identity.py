"""Every request and every dashboard turn names the account it belongs to.

    python tests/run.py identity      (no network)

Javis has one account, the owner. `server/identity.py` gives requests and dashboard turns a principal so later
code can ask who is acting instead of assuming the owner. This change must not alter what a single-user install
does; it only makes the answer available.

Contract:
1. An unknown caller is nobody, never the owner: a request without a principal, a bad user id, a turn that was
   stamped with nobody.
2. A session or an API token made without a user is the owner's, and nothing new is written to disk for it. One
   made for another account keeps that account's id, across the device record and across a reload.
3. The auth guard puts the principal on the request: the session's account for a cookie, the token's account for
   a bearer token, nobody for a caller that was let through a public path without signing in.
4. An install with no sign-in treats a local request as the owner.
5. The chat socket: a real connection carries the principal of its session; a socket the server opens itself is
   the owner through the system; a connection bound as nobody does not become the owner.
6. `turn_context.py` is not touched: the turn gets its account as extra keys that survive bind and copy, and a
   turn made by code that does not stamp yet still reads as the owner's when it carries the owner flag.
7. `acting_account` names the account other than the owner behind the code running now: the turn's when a turn
   runs, else the signed-in request's. The owner, a customer bot's turn, an unsigned request and the server on its
   own give "", and a turn stamped with nobody gives NO_ACCOUNT.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
import types
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-identity-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi import Request                   # noqa: E402
from fastapi.testclient import TestClient     # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import turn_context         # noqa: E402
import main                 # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


# 1. Unknown is nobody
check("a bare request has no principal -> nobody",
      identity.of(types.SimpleNamespace(state=types.SimpleNamespace())) is identity.NOBODY)
check("an object without state -> nobody", identity.of(object()) is identity.NOBODY)
check("nobody is not the owner and not known", not identity.NOBODY.is_owner and not identity.NOBODY.known)
check("owner principal", identity.owner("session").is_owner and identity.owner("session").via == "session")
check("an unknown 'via' is dropped", identity.owner("magic").via == "")
for bad in ("", None, "Owner Name", "../etc", "a" * 41, "-lead", "tên", 7.5):
    check(f"bad user id {bad!r} -> nobody", identity.user(bad) is identity.NOBODY)
check("a valid user id is kept, lowercased", identity.user("Lan-01", "token").user_id == "lan-01")
check("a staff id is not the owner", not identity.user("lan").is_owner and identity.user("lan").known)
check("the id 'owner' is the owner", identity.user("owner").is_owner)
check("a principal cannot be edited", identity.Principal.__dataclass_params__.frozen)

# 2. Sessions and tokens
# The owner has a password and "lan" is an account: a session or a token of an id with no account is refused.
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
tok = c.new_session("203.0.113.7", "Mozilla/5.0")
check("a session without a user is the owner's", c.session_user(tok) == "owner")
check("nothing about the user is stored for the owner", "user" not in c.SESSION_META[c._session_key(tok)])
check("an unknown session has no user", c.session_user("not-a-session") == "" and c.session_user("") == "")
staff = c.new_session("203.0.113.8", "Mozilla/5.0", remember=False, user="lan")
check("a session made for another account keeps it", c.session_user(staff) == "lan")
check("the device record survives next to it", c.SESSION_META[c._session_key(staff)].get("ip") == "203.0.113.8")
check("and so does the short-session flag", not c.session_remembered(staff))
_owner_named = c._session_key(c.new_session("", "", user="owner"))
check("user='owner' stores nothing", _owner_named not in c.SESSION_USERS and "user" not in (c.SESSION_META.get(_owner_named) or {}))


def _refused(make) -> bool:
    try:
        make()
    except ValueError:
        return True
    return False


_before = len(c.SESSIONS)
for bad in ("../x", "lan.nguyen", "Nguy\u1ec5n", "a" * 41, " ", "-lan"):
    if bad.strip():
        check(f"a session for the bad user id {bad!r} is refused, not made the owner's",
              _refused(lambda: c.new_session("", "", user=bad)) and len(c.SESSIONS) == _before)
c.touch_session(staff, "203.0.113.9")
check("activity does not drop the user", c.session_user(staff) == "lan")
_on_disk = json.loads((_STATE / ".sessions.json").read_text(encoding="utf-8"))
check("the user is on disk in the record that makes the session valid",
      isinstance(_on_disk[c._session_key(staff)], list) and _on_disk[c._session_key(staff)][1] == "lan")
check("the owner's session is stored as before, a bare time", isinstance(_on_disk[c._session_key(tok)], float))
check("the device details do not carry the user", "user" not in c.SESSION_META[c._session_key(staff)])
# Losing the device details must not change whose session it is: it used to make every session the owner's.
_meta_text = (_STATE / ".sessions_meta.json").read_text(encoding="utf-8")
(_STATE / ".sessions_meta.json").write_text("", encoding="utf-8")
c.SESSIONS = c._load_sessions()
c.SESSION_META = c._load_session_meta()
check("with the device details lost the session is still the account's", c.session_user(staff) == "lan")
check("and the owner's is still the owner's", c.session_user(tok) == "owner")
(_STATE / ".sessions_meta.json").write_text(_meta_text, encoding="utf-8")
c.SESSION_META = c._load_session_meta()
# A record whose account cannot be read is nobody's session, never the owner's.
_kept = (_STATE / ".sessions.json").read_text(encoding="utf-8")
for _bad in ("../x", "", "owner", 7, None):
    _broken = json.loads(_kept)
    _broken[c._session_key(staff)] = [_broken[c._session_key(staff)][0], _bad]
    (_STATE / ".sessions.json").write_text(json.dumps(_broken), encoding="utf-8")
    c.SESSIONS = c._load_sessions()
    check(f"a stored session with the unreadable account {_bad!r} is not a session",
          c.session_user(staff) == "" and not c.valid_session(staff) and c.session_user(tok) == "owner")
(_STATE / ".sessions.json").write_text(_kept, encoding="utf-8")
c.SESSIONS = c._load_sessions()
check("the store reloads from disk with its users", c.session_user(staff) == "lan")
# Sessions of 0.731.4 and 0.731.5 kept the account in the device details: it moves next to the session.
_old_key = c._session_key(c.new_session("203.0.113.5", "old"))
c.SESSION_META[_old_key]["user"] = "lan"
check("an account kept in the device details is adopted", c._adopt_meta_users() and c.SESSION_USERS.get(_old_key) == "lan")
check("and its copy there stays, so a sessions file that failed to save is adopted again",
      c.SESSION_META[_old_key].get("user") == "lan")
c.SESSION_USERS.pop(_old_key)
check("adopted again after a start where the sessions file was not written",
      c._adopt_meta_users() and c.SESSION_USERS.get(_old_key) == "lan")
_odd_key = c._session_key(c.new_session("203.0.113.6", "old"))
c.SESSION_META[_odd_key]["user"] = "../x"
check("one that is not an id ends the session", c._adopt_meta_users() and _odd_key not in c.SESSIONS)
check("and a second pass changes nothing", not c._adopt_meta_users())
c.drop_session(staff)
check("an ended session has no user", c.session_user(staff) == "")

made = c.create_api_token("cli", "full")
check("a token without a user is the owner's", c.token_user(c.verify_api_token(made["token"], "/status")) == "owner")
check("nothing about the user is stored for it", "user" not in made)
made_staff = c.create_api_token("lan-cli", "chat", user="lan")
check("a token made for another account keeps it",
      c.token_user(c.verify_api_token(made_staff["token"], "/chat/jobs")) == "lan")
check("no token -> no user", c.token_user(None) == "")
check("a token for a bad user id is refused, not made the owner's",
      _refused(lambda: c.create_api_token("x", "full", user="lan.nguyen")))
check("a stored token whose user is not an id is nobody's", c.token_user({"user": "../x"}) == ""
      and c.token_user({"user": 7}) == "" and c.token_user({}) == "owner" and c.token_user({"user": "owner"}) == "owner")
_items = c._load_tokens()
for _it in _items:
    if _it.get("id") == made_staff["id"]:
        _it["user"] = "../x"
c._save_tokens(_items)
check("and such a token is not valid", c.verify_api_token(made_staff["token"], "/chat/jobs") is None)
for _it in _items:
    if _it.get("id") == made_staff["id"]:
        _it["user"] = "lan"
c._save_tokens(_items)
check("the same token with its account back is valid again",
      c.token_user(c.verify_api_token(made_staff["token"], "/chat/jobs")) == "lan")

# 3. The auth guard


@main.app.get("/_test/whoami")
async def _whoami(request: Request):
    return identity.of(request).as_dict()


seen = {}


@main.app.middleware("http")
async def _peek(request: Request, call_next):
    resp = await call_next(request)
    seen[request.url.path] = identity.of(request)
    return resp


cl = TestClient(main.app)
check("no cookie, no token -> 401", cl.get("/_test/whoami").status_code == 401)
r = cl.post("/auth/login", data={"username": "admin", "password": "matkhau123"})
check("sign-in works", r.status_code == 200 and c.valid_session(cl.cookies.get("javis_session", "")))
check("a signed-in request is the owner through a session",
      cl.get("/_test/whoami").json() == {"user_id": "owner", "via": "session", "acting_as": ""})
cl.cookies.clear()
check("a bearer token is the owner through a token",
      cl.get("/_test/whoami", headers={"Authorization": "Bearer " + made["token"]}).json()
      == {"user_id": "owner", "via": "token", "acting_as": ""})
check("a wrong bearer token -> 401",
      cl.get("/_test/whoami", headers={"Authorization": "Bearer jvs_wrong"}).status_code == 401)
cl.cookies.set("javis_session", c.new_session("", "", user="lan"))
cl.get("/auth/status")      # a public path: an account that is not the owner is refused the rest (test_route_access)
check("a session of another account is that account, not the owner",
      seen.get("/auth/status") == identity.user("lan", "session"), str(seen.get("/auth/status")))
cl.cookies.clear()

cl.get("/auth/status")
check("a public path without sign-in is nobody", seen.get("/auth/status") is identity.NOBODY)

# 4. No sign-in required: a local request is the owner
_gate, _net = c.gate_active, main._network_request
_local = {"host": "localhost"}   # with no sign-in the host check only lets a local name through
try:
    c.gate_active = lambda *a, **k: False
    main._network_request = lambda request: False
    check("no sign-in, local request -> owner through local",
          cl.get("/_test/whoami", headers=_local).json() == {"user_id": "owner", "via": "local", "acting_as": ""})
    main._network_request = lambda request: True
    check("no sign-in, request from the network -> not let in",
          cl.get("/_test/whoami", headers=_local).status_code == 401)
finally:
    c.gate_active, main._network_request = _gate, _net

# 5. The chat socket
owner_tok = c.new_session("", "")
sock = types.SimpleNamespace(cookies={"javis_session": owner_tok}, state=types.SimpleNamespace())
check("a socket with the owner's session", main._socket_principal(sock) == identity.owner("session"))
sock.cookies = {"javis_session": c.new_session("", "", user="lan")}
check("a socket with another account's session", main._socket_principal(sock) == identity.user("lan", "session"))
sock.cookies = {}
check("sign-in required and no session -> nobody", main._socket_principal(sock) is identity.NOBODY)
try:
    c.gate_active = lambda *a, **k: False
    check("no sign-in -> owner through local", main._socket_principal(sock) == identity.owner("local"))
finally:
    c.gate_active = _gate
check("a socket the server opens itself is the owner through the system",
      identity.connection() is None and main._chat_principal() == identity.owner("system"))
_bound = identity.bind_connection(identity.user("lan", "session"))
check("a real connection keeps its own principal", main._chat_principal() == identity.user("lan", "session"))
identity.reset_connection(_bound)
_bound = identity.bind_connection(identity.NOBODY)
check("a connection bound as nobody does not become the owner", main._chat_principal() is identity.NOBODY)
identity.reset_connection(_bound)
check("after the connection ends nothing stays bound", identity.connection() is None)

# 6. The turn
turn = identity.stamp_turn(turn_context.make("dashboard", chat_id="s1", la_chu=True), identity.owner("session"), "Work")
check("a stamped turn names its user and brain", (turn["user_id"], turn["acting_as"], turn["brain"]) == ("owner", "", "Work"))
token = turn_context.bind(turn)
try:
    now = turn_context.current() or {}
    check("the extra keys survive bind", identity.turn_user(now) == "owner" and now.get("brain") == "Work")
    check("and the keys turn_context owns are intact", now.get("la_chu") is True and now.get("chat_id") == "s1")
finally:
    turn_context.reset(token)
check("a turn that is not stamped but carries the owner flag is the owner's",
      identity.turn_is_owner(turn_context.make("background", la_chu=True)))
check("a turn that is not stamped and not the owner's is nobody's",
      identity.turn_user(turn_context.make("telegram", sender_id="1", la_chu=False)) == "")
nobody = identity.stamp_turn(turn_context.make("dashboard", la_chu=True), identity.NOBODY)
check("a turn stamped with nobody is not the owner's, whatever its owner flag says",
      identity.turn_user(nobody) == "" and not identity.turn_is_owner(nobody))
viewing = identity.stamp_turn({}, identity.Principal("owner", "session", acting_as="lan"))
staff_turn = identity.stamp_turn(turn_context.make("dashboard", la_chu=True), identity.user("lan", "session"))
check("stamping with another account takes the owner flag away",
      staff_turn["la_chu"] is False and identity.turn_user(staff_turn) == "lan")
odd = identity.stamp_turn(turn_context.make("dashboard", la_chu=False), identity.owner("session"))
check("stamping never gives the owner flag", odd["la_chu"] is False and not identity.turn_is_owner(odd))
check("viewing as someone keeps the real actor", identity.turn_user(viewing) == "owner" and viewing["acting_as"] == "lan")
src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
check("the dashboard turn no longer hard-codes the owner",
      'turn_context.make("dashboard", chat_id=conv_sid, la_chu=True' not in src
      and src.count("la_chu=_principal.is_owner") == 2)

# 7. acting_account
def _acting(turn=None, conn=None):
    ctok = identity.bind_connection(conn) if conn is not None else None
    ttok = turn_context.bind(turn) if turn is not None else None
    try:
        return identity.acting_account()
    finally:
        if ttok is not None:
            turn_context.reset(ttok)
        if ctok is not None:
            identity.reset_connection(ctok)


check("acting_account: the server on its own is nobody else", _acting() == "")
check("acting_account: another account's turn", _acting({"user_id": "lan"}) == "lan")
check("acting_account: the owner's turn", _acting({"user_id": "owner"}) == "")
check("acting_account: a turn stamped with nobody", _acting({"user_id": ""}) == identity.NO_ACCOUNT)
check("acting_account: a customer bot's turn names no account", _acting({"la_chu": False}) == "")
check("acting_account: a request signed in as another account", _acting(conn=identity.user("lan")) == "lan")
check("acting_account: the owner's request", _acting(conn=identity.owner()) == "")
check("acting_account: an unsigned public request keeps the old rules", _acting(conn=identity.NOBODY) == "")
check("acting_account: the turn wins over the request it runs in",
      _acting({"user_id": "owner"}, identity.user("lan")) == "")

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
