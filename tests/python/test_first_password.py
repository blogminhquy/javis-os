"""A temporary password must be replaced at the first sign-in (2026-12-20, Javis Business v4).

    python tests/run.py first_password

Contract:
1. accounts: a temporary password sets `must_change_password`; a plain `set_password` clears it; the flag needs a
   password; `change_own_password` checks the current password, the length rule, refuses keeping the temporary one,
   clears the flag and ends every session of the account.
2. Sign-in with a temporary password works and says so (`must_change_password` in the answer and in /auth/status).
3. While the flag is set, the account's session (and an API token of it) reaches only POST /me/password, /auth/status,
   sign-out, the static files and the set-password page at GET /; everything else answers 403
   `password_change_required`, and its WebSocket is refused.
4. POST /me/password: browser session only, wrong current password refused (and counted), weak password refused,
   success clears the hold, ends the account's other sessions and gives this device a fresh one.
5. The owner is never held, and /me/password is not the owner's way to change a password.
6. D12: with no permission provider an account cannot sign in at all, temporary password or not (unchanged).
7. ctx.set_temporary_password: only a bundled or pack plugin, sets the flag, takes back invite links, logs it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-first-pw-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import invites          # noqa: E402
import main             # noqa: E402
import plugins_host     # noqa: E402
import security_log     # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def events(name):
    path = security_log.state_dir() / security_log.LOG_NAME
    if not path.exists():
        return []
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in rows if r.get("event") == name]


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
access.set_provider(lambda q: True, "test")

# 1. The store
accounts.create("lan", "Lan", password="tam12345", must_change=True)
check("1. a temporary password at creation sets the flag", accounts.must_change_password("lan")
      and accounts.get("lan")["must_change_password"] is True)
accounts.create("minh", "Minh", password="riengtu123")
check("1. a plain password at creation does not", not accounts.must_change_password("minh"))
accounts.create("hoa", "Hoa")
check("1. no password, no flag", not accounts.must_change_password("hoa"))
check("1. never for the owner", not accounts.must_change_password("owner"))
accounts.set_temporary_password("minh", "tamthoi99")
check("1. set_temporary_password sets it", accounts.must_change_password("minh"))
accounts.set_password("minh", "riengtu123")
check("1. a plain set_password clears it", not accounts.must_change_password("minh"))
try:
    accounts.change_own_password("lan", "sai-mat-khau", "moi-rieng-123")
    check("1. a wrong current password is refused", False)
except accounts.AccountError as e:
    check("1. a wrong current password is refused", e.code == "wrong_password" and accounts.must_change_password("lan"))
try:
    accounts.change_own_password("lan", "tam12345", "ngan")
    check("1. a short new password is refused", False)
except accounts.AccountError as e:
    check("1. a short new password is refused", e.code == "weak_password")
try:
    accounts.change_own_password("lan", "tam12345", " tam12345 ")
    check("1. keeping the temporary password is refused", False)
except accounts.AccountError as e:
    check("1. keeping the temporary password is refused", e.code == "same_password")
try:
    accounts.change_own_password("nobody", "x", "moi-rieng-123")
    check("1. an unknown account is refused", False)
except accounts.AccountError as e:
    check("1. an unknown account is refused", e.code == "unknown")
raw = json.loads(accounts.path().read_text(encoding="utf-8"))
raw["accounts"].append({"id": "nopw", "name": "x", "status": "active", "must_change_password": True})
accounts.path().write_text(json.dumps(raw), encoding="utf-8")
accounts.forget()
check("1. a flag stored without a password reads as not set", not accounts.must_change_password("nopw"))
accounts.remove("nopw")

# 2. Sign-in
cl = TestClient(main.app)
r = cl.post("/auth/login", data={"username": "lan", "password": "tam12345"})
check("2. sign-in with the temporary password works", r.status_code == 200 and r.json().get("ok"), r.text)
check("2. ... and says the password must be changed", r.json().get("must_change_password") is True)
lan_tok = cl.cookies.get("javis_session")
st = cl.get("/auth/status").json()
check("2. /auth/status says so too", st.get("authed") and st.get("must_change_password") is True and st["user"] == "lan")
r = TestClient(main.app).post("/auth/login", data={"username": "hoa", "password": "x"})
check("2. an account with no password still cannot sign in", r.status_code == 401)

# 3. The hold
r = cl.get("/me/prefs")
check("3. a member route answers 403 password_change_required", r.status_code == 403
      and r.json().get("error") == "password_change_required", r.text)
check("3. an owner route too", cl.get("/brains").status_code == 403)
check("3. the account's own chat list too", cl.get("/me/sessions").json().get("error") == "password_change_required")
page = cl.get("/")
check("3. GET / serves the set-password page", page.status_code == 200 and 'id="spHost"' in page.text
      and "javis-fresh" not in page.text, page.text[:200])
check("3. ... never framed by another page", page.headers.get("x-frame-options") == "DENY"
      and "frame-ancestors 'none'" in page.headers.get("content-security-policy", ""))
check("3. ... never cached, never sent as a referrer, never the offline copy",
      "no-store" in page.headers.get("cache-control", "") and page.headers.get("referrer-policy") == "no-referrer"
      and page.headers.get("x-javis-member") == "1")
check("3. its script and style are served", cl.get("/static/set-password.js").status_code == 200
      and cl.get("/static/set-password.css").status_code == 200)
check("3. /auth/status stays open", cl.get("/auth/status").status_code == 200)


class FakeSocket:
    def __init__(self, tok):
        self.cookies = {"javis_session": tok}
        self.scope = {"path": "/ws"}


check("3. the socket handshake of the held session is not permitted", main._socket_permitted(FakeSocket(lan_tok)) is False)
try:
    with cl.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "ping"}))
        ws.receive_text()
    check("3. the chat socket is refused", False)
except Exception:
    check("3. the chat socket is refused", True)
made = c.create_api_token("owner-token", "full")
lan_api = c.create_api_token("lan-token", "full", user="lan")
held = TestClient(main.app)
held.headers["Authorization"] = "Bearer " + lan_api["token"]
r = held.get("/me/prefs")
check("3. the account's API token is held too", r.status_code == 403 and r.json().get("error") == "password_change_required",
      r.text)
r = held.post("/me/password", json={"current_password": "tam12345", "password": "moi-rieng-123"})
check("4. an API token cannot set the password", r.status_code == 403 and accounts.must_change_password("lan"), r.text)
other = TestClient(main.app)
other.headers["Authorization"] = "Bearer " + made["token"]
check("3. an owner API token is not held", other.get("/brains").status_code == 200)

# 4. POST /me/password
bare = TestClient(main.app)
bare.headers["Authorization"] = "Bearer " + made["token"]
r = bare.post("/me/password", json={"current_password": "tam12345", "password": "moi-rieng-123"})
check("4. the owner (here through a token) does not use /me/password", r.status_code == 400)
second = TestClient(main.app)
second.post("/auth/login", data={"username": "lan", "password": "tam12345"})
check("4. the account has two sessions now", second.cookies.get("javis_session") and lan_tok)
r = cl.post("/me/password", json={"current_password": "sai-mat-khau", "password": "moi-rieng-123"})
check("4. a wrong current password: 401", r.status_code == 401 and r.json().get("code") == "wrong_password", r.text)
check("4. ... still held", accounts.must_change_password("lan"))
r = cl.post("/me/password", json={"current_password": "tam12345", "password": "ngan"})
check("4. a weak password: 400 weak_password", r.status_code == 400 and r.json().get("code") == "weak_password")
r = cl.post("/me/password", json={"current_password": "tam12345", "password": "tam12345"})
check("4. the temporary one again: 400 same_password", r.json().get("code") == "same_password")
invites.create("hoa")
r = cl.post("/me/password", json={"current_password": "tam12345", "password": "moi-rieng-123"})
check("4. the right one: ok", r.status_code == 200 and r.json().get("ok"), r.text)
check("4. the hold is gone", not accounts.must_change_password("lan"))
new_tok = cl.cookies.get("javis_session")
check("4. this device got a fresh session", new_tok and new_tok != lan_tok and c.session_user(new_tok) == "lan")
check("4. the old sessions of the account ended", not c.valid_session(lan_tok)
      and not c.valid_session(second.cookies.get("javis_session")))
check("4. the account now reaches its routes", cl.get("/me/prefs").status_code == 200)
check("4. its socket handshake is permitted again", main._socket_permitted(FakeSocket(new_tok)) is True)
check("4. GET / is the dashboard again", "javis-fresh" in cl.get("/").text)
check("4. the new password signs in, the temporary one does not",
      accounts.sign_in("lan", "moi-rieng-123") == "lan" and accounts.sign_in("lan", "tam12345") == "")
check("4. logged without the password", events("account_password_set")
      and all("moi-rieng" not in json.dumps(e) and "tam1234" not in json.dumps(e) for e in events("account_password_set")))
check("4. an invite of another account is left alone", invites.pending("hoa") is not None)
r = cl.post("/me/password", json={"current_password": "moi-rieng-123", "password": "lai-doi-nua-1"})
check("4. a member may change its password later too", r.status_code == 200 and accounts.sign_in("lan", "lai-doi-nua-1"))
# Rate limit: wrong current passwords count against the address.
main._LOGIN_FAILS.clear()
for _ in range(main._LOGIN_MAX_FAILS):
    cl.post("/me/password", json={"current_password": "sai", "password": "khac-han-123"})
r = cl.post("/me/password", json={"current_password": "lai-doi-nua-1", "password": "khac-han-123"})
check("4. too many wrong current passwords lock the address", r.status_code == 429)
main._LOGIN_FAILS.clear()
token_only = TestClient(main.app)
token_only.cookies.set("javis_session", "")
check("4. no session, no change", token_only.post("/me/password", json={}).status_code in (401, 403))

# 4b. "Keep me signed in" left unticked stays unticked: the new session is not a 30-day one.
accounts.create("tam", "Tam", password="tam-tam-123", must_change=True)
short = TestClient(main.app)
r = short.post("/auth/login", data={"username": "tam", "password": "tam-tam-123", "remember": "0"})
check("4b. signed in without 'keep me signed in'", r.status_code == 200
      and not c.session_remembered(short.cookies.get("javis_session")))
r = short.post("/me/password", json={"current_password": "tam-tam-123", "password": "tam-rieng-123"})
check("4b. the change works", r.status_code == 200, r.text)
check("4b. the fresh session is still not remembered", not c.session_remembered(short.cookies.get("javis_session")))
check("4b. ... and its cookie has no 30-day life", "max-age" not in (r.headers.get("set-cookie") or "").lower(),
      r.headers.get("set-cookie"))
kept = TestClient(main.app)
kept.post("/auth/login", data={"username": "tam", "password": "tam-rieng-123", "remember": "1"})
r = kept.post("/me/password", json={"current_password": "tam-rieng-123", "password": "tam-lan-ba-123"})
check("4b. a remembered sign-in keeps its 30 days", c.session_remembered(kept.cookies.get("javis_session"))
      and "max-age=2592000" in (r.headers.get("set-cookie") or "").lower(), r.headers.get("set-cookie"))

# 5. The owner
owner = TestClient(main.app)
owner.post("/auth/login", data={"username": "admin", "password": "matkhau123"})
check("5. the owner is never held", owner.get("/brains").status_code == 200
      and owner.get("/auth/status").json().get("must_change_password") is False)
check("5. the owner gets the dashboard", "javis-fresh" in owner.get("/").text)
r = owner.post("/me/password", json={"current_password": "matkhau123", "password": "khac-han-123"})
check("5. /me/password is not the owner's", r.status_code == 400 and c.verify_password("matkhau123"))

# 6. D12
accounts.set_temporary_password("minh", "tamthoi99")
access.clear_provider()
r = TestClient(main.app).post("/auth/login", data={"username": "minh", "password": "tamthoi99"})
check("6. no provider: the account is paused, no session", r.status_code == 403 and r.json().get("paused")
      and "javis_session" not in r.cookies)
access.set_provider(lambda q: True, "test")

# 7. ctx
pack = plugins_host.PluginContext("javis.business", "pack", plugins_host.STATE_DIR, None)
brainy = plugins_host.PluginContext("mine", "vault", plugins_host.STATE_DIR, None)
for fn, args in (("set_temporary_password", ("hoa", "tamthoi99")), ("create_invite", ("hoa",)),
                 ("revoke_invites", ("hoa",)), ("invite_status", ("hoa",))):
    try:
        getattr(brainy, fn)(*args)
        check(f"7. a plugin in a brain may not call ctx.{fn}", False)
    except PermissionError:
        check(f"7. a plugin in a brain may not call ctx.{fn}", True)
check("7. hoa still has her invite", invites.pending("hoa") is not None)
out = pack.set_temporary_password("hoa", "tamthoi99")
check("7. a pack plugin sets a temporary password", out["must_change_password"] and accounts.must_change_password("hoa"))
check("7. ... which takes back her invite link", invites.pending("hoa") is None)
check("7. ... and is logged without the password", events("temporary_password_set")
      and "tamthoi" not in json.dumps(events("temporary_password_set")))
try:
    pack.set_temporary_password("hoa", "ngan")
    check("7. a short temporary password is refused", False)
except accounts.AccountError as e:
    check("7. a short temporary password is refused", e.code == "weak_password")

if _fails:
    raise SystemExit(f"\nFAIL {len(_fails)} test: {_fails}")
print("\nALL OK")
