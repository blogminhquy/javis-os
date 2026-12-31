"""Whose page it is, for what a browser keeps of its chats (2026-12-31, dashboard/chat-cache.js "Whose copies").

    python tests/run.py copies_per_account

A new staff member opened an invite link in a browser where the owner was still signed in: the dashboard drew the
owner's last chat from the browser's own storage. The browser half is tests/js/test_copies_per_account.js; here is
what the server tells it.

Contract:
1. The page says whose it is (`account` in the javis-fresh block) and /auth/status says the same: "owner", a code for
   any other account, "" for a page or an answer served to nobody. An install with sign-in off is the owner's.
2. The code is steady for one account, differs between accounts, names nobody, and differs for an id that was removed
   and given out again.
3. Every way in ends on a page with the new account: an invite link, the sign-in form, a temporary password once it is
   replaced. The answer that signs in carries the code already.
4. Signing in over another account's live session ends that session, with its notifications on this browser. The same
   account signing in again, a session on another device, a refused sign-in and a dead link leave everything alone.
5. The first word on a chat socket says whose it is, so an old page that reconnects with the new cookie sends nothing.
6. The server gives a member nothing of the owner's chat, whatever id the page asks for.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import re
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-copies-")
os.environ.pop("JAVIS_REQUIRE_LOGIN", None)

from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import invites          # noqa: E402
import main             # noqa: E402
import webpush          # noqa: E402

_fails = []
OWNER_PW, SECRET = "matkhau123", "the owner's own words"


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def page(cl):
    m = re.search(r'<script id="javis-fresh" type="application/json">(.*?)</script>', cl.get("/").text, re.S)
    return json.loads(m.group(1)).get("account") if m else None


def status(cl):
    return cl.get("/auth/status").json().get("account")


def login(cl, user, password):
    return cl.post("/auth/login", data={"username": user, "password": password})


def redeem(cl, token, password="rieng-cua-minh-1"):
    return cl.post("/invite/redeem", json={"token": token, "password": password})


def token_of(cl):
    return cl.cookies.get("javis_session") or ""


# 1. Sign-in off, seen from the machine itself.
_network = main._network_request
main._network_request = lambda request: False
local = TestClient(main.app, base_url="http://127.0.0.1")
check("1. sign-in off: the page and /auth/status are the owner's", (page(local), status(local)) == ("owner", "owner"),
      (page(local), status(local)))
main._network_request = _network

os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
c.write_settings(cfg)
access.set_provider(lambda q: True, "test")
accounts.create("lan", "Lan", password="rieng-cua-lan-1")
accounts.create("minh", "Minh", password="tam-thoi-1", must_change=True)
accounts.create("hoa", "Hoa")

out = TestClient(main.app)
check('1. nobody signed in: ""', (page(out), status(out)) == ("", ""), (page(out), status(out)))
owner = TestClient(main.app)
r = login(owner, "admin", OWNER_PW).json()
check("1. the owner signs in, and the answer says whose copies this browser keeps", (r.get("ok"), r.get("account")) == (True, "owner"), r)
check('1. the owner: "owner"', (page(owner), status(owner)) == ("owner", "owner"))
lan = TestClient(main.app)
login(lan, "lan", "rieng-cua-lan-1")
code = page(lan)
check("1. a member: a code, the same in both places", bool(re.fullmatch(r"[0-9a-f]{24}", code or "")) and status(lan) == code, code)

# 2.
again = TestClient(main.app)
login(again, "lan", "rieng-cua-lan-1")
check("2. steady for one account", page(again) == code)
check("2. another account has another", main._copies_code("minh") not in (code, "owner") and main._copies_code("hoa") != main._copies_code("minh"))
check("2. the code names nobody", "lan" not in code)
_since = accounts.since
accounts.since = lambda uid: _since(uid) + 60
check("2. an id removed and given out again is somebody else", main._copies_code("lan") != code)
accounts.since = _since

# 3 + 4. An invite link in the owner's browser.
webpush.ma_hoa = lambda *a, **k: b""       # the test's keys are not real ones
sub = lambda n: {"endpoint": f"https://push.example/{n}", "keys": {"p256dh": "x", "auth": "y"}}      # noqa: E731
subs = lambda: sorted(s["endpoint"].rsplit("/", 1)[1] for s in webpush.danh_sach_sub())     # noqa: E731
phone = TestClient(main.app)
login(phone, "admin", OWNER_PW)
webpush.dang_ky(sub("desk"), phien=main._phien_bam(token_of(owner)))
webpush.dang_ky(sub("phone"), phien=main._phien_bam(token_of(phone)))
before = token_of(owner)
r = redeem(owner, "A" * 43)
check("4. a link that does not work signs nobody out", r.status_code == 400 and c.valid_session(before) and subs() == ["desk", "phone"])
link = invites.create("hoa")["url_path"].split("#", 1)[1]
r = redeem(owner, link)
check("3. the answer of an invite link says whose copies the browser keeps now",
      r.json().get("ok") is True and r.json().get("account") == main._copies_code("hoa"), r.text)
check("3. and the page that follows is hers", page(owner) == main._copies_code("hoa") == status(owner))
check("4. the owner's session on this browser is over", token_of(owner) != before and not c.valid_session(before))
check("4. with its notifications here; the owner's phone keeps both", subs() == ["phone"] and c.valid_session(token_of(phone)), subs())

# The sign-in form.
desk = TestClient(main.app)
login(desk, "admin", OWNER_PW)
before = token_of(desk)
check("4. a wrong password signs nobody out", login(desk, "lan", "sai-mat-khau").status_code >= 400 and c.valid_session(before))
r = login(desk, "lan", "rieng-cua-lan-1").json()
check("3. the sign-in form: the answer and the page are the new account's", r.get("account") == page(desk) == code, r)
check("4. ... and the session before is over", not c.valid_session(before))
before = token_of(desk)
login(desk, "lan", "rieng-cua-lan-1")
check("4. the same account signing in again ends nothing", c.valid_session(before) and page(desk) == code)
before = token_of(desk)
r = login(desk, "minh", "tam-thoi-1").json()
check("3. a temporary password says whose it is too", r.get("must_change_password") is True and r.get("account") == main._copies_code("minh"), r)
check("4. one member over another", not c.valid_session(before) and c.valid_session(token_of(again)))
check("3. a temporary password: the page to set one's own, which draws no dashboard", page(desk) is None)
r = desk.post("/me/password", json={"current_password": "tam-thoi-1", "password": "rieng-cua-minh-9"})
check("3. ... then the page is the new account's", r.json().get("ok") is True and page(desk) == main._copies_code("minh"), r.text)
login(desk, "admin", OWNER_PW)
check("3. the owner after a member", page(desk) == "owner" == status(desk))

# 5.
def hello(cl):
    with cl.websocket_connect("/ws", headers={"host": "testserver", "origin": "http://testserver"}) as ws:
        first = ws.receive_json()
        return first.get("type"), first.get("account")


check("5. the owner's socket", hello(desk) == ("hello", "owner"))
check("5. a member's socket", hello(lan) == ("hello", code))

# 6.
store = main.get_store()
sid = store.create_session(brain="brain", engine="", channel="web", user_id="owner", title="Owner only")
store.append_message(sid, "user", SECRET)
check("6. (the owner reads it)", SECRET in desk.get(f"/sessions/{sid}").text)
asked = [lan.get("/me/sessions"), lan.get(f"/me/sessions/{sid}"), lan.get(f"/me/sessions/{sid}/messages"), lan.get(f"/sessions/{sid}"),
         lan.get("/sessions")]
check("6. a member gets nothing of the owner's chat", all(SECRET not in r.text and "Owner only" not in r.text for r in asked)
      and all(r.status_code >= 400 for r in asked[1:]), [r.status_code for r in asked])
access.clear_provider()

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL PASS")
