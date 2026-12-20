"""Invite links: a person sets their own first password, and nobody else ever knows it (2026-12-20, invites.py).

    python tests/run.py invites

Contract:
1. create: only for an existing, active account with no password (or reset=True); the link is /invite#<43-char
   token> (the token in the fragment, never sent to the server), valid 7 days; the store keeps the token's SHA-256 only, private to the server user, refused to engines.
   A newer link replaces the account's earlier one. Logged without the token.
2. GET /invite serves the set-password page to anyone, with no-referrer, no-store and no framing; the path form
   /invite/<token> does not exist; the auth guard and route_access.json agree that exactly /invite and /invite/redeem
   are public; the access log masks any /invite/<anything>.
3. POST /invite/redeem: sets the password, uses the link up (one time), signs in. A weak password is refused without
   using the link up. Every link that does not work gets the same answer (no account enumeration): unknown, used,
   expired, account removed, removed and made again under the same id, account with a password now, locked (locking
   takes the link back, so it stays dead after the account is reopened), removed while redeeming.
4. Limits: wrong tokens count against the address (the sign-in limiter) and its network (/24, /64). Failures from
   every network together raise one alert per window and refuse nobody.
5. reset=True takes the old password and the sessions away at once; the link sets a new one.
6. revoke and the owner: revoke takes the links back; removing the account drops them; the owner is unaffected.
7. D12: with no permission provider the password is set but no session is given (the account is paused).
8. A store that cannot be read holds no valid link.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import stat
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-invites-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import invites          # noqa: E402
import main             # noqa: E402
import secret_guard     # noqa: E402
import security_log     # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def log_rows():
    path = security_log.state_dir() / security_log.LOG_NAME
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def events(name):
    return [r for r in log_rows() if r.get("event") == name]


def token_of(made):
    path, _, token = made["url_path"].partition("#")
    assert path == invites.URL_PATH, made["url_path"]
    return token


def redeem(token, password="minh-rieng-123", client=None):
    return (client or TestClient(main.app)).post("/invite/redeem", json={"token": token, "password": password})


def fresh_limits():
    main._LOGIN_FAILS.clear()
    invites.reset_limits()


try:
    invites.create("lan")
    check("1. no invite before the owner has a password", False)
except invites.InviteError as e:
    check("1. no invite before the owner has a password", e.code in ("owner_has_no_password",))

cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
access.set_provider(lambda q: True, "test")
accounts.create("lan", "Lan")
accounts.create("minh", "Minh", password="dacomatkhau1")

# 1. create
for uid, code in (("nobody", "unknown"), ("owner", "unknown"), ("minh", "has_password")):
    try:
        invites.create(uid)
        check(f"1. {uid}: refused ({code})", False)
    except invites.InviteError as e:
        check(f"1. {uid}: refused ({code})", e.code == code, e.code)
accounts.set_status("minh", accounts.LOCKED)
try:
    invites.create("minh", reset=True)
    check("1. a locked account gets no link", False)
except invites.InviteError as e:
    check("1. a locked account gets no link", e.code == "locked" and accounts.sign_in("minh", "dacomatkhau1") == "")
accounts.set_status("minh", accounts.ACTIVE)

before = time.time()
first = invites.create("lan")
tok1 = token_of(first)
check("1. the link is /invite#<token>", first["url_path"] == "/invite#" + tok1 and invites.well_formed(tok1))
check("1. valid about 7 days", abs(first["expires"] - before - 7 * 86400) < 60)
raw = invites.path().read_text(encoding="utf-8")
check("1. the raw token is never stored", tok1 not in raw and invites._hash(tok1) in raw)
if os.name != "nt":
    check("1. the store is private to the server user", stat.S_IMODE(invites.path().stat().st_mode) == 0o600)
check("1. engines may not read the store", secret_guard.check_text(f"cat {invites.path()}") == ".invites.json")
check("1. logged without the token", events("invite_created") and tok1 not in json.dumps(log_rows()))
second = invites.create("lan")
tok2 = token_of(second)
check("1. a newer link replaces the earlier one", len(json.loads(invites.path().read_text())["invites"]) == 1)
check("1. pending shows it without the token", invites.pending("lan") and "hash" not in invites.pending("lan")
      and tok2 not in json.dumps(invites.pending("lan")))

# 2. the page and the guard
cl = TestClient(main.app)
page = cl.get(second["url_path"])        # the client drops the fragment, as a browser does
check("2. GET /invite serves the page signed out", page.status_code == 200 and 'id="spHost"' in page.text)
check("2. ... no-referrer, no-store, no framing", page.headers.get("referrer-policy") == "no-referrer"
      and "no-store" in page.headers.get("cache-control", "") and page.headers.get("x-frame-options") == "DENY"
      and "frame-ancestors 'none'" in page.headers.get("content-security-policy", ""))
check("2. the page never carries a token", tok2 not in page.text)
check("2. the path form /invite/<token> does not exist", cl.get("/invite/" + tok2).status_code in (401, 404))
check("2. the two invite paths are public to the guard, exactly",
      "/invite" in main._AUTH_PUBLIC_EXACT and "/invite/redeem" in main._AUTH_PUBLIC_EXACT
      and not any(p.startswith("/invite") for p in main._AUTH_PUBLIC_PREFIX))
check("2. route classes", access.route_class("GET", "/invite") == "public"
      and access.route_class("POST", "/invite/redeem") == "public" and access.route_class("POST", "/me/password") == "member"
      and "GET /invite/{token}" not in access.table())
import voice_privacy  # noqa: E402
check("2. the access log masks a token in the path", voice_privacy.masked_target("/invite/" + tok2) == "/invite/-")

# 3. redeem
fresh_limits()
r = redeem(tok1)
check("3. the replaced link does not work", r.status_code == 400 and not r.json().get("ok"))
generic = r.json().get("error")
r = redeem(tok2, "ngan")
check("3. a weak password is refused", r.status_code == 400 and r.json().get("code") == "weak_password")
check("3. ... without using the link up", invites.pending("lan") is not None)
browser = TestClient(main.app)
r = redeem(tok2, client=browser)
check("3. a good password: ok and signed in", r.status_code == 200 and r.json().get("ok")
      and c.session_user(browser.cookies.get("javis_session")) == "lan", r.text)
check("3. the password works for sign-in", accounts.sign_in("lan", "minh-rieng-123") == "lan")
check("3. not a temporary password", not accounts.must_change_password("lan"))
check("3. the signed-in browser reaches its routes", browser.get("/me/prefs").status_code == 200)
check("3. the link is used up", invites.pending("lan") is None)
r = redeem(tok2, "khac-han-123")
check("3. a second use gets the same answer", r.status_code == 400 and r.json().get("error") == generic
      and accounts.sign_in("lan", "minh-rieng-123") == "lan")
check("3. logged: redeemed and refused", events("invite_redeemed") and events("invite_refused"))
check("3. the log never holds a token or a password",
      not any(x in json.dumps(log_rows()) for x in (tok1, tok2, "minh-rieng", "khac-han")))
r = redeem("not-a-token")
check("3. a malformed token: the same answer", r.json().get("error") == generic)
r = TestClient(main.app).post("/invite/redeem", content=b"garbage", headers={"content-type": "application/json"})
check("3. a broken body: the same answer", r.status_code == 400 and r.json().get("error") == generic)

# Expired
fresh_limits()
accounts.create("hoa", "Hoa")
made = invites.create("hoa")
rows = json.loads(invites.path().read_text())
rows["invites"][0]["expires"] = time.time() - 1
invites.path().write_text(json.dumps(rows))
r = redeem(token_of(made))
check("3. an expired link: the same answer", r.status_code == 400 and r.json().get("error") == generic)
check("3. ... it is deleted and logged", invites.pending("hoa") is None and events("invite_expired"))
check("3. ... and no password was set", not accounts.get("hoa")["has_password"])

# Removed, and made again under the same id
fresh_limits()
made = invites.create("hoa")
saved = invites.path().read_text()
accounts.remove("hoa")
check("3. removing the account drops its links", invites.pending("hoa") is None)
time.sleep(0.01)
accounts.create("hoa", "Hoa moi")
invites.path().write_text(saved)            # as if the old link were still in the store
r = redeem(token_of(made))
check("3. a link of a removed id does not open the account made again", r.status_code == 400
      and r.json().get("error") == generic and not accounts.get("hoa")["has_password"])
check("3. ... logged as made again", any(e.get("detail") == "account made again" for e in events("invite_refused")))

# Has a password now, locked
fresh_limits()
made = invites.create("hoa")
accounts.set_password("hoa", "dat-tu-noi-khac")
r = redeem(token_of(made))
check("3. an account given a password meanwhile: the same answer", r.json().get("error") == generic
      and accounts.sign_in("hoa", "dat-tu-noi-khac") == "hoa")
accounts.create("tuan", "Tuan")
made = invites.create("tuan")
accounts.set_status("tuan", accounts.LOCKED)
r = redeem(token_of(made))
check("3. a locked account: the same answer", r.json().get("error") == generic and not accounts.get("tuan")["has_password"])
check("3. locking took the link back", invites.pending("tuan") is None
      and any("locked" in (e.get("detail") or "") for e in events("invite_revoked")))
accounts.set_status("tuan", accounts.ACTIVE)
fresh_limits()
r = redeem(token_of(made), "tuan-rieng-123")
check("3. reopened, the old link stays dead", r.status_code == 400 and not accounts.get("tuan")["has_password"])
made = invites.create("tuan")
r = redeem(token_of(made), "tuan-rieng-123")
check("3. a new link works", r.status_code == 200 and accounts.sign_in("tuan", "tuan-rieng-123") == "tuan")

# Removed while redeeming (the account goes between the check and the write): a link that does not work, not a 500.
fresh_limits()
accounts.create("vy", "Vy")
made = invites.create("vy")
_real_set = accounts.set_password


def _gone(*a, **k):
    raise accounts.AccountError("unknown")


accounts.set_password = _gone
try:
    r = redeem(token_of(made), "vy-rieng-1234")
finally:
    accounts.set_password = _real_set
check("3. removed while redeeming: the same answer, no 500", r.status_code == 400 and r.json().get("error") == generic,
      r.text)

# 4. limits
fresh_limits()
accounts.create("an", "An")
good = invites.create("an")
for _ in range(main._LOGIN_MAX_FAILS):
    redeem("y" * 43)
r = redeem(token_of(good), "an-rieng-1234")
check("4. too many wrong tokens from one address: 429", r.status_code == 429)
check("4. ... even with a good token, which stays unused", invites.pending("an") is not None)
fresh_limits()
for _ in range(invites.NETWORK_MAX_FAILS):
    invites.note_failure(security_log.network_of("testclient") or "testclient")
check("4. too many failures from the caller's network pause it", invites.network_blocked(
    security_log.network_of("testclient") or "testclient"))
r = redeem(token_of(good), "an-rieng-1234")
check("4. ... so its redeem is refused, the link unused", r.status_code == 429 and invites.pending("an") is not None)
check("4. another network is not paused", not invites.network_blocked("203.0.113.0/24"))
fresh_limits()
alerts_before = len(events("invite_failures"))
spread = [security_log.network_of(f"10.{i}.7.1") for i in range(invites.ALERT_FAILS + 5)]   # one each, many networks
for net in spread:
    invites.note_failure(net)
check("4. failures from every network together raise one alert", len(events("invite_failures")) == alerts_before + 1)
check("4. ... at alert level", security_log.level_of("invite_failures") == "alert")
check("4. ... and pause none of those networks", not any(invites.network_blocked(n) for n in spread))
# Old entries are pruned: a pause that ran out and a failure list past the window go at the next failure.
fresh_limits()
invites._network_paused["192.0.2.0/24"] = time.time() - 1
invites._network_fails["198.18.0.0/24"] = invites.deque([time.time() - invites.WINDOW - 5])
invites.note_failure("203.0.113.0/24")
check("4. a pause that ran out is pruned", "192.0.2.0/24" not in invites._network_paused)
check("4. a failure list past the window is pruned", "198.18.0.0/24" not in invites._network_fails)
check("4. the current network's failure stays", len(invites._network_fails.get("203.0.113.0/24", ())) == 1)
fresh_limits()
now = time.time()
for i in range(invites._MAX_TRACKED + 10):
    invites._network_paused[f"pause-{i}"] = now + 600
    invites._network_fails[f"fail-{i}"] = invites.deque([now])
invites.note_failure("203.0.113.0/24")
check("4. both stores stay bounded under a flood of networks",
      len(invites._network_paused) <= invites._MAX_TRACKED and len(invites._network_fails) <= invites._MAX_TRACKED)
check("4. ... and keep the newest entries", "203.0.113.0/24" in invites._network_fails
      and f"pause-{invites._MAX_TRACKED + 9}" in invites._network_paused)
fresh_limits()
r = redeem(token_of(good), "an-rieng-1234")
check("4. a good link still works for everyone", r.status_code == 200, r.text)
check("4. token comparison is constant-time over every stored hash",
      "compare_digest" in (SERVER / "invites.py").read_text(encoding="utf-8"))

# 5. reset
fresh_limits()
signed = TestClient(main.app)
signed.post("/auth/login", data={"username": "minh", "password": "dacomatkhau1"})
minh_tok = signed.cookies.get("javis_session")
check("5. minh is signed in", c.session_user(minh_tok) == "minh")
made = invites.create("minh", reset=True)
check("5. reset: the old password stops working at once", accounts.sign_in("minh", "dacomatkhau1") == ""
      and not accounts.get("minh")["has_password"])
check("5. reset: the sessions end at once", not c.valid_session(minh_tok))
check("5. the link is marked as a reset", made["reset"] and invites.pending("minh")["reset"])
r = redeem(token_of(made), "minh-moi-2026")
check("5. the link sets the new password", r.status_code == 200 and accounts.sign_in("minh", "minh-moi-2026") == "minh")

# 6. revoke, owner
accounts.create("binh", "Binh")
made = invites.create("binh")
check("6. revoke takes the link back", invites.revoke("binh") == 1 and invites.pending("binh") is None)
check("6. ... logged", events("invite_revoked"))
r = redeem(token_of(made), "binh-rieng-123")
check("6. a revoked link does not work", r.status_code == 400)
owner = TestClient(main.app)
r = owner.post("/auth/login", data={"username": "admin", "password": "matkhau123"})
check("6. the owner signs in as before", r.status_code == 200 and "must_change_password" not in r.json())
check("6. the owner reaches owner routes", owner.get("/brains").status_code == 200)
check("6. the owner's session can open an invite page and stays the owner",
      owner.get("/invite").status_code == 200 and owner.get("/auth/status").json()["user"] == "owner")

# 7. D12
fresh_limits()
made = invites.create("binh")
access.clear_provider()
client = TestClient(main.app)
r = redeem(token_of(made), "binh-rieng-123", client=client)
check("7. no provider: the password is set but the account is paused", r.status_code == 403 and r.json().get("paused")
      and accounts.get("binh")["has_password"])
check("7. ... and no session is given", not client.cookies.get("javis_session"))
access.set_provider(lambda q: True, "test")

# 8. unreadable store
accounts.create("cuong", "Cuong")
made = invites.create("cuong")
invites.path().write_text("{not json", encoding="utf-8")
fresh_limits()
r = redeem(token_of(made), "cuong-rieng-123")
check("8. an unreadable store holds no valid link", r.status_code == 400 and not accounts.get("cuong")["has_password"])
again = invites.create("cuong")
check("8. a new link can be made over it", invites.pending("cuong") is not None and invites.well_formed(token_of(again)))

if _fails:
    raise SystemExit(f"\nFAIL {len(_fails)} test: {_fails}")
print("\nALL OK")
