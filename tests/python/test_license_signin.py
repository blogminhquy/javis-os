"""Paid Store packs: sign in with the purchase email and a 6-digit code (2026-12-22).

    python tests/run.py license_signin

No network (the outbound call goes to an httpx.MockTransport), no real settings (a temp STATE_DIR). Contract:
1. The four routes are owner only (session and route_access.json); without a session nothing goes out.
2. What the owner typed is checked before any call: the email shape, six digits, the move token and the nonce; a body
   that is not a JSON object is a 400.
3. Calls go to https://api.javisos.com/api/activate/<step> and nowhere else, with this install's id, the screen language
   on start and the app version on verify; a redirect is not followed.
4. A success saves the token exactly where the JB key goes (packs.tokens["api.javisos.com"], encrypted at rest) and
   answers {ok, product, paid_until, seats}. No route ever returns the token: not the sign-in routes, not the token list,
   not the Store list, not GET /settings. A token that is not the contract's shape is not saved.
5. Every cloud answer becomes one kind: other_machine (last_seen, moves_left, move_token), move_limit (next_move_at),
   wrong_code, code_expired, too_many_tries, no_plan, ended, locked; anything else "failed" ("link_expired" on a handoff);
   no answer, a 5xx, a page that is not JSON or a redirect "network"; a 429 "throttled".
6. A local limit: 5 code mails in 15 minutes, then 429 "throttled" without a call; free again once the window passes.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-license-signin-")

import httpx                               # noqa: E402
from fastapi import FastAPI                # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import config as cfgmod                    # noqa: E402
import install_ping                        # noqa: E402
import license_signin                      # noqa: E402
import localefmt                           # noqa: E402
import packs_fetch                         # noqa: E402
import packs_store                         # noqa: E402
from routes import packs as packs_routes   # noqa: E402

_fails = []
TOKEN = "JM-" + "Ab1_-" * 8 + "xyz"
assert len(TOKEN) == 46
EMAIL = "lan@congtymau.vn"
MOVE = "MoveTok_0123456789abcdef"
NONCE = "N0nce_abcdefghijklmnopqrstuvwxyz0123456789AB"


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- the fake cloud ----
SEEN = []
REPLY = {}


def handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content.decode("utf-8") or "{}")
    SEEN.append((str(request.url), body))
    step = request.url.path.rsplit("/", 1)[-1]
    r = REPLY.get(step, (200, {"ok": True}))
    if callable(r):
        return r(request)
    status, data = r
    if isinstance(data, (dict, list)):
        return httpx.Response(status, json=data)
    return httpx.Response(status, content=str(data).encode("utf-8"), headers={"content-type": "text/html"})


license_signin._TRANSPORT = httpx.MockTransport(handler)

SESSION = {"ok": True}


async def fake_lay(lam_moi=False):
    return {"ok": True, "stale": False, "fetched_at": 0, "store": {}, "url": "https://git.javisos.com/x/index.json",
            "packs": [packs_store._lam_sach({"id": "javis.business", "version": "1.0.0",
                                             "download": {"url": "https://api.javisos.com/api/packs/javis.business/1.0.0.zip",
                                                          "sha256": "a" * 64},
                                             "paid": {"product": "javis.business", "buy_url": "https://my.javisos.com/buy"}})]}


packs_store.lay = fake_lay
packs_routes._connector_cua_app = lambda: []
packs_routes._id_app_dang_cap = lambda: set()
app = FastAPI()
packs_routes.register(app, packs_routes.PacksDeps(co_phien=lambda r: SESSION["ok"], lam_moi_hub=lambda: None,
                                                  brain_root=lambda b: ""))
client = TestClient(app)
IID = install_ping.install_id()
BODIES = []


def post(step, body):
    r = client.post("/packs/license-signin/" + step, json=body)
    BODIES.append(r.text)
    return r


def reset():
    SEEN.clear()
    REPLY.clear()
    license_signin.reset_throttle()


# ---- 1. owner only ----
SESSION["ok"] = False
for step, body in (("start", {"email": EMAIL}), ("verify", {"email": EMAIL, "code": "482913"}),
                   ("move", {"move_token": MOVE}), ("handoff", {"nonce": NONCE})):
    r = post(step, body)
    check(f"1. {step}: no owner session, refused", r.status_code == 401, (r.status_code, r.text))
check("1. ...and nothing went out", SEEN == [])
SESSION["ok"] = True
table = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
for step in ("start", "verify", "move", "handoff"):
    check(f"1. POST /packs/license-signin/{step} is declared owner", table.get(f"POST /packs/license-signin/{step}") == "owner")

# ---- 2. input checked before any call ----
reset()
for bad in ("", "lan", "lan@", "@x.vn", "lan@x", "lan x@y.vn", "lan@x..vn", "<a>@x.vn", "a@b.vn\nx@y.vn", "a" * 65 + "@x.vn",
            "lan@" + "x" * 250 + ".vn", 7, None, ["lan@x.vn"]):
    r = post("start", {"email": bad})
    check(f"2. start refuses email {bad!r}", r.status_code == 400 and r.json() == {"ok": False, "kind": "bad_email"}, r.text)
check("2. an apostrophe in the name part is fine", license_signin.normalize_email("O'Brien@company.com") == "o'brien@company.com")
for bad in ("", "12345", "1234567", "12345a", "١٢٣٤٥٦", "12 34 5", None, 123456):
    r = post("verify", {"email": EMAIL, "code": bad})
    check(f"2. verify refuses code {bad!r}", r.status_code == 400 and r.json().get("kind") == "bad_code", r.text)
r = post("verify", {"email": "nope", "code": "482913"})
check("2. verify refuses a bad email too", r.status_code == 400 and r.json().get("kind") == "bad_email")
for bad in ("", "short", "has space in it 12345", "a/b+c=0123456789abcdef", "x" * 129, None):
    r = post("move", {"move_token": bad})
    check(f"2. move refuses token {bad!r}", r.status_code == 400 and r.json().get("kind") == "bad_token", r.text)
    r = post("handoff", {"nonce": bad})
    check(f"2. handoff refuses nonce {bad!r}", r.status_code == 400 and r.json().get("kind") == "bad_token", r.text)
for raw in ("not json", "[1]", "\"x\""):
    r = client.post("/packs/license-signin/start", content=raw, headers={"Content-Type": "application/json"})
    check(f"2. a body that is not an object is a 400: {raw}", r.status_code == 400 and r.json().get("kind") == "bad_request")
check("2. nothing went out for any of them", SEEN == [], SEEN)
check("2. spaces in a code are dropped", license_signin.normalize_code(" 482 913 ") == "482913")

# ---- 3. one host, the right fields ----
reset()
token_lang = localefmt.dat_ngon_ngu_yeu_cau("vi")
r = post("start", {"email": "  Lan@CongTyMau.VN "})
localefmt.bo_ngon_ngu_yeu_cau(token_lang)
check("3. start answers ok", r.status_code == 200 and r.json() == {"ok": True}, r.text)
check("3. start goes to api.javisos.com/api/activate/start", [u for u, _ in SEEN] == ["https://api.javisos.com/api/activate/start"], SEEN)
check("3. ...with the email in one form, the install id and the language",
      SEEN and SEEN[0][1] == {"email": EMAIL, "install_id": IID, "lang": "vi"}, SEEN)
for ui, want in (("en", "en"), ("vi", "vi")):
    t = localefmt.dat_ngon_ngu_yeu_cau(ui)
    got_lang = license_signin._lang()
    localefmt.bo_ngon_ngu_yeu_cau(t)
    check(f"3. a {ui} screen sends lang {want}", got_lang == want, got_lang)
check("3. the base address is fixed", license_signin.BASE_URL == "https://api.javisos.com/api/activate/"
      and license_signin.CLOUD_HOST == packs_fetch.CLOUD_HOST)
reset()
REPLY["start"] = lambda req: httpx.Response(307, headers={"location": "https://evil.example/api/activate/start"})
r = post("start", {"email": EMAIL})
check("3. a redirect is not followed", len(SEEN) == 1 and r.status_code == 502 and r.json().get("kind") == "network", (SEEN, r.text))
src = (SERVER / "license_signin.py").read_text(encoding="utf-8")
import re  # noqa: E402
hosts = set(re.findall(r"https://([A-Za-z0-9.-]+)", src))
check("3. no other host in the module", hosts == {"api.javisos.com"} and "follow_redirects=False" in src, hosts)

# ---- 4. success: saved where the key goes, never returned ----
reset()
REPLY["verify"] = (200, {"ok": True, "token": TOKEN, "product": "javis.business", "paid_until": 1797900000, "seats": 10})
r = post("verify", {"email": EMAIL, "code": "482913"})
check("4. verify answers the plan only", r.status_code == 200 and r.json() == {
    "ok": True, "product": "javis.business", "paid_until": 1797900000, "seats": 10}, r.text)
check("4. verify sends email, code, install id and version", SEEN and SEEN[0][1] == {
    "email": EMAIL, "code": "482913", "install_id": IID, "version": install_ping.app_version()}, SEEN)
tokens = (cfgmod.read_settings().get("packs") or {}).get("tokens") or {}
check("4. the token is saved as the Store token of api.javisos.com only", tokens == {"api.javisos.com": TOKEN}, tokens)
check("4. ...the same place the key form uses", packs_fetch.cloud_code() == TOKEN)
check("4. encrypted at rest", TOKEN not in cfgmod.SETTINGS_PATH.read_text(encoding="utf-8"))
check("4. the token list names the host, never the token", client.get("/packs/token").json() == {"hosts": ["api.javisos.com"]})
store = client.get("/packs/store")
check("4. the Store list says a code is saved, never which", store.json().get("license") == {"code_saved": True}
      and TOKEN not in store.text)

for step, body in (("move", {"move_token": MOVE}), ("handoff", {"nonce": NONCE})):
    reset()
    packs_fetch.save_cloud_code("")
    REPLY[step] = (200, {"ok": True, "token": TOKEN, "product": "javis.business", "paid_until": 1797900000, "seats": 3})
    r = post(step, body)
    check(f"4. {step} success saves the token and answers the plan", r.json() == {
        "ok": True, "product": "javis.business", "paid_until": 1797900000, "seats": 3} and packs_fetch.cloud_code() == TOKEN, r.text)
    want = dict(body, install_id=IID)
    check(f"4. {step} sends its field and the install id", SEEN and SEEN[0][1] == want
          and SEEN[0][0] == "https://api.javisos.com/api/activate/" + step, SEEN)

for bad_token in ("JB-AB12-CD34", "JM-short", TOKEN + "x", 12, None):
    reset()
    packs_fetch.save_cloud_code("")
    REPLY["verify"] = (200, {"ok": True, "token": bad_token, "product": "javis.business"})
    r = post("verify", {"email": EMAIL, "code": "482913"})
    check(f"4. a token of another shape is not saved: {bad_token!r}", r.json().get("kind") == "network"
          and packs_fetch.cloud_code() == "", r.text)
reset()
REPLY["verify"] = (200, {"ok": True, "token": TOKEN, "product": "Bad Product!"})
check("4. a bad product name is not saved either", post("verify", {"email": EMAIL, "code": "482913"}).json().get("kind") == "network"
      and packs_fetch.cloud_code() == "")

# ---- 5. error mapping ----
cases = [
    ("verify", (200, {"ok": False, "error": "other_machine", "last_seen": 1797800000, "moves_left": 2, "move_token": MOVE}),
     200, {"ok": False, "kind": "other_machine", "last_seen": 1797800000, "moves_left": 2, "move_token": MOVE}),
    ("handoff", (200, {"ok": False, "error": "other_machine", "last_seen": 5, "moves_left": 0, "move_token": MOVE}),
     200, {"ok": False, "kind": "other_machine", "last_seen": 5, "moves_left": 0, "move_token": MOVE}),
    ("verify", (200, {"ok": False, "error": "other_machine", "move_token": "bad token"}), 502, {"ok": False, "kind": "network"}),
    ("move", (200, {"ok": False, "error": "move_limit", "next_move_at": 1797900000}), 200,
     {"ok": False, "kind": "move_limit", "next_move_at": 1797900000}),
    ("handoff", (400, {"ok": False, "error": "bad_nonce"}), 200, {"ok": False, "kind": "link_expired"}),
    ("verify", (400, {"ok": False, "error": "something_new"}), 200, {"ok": False, "kind": "failed"}),
    ("verify", (500, {"ok": False}), 502, {"ok": False, "kind": "network"}),
    ("verify", (200, "<html>maintenance</html>"), 502, {"ok": False, "kind": "network"}),
    ("verify", (200, [1, 2]), 502, {"ok": False, "kind": "network"}),
    ("start", (429, {"ok": False, "error": "rate_limited"}), 429, {"ok": False, "kind": "throttled"}),
]
for kind in ("wrong_code", "code_expired", "too_many_tries", "no_plan", "ended", "locked"):
    cases.append(("verify", (400, {"ok": False, "error": kind}), 200, {"ok": False, "kind": kind}))
for step, reply, status, want in cases:
    reset()
    packs_fetch.save_cloud_code("")
    REPLY[step] = reply
    body = {"start": {"email": EMAIL}, "verify": {"email": EMAIL, "code": "482913"}, "move": {"move_token": MOVE},
            "handoff": {"nonce": NONCE}}[step]
    r = post(step, body)
    check(f"5. {step} {reply[1] if not isinstance(reply[1], str) else 'html'} -> {want['kind']}",
          r.status_code == status and r.json() == want and packs_fetch.cloud_code() == "", (r.status_code, r.text))
reset()


def boom(request):
    raise httpx.ConnectTimeout("timed out", request=request)


REPLY["verify"] = boom
r = post("verify", {"email": EMAIL, "code": "482913"})
check("5. no answer reads network", r.status_code == 502 and r.json() == {"ok": False, "kind": "network"}, r.text)
check("5. the timeout is short", license_signin.TIMEOUT <= 10)

# ---- 5b. a gift code goes along with both calls (2026-12-31) ----
GIFT = "JAVIS-ABCD-EFGH-2345"
for raw in (GIFT, "javis abcd efgh 2345", " abcdefgh2345 ", "JAVISABCDEFGH2345"):
    check(f"5b. one written form: {raw!r}", license_signin.normalize_gift(raw) == GIFT, license_signin.normalize_gift(raw))
for bad in ("JB-AB12-CD34", "JAVIS-ABCD-EFGH", "JAVIS-ABCD-EFGH-1234", "x" * 61, 12, None, ["a"]):
    check(f"5b. not a gift code: {bad!r}", license_signin.normalize_gift(bad) == "")
reset()
r = post("start", {"email": EMAIL, "gift": "javis abcd efgh 2345"})
check("5b. start sends the gift code in its one form", r.json() == {"ok": True} and SEEN[0][1].get("gift") == GIFT
      and SEEN[0][1].get("email") == EMAIL, (r.text, SEEN))
for result in ("used", "had", "kept", "something else", None):
    reset()
    packs_fetch.save_cloud_code("")
    REPLY["verify"] = (200, {"ok": True, "token": TOKEN, "product": "javis.business", "paid_until": 1797900000, "seats": 10,
                             "gift": result})
    r = post("verify", {"email": EMAIL, "code": "482913", "gift": GIFT})
    want = {"ok": True, "product": "javis.business", "paid_until": 1797900000, "seats": 10}
    if result in ("used", "had", "kept"):
        want["gift"] = result
    check(f"5b. verify with a gift code, answer {result!r}", r.json() == want and SEEN[0][1].get("gift") == GIFT
          and packs_fetch.cloud_code() == TOKEN, (r.text, SEEN))
for step, body in (("start", {"email": EMAIL}), ("verify", {"email": EMAIL, "code": "482913"})):
    reset()
    r = post(step, dict(body, gift="JAVIS-1234"))
    check(f"5b. {step}: a gift code of another shape is refused here", r.status_code == 400
          and r.json() == {"ok": False, "kind": "bad_gift"} and SEEN == [], (r.text, SEEN))
    reset()
    post(step, dict(body, gift=""))
    check(f"5b. {step}: an empty gift field is no gift code", SEEN and "gift" not in SEEN[0][1], SEEN)
    for kind in ("gift_wrong", "gift_off", "gift_expired", "gift_full", "gift_used", "gift_rate"):
        reset()
        packs_fetch.save_cloud_code("")
        REPLY[step] = (200, {"ok": False, "error": kind})
        r = post(step, dict(body, gift=GIFT))
        check(f"5b. {step} {kind}", r.status_code == 200 and r.json() == {"ok": False, "kind": kind}
              and packs_fetch.cloud_code() == "", r.text)

# ---- 6. local limit ----
reset()
codes = [post("start", {"email": EMAIL}).status_code for _ in range(6)]
check("6. five code mails go out, the sixth waits", codes == [200] * 5 + [429] and len(SEEN) == 5, (codes, len(SEEN)))
r = post("start", {"email": EMAIL})
check("6. the wait is said with a kind and seconds", r.json().get("kind") == "throttled" and 0 < r.json().get("retry_after", 0) <= 900, r.text)
check("6. once the window has passed it is free again", license_signin.throttle("start", now=10 ** 12) == 0)
reset()
for _ in range(license_signin.OTHER_LIMIT):
    post("verify", {"email": EMAIL, "code": "482913"})
r = post("verify", {"email": EMAIL, "code": "482913"})
check("6. verify, move and handoff share a wider limit", r.status_code == 429 and len(SEEN) == license_signin.OTHER_LIMIT)
check("6. limits: 5 code mails and 20 tries in 15 minutes", license_signin.START_LIMIT == 5 and license_signin.WINDOW == 900)

# ---- the token never left in any answer ----
check("no route answer ever held the token", all(TOKEN not in b for b in BODIES))

# ---- GET /settings (main registers the routes again with its own session check, so this comes last) ----
packs_fetch.save_cloud_code(TOKEN)
import main  # noqa: E402
got = main.settings_get()
check("4. GET /settings carries no token", TOKEN not in json.dumps(got, ensure_ascii=False, default=str))
check("4. ...and the token is still saved afterwards", packs_fetch.cloud_code() == TOKEN)
packs_fetch.save_cloud_code("")

print()
if _fails:
    print(f"FAIL - test_license_signin: {len(_fails)}: " + "; ".join(_fails))
    raise SystemExit(1)
print("OK - test_license_signin")
