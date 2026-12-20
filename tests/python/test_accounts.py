"""An install can hold accounts besides the owner's, and then always asks for sign-in.

    python tests/run.py accounts      (no network)

Javis has one account, the owner. `server/accounts.py` is the store for every other account. Javis itself offers
no screen that creates one: a plugin does that later. An install with no such account must behave exactly as before.

Contract:
1. With no accounts file there is only the owner, nothing is written, and sign-in is required exactly when it was.
2. An account needs a valid id that is neither "owner" nor the owner's sign-in name, and an owner who has a
   password. The file is private and holds no password that can be read back.
3. With one such account, sign-in is always required: also on a local machine, also with JAVIS_REQUIRE_LOGIN=0, and
   the owner cannot turn sign-in off.
4. The account signs in on the same form with its id and its own password, and is that account, not the owner. The
   owner's sign-in is unchanged. A wrong password, an unknown name and an account with no password are refused the
   same way. Its status and health answers carry none of the owner's own details.
5. Locking an account ends its sessions at once and its API tokens are refused; reopening brings the tokens back.
   Removing it ends both for good. A session of an id with no account is not a session.
6. Each account sees and signs out only its own devices. The owner changing their password signs out the owner's
   devices only. A new password for an account signs out that account.
7. The owner cannot take a sign-in name an account already has. Signing out works for every account, and a sign-out
   with a cookie that is stale or made up writes nothing to disk.
8. Only a plugin that ships with Javis or came in an installed pack may manage accounts.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import stat
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-accounts-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "0"
os.environ["JAVIS_HOST"] = "127.0.0.1"

from fastapi import Request                   # noqa: E402
from fastapi.testclient import TestClient     # noqa: E402
import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def refused(code, fn, *a, **k):
    try:
        fn(*a, **k)
    except accounts.AccountError as e:
        return e.code == code
    return False


@main.app.get("/_test/whoami")
async def _whoami(request: Request):
    return identity.of(request).as_dict()


_LOCAL = {"host": "localhost"}
OWNER_PW, LAN_PW = "matkhau-chu-1", "matkhau-lan-1"

# 1. Only the owner
check("no file, no accounts", not accounts.exist() and accounts.count() == 0 and accounts.listed() == [])
check("the owner is always usable", accounts.usable("owner"))
check("an id with no account is not usable", not accounts.usable("lan"))
check("sign-in is not required on a local install with no password", not c.require_login() and not c.gate_active())
cl = TestClient(main.app)
check("so a local request is the owner, as before",
      cl.get("/_test/whoami", headers=_LOCAL).json() == {"user_id": "owner", "via": "local", "acting_as": ""})
check("nothing was written", not accounts.path().exists())

# 2. Creating an account
check("no account while the owner has no password", refused("owner_has_no_password", accounts.create, "lan"))
cfg = c.read_settings()
cfg["auth"] = {"username": "Admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
c.write_settings(cfg)
for bad in ("", "owner", "Tên", "../x", "a" * 41, "-lan", "lan huong"):
    check(f"bad id {bad!r} is refused", refused("bad_id", accounts.create, bad))
check("the owner's sign-in name is taken, whatever its case", refused("taken", accounts.create, "admin"))
check("a short password is refused", refused("weak_password", accounts.create, "lan", "Lan", "ngan"))
check("still nothing written after refusals", not accounts.path().exists())
lan = accounts.create("lan", " Lan Hương ", LAN_PW)
check("the account is returned without its hash",
      lan == {"id": "lan", "name": "Lan Hương", "status": "active", "created": lan["created"], "has_password": True,
              "avatar": "", "must_change_password": False})
check("an id is used once", refused("taken", accounts.create, "lan"))
tam = accounts.create("tam")
check("an account can exist before it has a password", tam["has_password"] is False and tam["name"] == "tam")
check("both are listed, in id order", [a["id"] for a in accounts.listed()] == ["lan", "tam"] and accounts.count() == 2)
on_disk = accounts.path().read_text(encoding="utf-8")
check("the file holds no password", LAN_PW not in on_disk and "password_hash" in on_disk)
if os.name != "nt":
    check("the file is private to the server user", stat.S_IMODE(accounts.path().stat().st_mode) == 0o600)
check("a hand-edited record with a bad id or the owner's id is ignored",
      (accounts.path().write_text(json.dumps({"accounts": json.loads(on_disk)["accounts"] + [
          {"id": "owner", "status": "active"}, {"id": "../x", "status": "active"}, "junk"]}), encoding="utf-8"),
       accounts.forget(), accounts.count())[-1] == 2)
check("a record with an unknown status reads as locked",
      (accounts.path().write_text(json.dumps({"accounts": [dict(r, status="???") for r in json.loads(on_disk)["accounts"]]}),
                                  encoding="utf-8"), accounts.forget(), accounts.usable("lan"))[-1] is False)
accounts.path().write_text(on_disk, encoding="utf-8")
accounts.forget()

# 2b. The file is a credential file, and a write or a read that fails loses nothing
import secret_guard         # noqa: E402
check("the store has a name the secret guard can refuse by name", accounts.path().name == ".accounts.json")
check("an engine may not read it", secret_guard.check_text(f"cat {accounts.path()}") == ".accounts.json"
      and secret_guard.check_tool("Read", {"file_path": str(accounts.path())}) == ".accounts.json")
check("the guard does not catch other files that only end the same way",
      secret_guard.check_text("cat /tmp/x/.zalo-agent-cli/accounts.json") == ""
      and secret_guard.check_text("cat server/channel_accounts.json") == "")
_real_replace = os.replace


def _no_replace(*a, **k):
    raise OSError(28, "No space left on device")


accounts.os.replace = _no_replace
try:
    try:
        accounts.rename("lan", "Changed")
        _raised = False
    except OSError:
        _raised = True
finally:
    accounts.os.replace = _real_replace
accounts.forget()
check("a write that cannot finish raises and leaves the old file whole",
      _raised and accounts.path().read_text(encoding="utf-8") == on_disk and accounts.get("lan")["name"] == "Lan Hương")
check("and leaves no staged copy behind", [f for f in os.listdir(accounts.path().parent) if f.endswith(".tmp")] == [])
for _what, _text in (("a file cut short", on_disk[:40]), ("an empty file", ""), ("a file that is not a store", "[1, 2]"),
                     ("a store with no list", '{"accounts": "x"}')):
    accounts.path().write_text(_text, encoding="utf-8")
    accounts.forget()
    check(f"{_what}: nobody in it can sign in", accounts.sign_in("lan", LAN_PW) == "" and not accounts.usable("lan")
          and accounts.listed() == [])
    check(f"{_what}: the install still counts as having accounts", accounts.exist() and c.require_login())
    check(f"{_what}: nothing is written over it", refused("unreadable", accounts.create, "moi")
          and refused("unreadable", accounts.rename, "lan", "X") and refused("unreadable", accounts.remove, "lan")
          and accounts.path().read_text(encoding="utf-8") == _text)
accounts.path().write_text(on_disk, encoding="utf-8")
accounts.forget()
check("with the file back everything is back", accounts.count() == 2 and accounts.sign_in("lan", LAN_PW) == "lan")
# A store the first two versions wrote under the common name moves to the guarded one, once.
os.replace(accounts.path(), accounts.path().parent / "accounts.json")
accounts.forget()
check("a store under the first name is adopted", accounts.count() == 2 and accounts.path().exists()
      and not (accounts.path().parent / "accounts.json").exists())
(accounts.path().parent / "accounts.json").write_text('[{"ownId": "1"}]', encoding="utf-8")
accounts.forget()
check("a file of that name that is not a store is left alone", accounts.count() == 2
      and (accounts.path().parent / "accounts.json").exists())
os.remove(accounts.path().parent / "accounts.json")
_old = accounts.path().parent / "accounts.json"
_store_text = accounts.path().read_text(encoding="utf-8")
# Both names there (a downgrade, then an upgrade back): the newer one wins and no copy stays under the old name.
_old.write_text(_store_text, encoding="utf-8")
os.utime(_old, (1, 1))
accounts.forget()
check("with both names there and the old one older, the old copy is removed",
      accounts.count() == 2 and not _old.exists() and accounts.path().read_text(encoding="utf-8") == _store_text)
_newer = json.loads(_store_text)
_newer["accounts"] = [a for a in _newer["accounts"] if a["id"] != "tam"]
_old.write_text(json.dumps(_newer), encoding="utf-8")
os.utime(accounts.path(), (1, 1))
accounts.forget()
check("with the old one newer (changed by the older version), it becomes the store",
      accounts.count() == 1 and not _old.exists())
accounts.path().write_text(_store_text, encoding="utf-8")
# A move that fails leaves the store closed, not empty.
os.replace(accounts.path(), _old)
_real_replace = accounts.os.replace


def _no_replace(*a, **k):
    raise PermissionError("sharing violation")
accounts.os.replace = _no_replace
accounts.forget()
check("when the old store cannot be moved, nobody signs in and sign-in stays required",
      accounts.sign_in("lan", LAN_PW) == "" and accounts.exist() and c.require_login())
check("and no new store is started beside it", refused("unreadable", accounts.create, "moi")
      and not accounts.path().exists())
accounts.os.replace = _real_replace
accounts.forget()
check("once it can move, everything is back", accounts.count() == 2 and not _old.exists()
      and accounts.sign_in("lan", LAN_PW) == "lan")

# 3. Sign-in is now always required
check("an account besides the owner's forces sign-in, over JAVIS_REQUIRE_LOGIN=0", c.require_login() and c.gate_active())
check("so a local request with no session is refused", cl.get("/_test/whoami", headers=_LOCAL).status_code == 401)
check("the status page says sign-in is required",
      cl.get("/auth/status", headers=_LOCAL).json().get("require_login") is True)

# 4. Signing in
r = cl.post("/auth/login", data={"username": " ADMIN ", "password": OWNER_PW}, headers=_LOCAL)
owner_tok = cl.cookies.get("javis_session", "")
check("the owner signs in as before", r.status_code == 200 and c.session_user(owner_tok) == "owner")
check("and is the owner", cl.get("/_test/whoami", headers=_LOCAL).json()["user_id"] == "owner")
st = cl.get("/auth/status", headers=_LOCAL).json()
check("the status names the owner", (st.get("user"), st.get("username")) == ("owner", "Admin"), str(st))
r = cl.post("/auth/disable", data={"password": OWNER_PW}, headers=_LOCAL)
check("the owner cannot turn sign-in off while another account exists",
      r.status_code == 403 and c.auth_enabled(), r.text[:200])
r = cl.post("/auth/password", data={"current_password": OWNER_PW, "username": "Lan"}, headers=_LOCAL)
check("the owner cannot take the sign-in name of an account",
      r.status_code == 400 and c.read_settings()["auth"]["username"] == "Admin", r.text[:200])

# An account signs in only while a permission provider is installed (test_account_pause). This one grants nothing.
access.set_provider(lambda question: False, "test-team")
staff = TestClient(main.app)
for name, pw, why in (("lan", "sai-mat-khau", "a wrong password"), ("nobody", LAN_PW, "an unknown name"),
                      ("tam", "", "an account with no password"), ("tam", LAN_PW, "an account with no password, any password"),
                      ("lan", OWNER_PW, "the owner's password on another account"),
                      ("admin", LAN_PW, "an account's password on the owner's name")):
    r = staff.post("/auth/login", data={"username": name, "password": pw}, headers=_LOCAL)
    check(f"{why} is refused", r.status_code in (401, 422) and not staff.cookies.get("javis_session"), str(r.status_code))
main._LOGIN_FAILS.clear()
r = staff.post("/auth/login", data={"username": " Lan ", "password": LAN_PW + " "}, headers=_LOCAL)
lan_tok = staff.cookies.get("javis_session", "")
check("the account signs in with its id and password, case and stray spaces ignored",
      r.status_code == 200 and c.session_user(lan_tok) == "lan", r.text[:200])
st = staff.get("/auth/status", headers=_LOCAL).json()
check("the status names the account, not the owner", (st.get("user"), st.get("username")) == ("lan", "lan"), str(st))
check("the status gives it none of the owner's own details (2FA codes left, the wizard)",
      st.get("totp_recovery_left") is None and st.get("setup_step") == 0 and st.get("setup_done") is True, str(st))
check("the owner still gets them", cl.get("/auth/status", headers=_LOCAL).json().get("totp_recovery_left") is not None)
check("the health probe keeps the install paths from it", "cwd" not in staff.get("/health").json())
check("but not from the owner", "cwd" in cl.get("/health").json())
check("an owner route refuses it", staff.get("/_test/whoami", headers=_LOCAL).status_code == 403)
check("its session is not the owner's", c.session_user(lan_tok) == "lan" and c.session_user(owner_tok) == "owner")

# 6. Devices are per account
lan_second = c.new_session("203.0.113.9", "Phone", user="lan")
owner_second = c.new_session("203.0.113.5", "Laptop")
check("the owner's list shows the owner's devices only",
      len(c.list_sessions(owner_tok, user="owner")) == 2 and len(c.list_sessions(lan_tok, user="lan")) == 2
      and len(c.list_sessions(owner_tok)) == 4)
sec = cl.get("/auth/security", headers=_LOCAL).json()
check("the Security tab lists only this account's devices", len(sec.get("sessions") or []) == 2, str(len(sec.get("sessions") or [])))
r = cl.post("/auth/sessions/revoke", data={"id": c.session_id(lan_second)}, headers=_LOCAL)
check("a device of another account cannot be signed out from it",
      r.json().get("ended") == 0 and c.valid_session(lan_second), r.text[:200])
r = cl.post("/auth/sessions/revoke", data={"others": "1"}, headers=_LOCAL)
check("signing out my other devices ends mine only",
      r.json().get("ended") == 1 and not c.valid_session(owner_second) and c.valid_session(owner_tok)
      and c.valid_session(lan_tok) and c.valid_session(lan_second), r.text[:200])
r = cl.post("/auth/password", data={"current_password": OWNER_PW, "password": OWNER_PW + "x"}, headers=_LOCAL)
check("the owner's new password signs out the owner's devices, not the account's",
      r.status_code == 200 and not c.valid_session(owner_tok) and c.valid_session(lan_tok)
      and c.session_user(cl.cookies.get("javis_session", "")) == "owner", r.text[:200])
accounts.set_password("lan", LAN_PW + "2")
check("a new password for the account signs that account out",
      not c.valid_session(lan_tok) and not c.valid_session(lan_second)
      and c.session_user(cl.cookies.get("javis_session", "")) == "owner")
check("the old password no longer opens it", accounts.sign_in("lan", LAN_PW) == "" and accounts.sign_in("lan", LAN_PW + "2") == "lan")

# The owner's name must not answer a wrong password faster than an unknown name: count the hash runs.
_runs = []
_real_hash = c.hash_password


def _counting_hash(*a, **k):
    _runs.append(1)
    return _real_hash(*a, **k)
c.hash_password = _counting_hash
try:
    _cost = {}
    for _name in ("Admin", "lan", "nobody-here"):
        _runs.clear()
        main._LOGIN_FAILS.clear()
        TestClient(main.app).post("/auth/login", data={"username": _name, "password": "wrong-pw-1"}, headers=_LOCAL)
        _cost[_name] = len(_runs)
    check("a wrong password costs the same hash runs for the owner's name, an account and an unknown name",
          len(set(_cost.values())) == 1 and _cost["Admin"] >= 2, str(_cost))
finally:
    c.hash_password = _real_hash
main._LOGIN_FAILS.clear()

# 4b. An account's own sign-in does not wipe the count of guesses at the owner's password
main._LOGIN_FAILS.clear()
guess = TestClient(main.app)
for _ in range(main._LOGIN_MAX_FAILS - 2):
    guess.post("/auth/login", data={"username": "admin", "password": "doan-mo"}, headers=_LOCAL)
guess.post("/auth/login", data={"username": "lan", "password": "go-nham"}, headers=_LOCAL)
r = guess.post("/auth/login", data={"username": "lan", "password": LAN_PW + "2"}, headers=_LOCAL)
check("the account signs in between the guesses", r.status_code == 200, r.text[:200])
_rec = next(iter(main._LOGIN_FAILS.values()), None)
check("its own mistyped password is forgiven, the guesses at the owner are not",
      bool(_rec) and _rec[0] == main._LOGIN_MAX_FAILS - 2, str(_rec))
guess.cookies.clear()
for _ in range(2):
    guess.post("/auth/login", data={"username": "admin", "password": "doan-mo"}, headers=_LOCAL)
r = guess.post("/auth/login", data={"username": "admin", "password": OWNER_PW + "x"}, headers=_LOCAL)
check("so the next guess locks the address, even for the right password", r.status_code == 429, str(r.status_code))
main._LOGIN_FAILS.clear()
r = guess.post("/auth/login", data={"username": "admin", "password": OWNER_PW + "x"}, headers=_LOCAL)
check("the owner's own sign-in still clears everything", r.status_code == 200 and not main._LOGIN_FAILS, r.text[:200])
for _tok in list(c.SESSIONS):
    if c._key_user(_tok) == "lan":
        c._drop_key(_tok)

# 5. Locking and removing
lan_tok = c.new_session("", "", user="lan")
lan_api = c.create_api_token("lan-cli", "full", user="lan")
owner_api = c.create_api_token("owner-cli", "full")
check("the token of an active account is accepted", c.token_user(c.verify_api_token(lan_api["token"], "/chat")) == "lan")
accounts.set_status("lan", accounts.LOCKED)
check("locking ends the sessions at once", not c.valid_session(lan_tok) and c.session_user(lan_tok) == "")
check("and its token is refused", c.verify_api_token(lan_api["token"], "/chat") is None)
check("the owner's token is untouched", c.token_user(c.verify_api_token(owner_api["token"], "/chat")) == "owner")
check("a locked account cannot sign in, even with the right password", accounts.sign_in("lan", LAN_PW + "2") == "")
staff.cookies.clear()
check("nor through the form",
      staff.post("/auth/login", data={"username": "lan", "password": LAN_PW + "2"}, headers=_LOCAL).status_code == 401)
main._LOGIN_FAILS.clear()
check("a bad status is refused", refused("bad_status", accounts.set_status, "lan", "paused"))
check("an unknown account cannot be changed", refused("unknown", accounts.set_status, "ghost", accounts.LOCKED))
accounts.set_status("lan", accounts.ACTIVE)
check("reopening brings the token back, the old session stays ended",
      c.token_user(c.verify_api_token(lan_api["token"], "/chat")) == "lan" and not c.valid_session(lan_tok))
ghost = c.new_session("", "", user="ghost")
check("a session of an id with no account is not a session", not c.valid_session(ghost) and c.session_user(ghost) == "")
lan_tok = c.new_session("", "", user="lan")
check("removing an account", accounts.remove("lan") and accounts.get("lan") is None and not accounts.remove("lan"))
check("ends its sessions and deletes its tokens",
      not c.valid_session(lan_tok) and c.verify_api_token(lan_api["token"], "/chat") is None
      and all(t.get("id") != lan_api["id"] for t in c.list_api_tokens())
      and any(t.get("id") == owner_api["id"] for t in c.list_api_tokens()))
check("renaming keeps the id", accounts.rename("tam", "Tâm")["name"] == "Tâm" and accounts.get("tam")["id"] == "tam")

# 7. Signing out works for every account, and the last account leaving gives the old behaviour back
tam_tok = c.new_session("", "", user="tam")
staff.cookies.clear()
staff.cookies.set("javis_session", tam_tok)
r = staff.post("/auth/logout", headers=_LOCAL)
check("an account the provider grants nothing can still sign out", r.status_code == 200 and not c.valid_session(tam_tok), r.text[:200])
import webpush               # noqa: E402
_writes = []
_saved = (c._save_sessions, c._save_session_meta, webpush._save_subs)
c._save_sessions = lambda *a, **k: _writes.append("sessions")
c._save_session_meta = lambda *a, **k: _writes.append("meta")
webpush._save_subs = lambda *a, **k: _writes.append("push")
try:
    for junk in ("made-up-cookie-value-0123456789", tam_tok):
        staff.cookies.clear()
        staff.cookies.set("javis_session", junk)
        r = staff.post("/auth/logout", headers=_LOCAL)
finally:
    c._save_sessions, c._save_session_meta, webpush._save_subs = _saved
check("signing out with a stale or made-up cookie writes nothing", r.status_code == 200 and _writes == [], str(_writes))
accounts.remove("tam")
check("with the last account gone, sign-in follows the old rules again", not accounts.exist() and not c.require_login())
check("the owner still has a password, so the gate stays", c.gate_active())

# 8. Which plugin may manage accounts
import plugins_host         # noqa: E402


def _ctx_refuses(source):
    try:
        plugins_host.PluginContext("p", source, plugins_host.STATE_DIR, None).accounts()
    except PermissionError:
        return True
    return False


check("a plugin of an installed pack gets the account store",
      plugins_host.PluginContext("p", "pack", plugins_host.STATE_DIR, None).accounts() is accounts
      and plugins_host.PluginContext("p", "bundled", plugins_host.STATE_DIR, None).accounts() is accounts)
check("a plugin a person or a model wrote does not", _ctx_refuses("user") and _ctx_refuses("vault"))

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
