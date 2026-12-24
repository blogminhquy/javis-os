"""Paid Store packs: the catalog marks them, the owner saves one activation code, the fetcher sends it to one host.

    python tests/run.py paid_packs

No network, no real settings (a temp STATE_DIR). Contract (2026-12-22):
1. Sanitizer: `paid` keeps `product` and a Buy link that is https on my.javisos.com exactly; any other link is dropped
   (the card keeps Enter code), so is one that already carries `install`, `return` or a key twice; a bad product
   drops `paid`, unknown keys never pass, a free pack has `paid: {}`.
2. Saving the code: owner session only, the code in the form JB-XXXX-XXXX, stored as the token of api.javisos.com and
   of no other host, never sent back to the browser (not by the save route, not by the token list, not by the Store
   list, which only says `license.code_saved`, not by GET /settings); "" clears it; a body that is not an object is a
   400. The route is declared "owner".
3. The fetcher sends `Authorization: Bearer <code>` to api.javisos.com only, and drops it on a redirect to another host.
4. A 401 or 403 from api.javisos.com reads "missing", "wrong" or "refused" with words the owner can act on, is not asked
   again without the code, and the install route passes `license` on to the page. No answer from api.javisos.com is ever
   asked again without the code; a 404 there says the version is not on the server.
5. `ctx.cloud_code()` gives the saved code to a bundled or pack plugin, "" once cleared, and refuses a brain plugin.
6. The locked "Staff" item says `store: true` when the catalog sells the pack from its card.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-paid-packs-")

from fastapi import FastAPI                # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import config as cfgmod                    # noqa: E402
import packs_fetch                         # noqa: E402
import packs_store                         # noqa: E402
import plugins_host                        # noqa: E402
from routes import packs as packs_routes   # noqa: E402

_fails = []
CODE = "JB-AB12-CD34"


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. sanitizer ----
base = {"id": "javis.business", "version": "1.0.0",
        "download": {"url": "https://api.javisos.com/api/packs/javis.business/1.0.0.zip", "sha256": "a" * 64}}
good = packs_store._lam_sach(dict(base, paid={"product": "javis.business",
                                               "buy_url": "https://my.javisos.com/buy?product=javis.business",
                                               "price": 1, "script": "x"}))
check("1. paid keeps product and the shop link", good["paid"] == {
    "product": "javis.business", "buy_url": "https://my.javisos.com/buy?product=javis.business"}, good["paid"])
for bad in ("http://my.javisos.com/buy", "https://evil.example/buy", "https://my.javisos.com.evil.example/buy",
            "https://x@my.javisos.com/buy", "https://my.javisos.com:8443/buy", "https://javisos.com/buy",
            "https://my.javisos.com/buy\"onclick", "https://my.javisos.com/buy#x", "javascript:alert(1)", 7):
    got = packs_store._lam_sach(dict(base, paid={"product": "javis.business", "buy_url": bad}))["paid"]
    check(f"1. a bad Buy link is dropped: {bad!r}", got == {"product": "javis.business", "buy_url": ""}, got)
for hijack in ("https://my.javisos.com/buy?install=0123456789abcdef0123456789abcdef",
               "https://my.javisos.com/buy?product=a&return=https://evil.example/",
               "https://my.javisos.com/buy?product=a&product=b", "https://MY.javisos.com/buy?Return=x&return=y"):
    got = packs_store._lam_sach(dict(base, paid={"product": "javis.business", "buy_url": hijack}))["paid"]
    check(f"1. a link carrying install/return or a repeated key is dropped: {hijack}", got["buy_url"] == "", got)
check("1. an upper-case shop host is still the shop",
      packs_store._buy_url("https://MY.JAVISOS.COM/buy?product=x") == "https://MY.JAVISOS.COM/buy?product=x")
check("1. a bad product drops paid", packs_store._lam_sach(dict(base, paid={"product": "Bad Name!"}))["paid"] == {})
check("1. a free pack has paid {}", packs_store._lam_sach(base)["paid"] == {})
check("1. paid that is not an object is {}", packs_store._lam_sach(dict(base, paid="yes"))["paid"] == {})

# ---- code form ----
check("normalize: lower case and spaces", packs_fetch.normalize_code(" jb-ab12-cd34 ") == CODE)
for bad in ("JB-AB12", "XX-AB12-CD34", "JB-AB12-CD345", "JB-AB1!-CD34", "", None):
    check(f"normalize refuses {bad!r}", packs_fetch.normalize_code(bad) == "")

# ---- 2. save and clear through the routes ----
SESSION = {"ok": True}


async def fake_lay(lam_moi=False):
    return {"ok": True, "stale": False, "fetched_at": 0, "store": {}, "url": "https://git.javisos.com/x/index.json",
            "packs": [dict(packs_store._lam_sach(dict(base, paid={"product": "javis.business",
                                                                  "buy_url": "https://my.javisos.com/buy"})))]}


packs_store.lay = fake_lay
packs_routes._connector_cua_app = lambda: []
packs_routes._id_app_dang_cap = lambda: set()
app = FastAPI()
packs_routes.register(app, packs_routes.PacksDeps(co_phien=lambda r: SESSION["ok"], lam_moi_hub=lambda: None,
                                                  brain_root=lambda b: ""))
client = TestClient(app)

SESSION["ok"] = False
r = client.post("/packs/license-code", json={"code": CODE})
check("2. no owner session: refused", r.status_code == 401 and not packs_fetch.cloud_code(), r.text)
SESSION["ok"] = True
for bad_body in ("not json", "[1, 2]", "\"JB-AB12-CD34\""):
    r = client.post("/packs/license-code", content=bad_body, headers={"Content-Type": "application/json"})
    check(f"2. a body that is not an object is a 400: {bad_body}", r.status_code == 400, (r.status_code, r.text))
r = client.post("/packs/license-code", json={"code": "JB-12"})
check("2. a wrong form is refused before saving", r.status_code == 400 and not packs_fetch.cloud_code())
r = client.post("/packs/license-code", json={"code": CODE.lower()})
check("2. saved", r.status_code == 200 and r.json() == {"ok": True, "code_saved": True}, r.text)
check("2. ...and the answer never holds the code", CODE not in r.text and CODE.lower() not in r.text)
tokens = (cfgmod.read_settings().get("packs") or {}).get("tokens") or {}
check("2. stored as the token of api.javisos.com only", tokens == {"api.javisos.com": CODE}, tokens)
raw = (cfgmod.SETTINGS_PATH if hasattr(cfgmod, "SETTINGS_PATH") else None)
if raw and os.path.exists(str(raw)):
    check("2. encrypted at rest (packs.tokens.*)", CODE not in open(str(raw), encoding="utf-8").read())
r = client.get("/packs/token")
check("2. the token list names the host, never the code", r.json() == {"hosts": ["api.javisos.com"]} and CODE not in r.text)
r = client.get("/packs/store")
body = r.json()
check("2. the Store list says a code is saved", body.get("license") == {"code_saved": True}, body.get("license"))
check("2. ...never the code itself", CODE not in r.text)
check("2. ...and gives the install id for the Buy link", len(str(body.get("install_id") or "")) == 32, body.get("install_id"))
r = client.post("/packs/license-code", json={"code": ""})
tokens = (cfgmod.read_settings().get("packs") or {}).get("tokens") or {}
check("2. an empty code clears it", r.json() == {"ok": True, "code_saved": False} and tokens == {}, tokens)
check("2. the Store list then says none", client.get("/packs/store").json().get("license") == {"code_saved": False})
access_table = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
check("2. the route is owner only", access_table.get("POST /packs/license-code") == "owner")

# ---- 3. the header goes to api.javisos.com only ----
packs_fetch.save_cloud_code(CODE)


class _Resp:
    def __init__(self, status, body=b"", location=""):
        self.status_code, self.body = status, body
        self.headers = {"location": location} if location else {}

    async def aiter_bytes(self, n):
        yield self.body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _Client:
    seen = []
    rule = None

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def stream(self, method, url, headers=None):
        _Client.seen.append((url, dict(headers or {})))
        return _Client.rule(url, headers or {})


import httpx  # noqa: E402
_real_client = httpx.AsyncClient
httpx.AsyncClient = _Client
_check_addr = packs_fetch.kiem_dia_chi
packs_fetch.kiem_dia_chi = lambda url: "ok"     # no DNS in tests


def fetch(url):
    _Client.seen = []
    try:
        return asyncio.run(packs_fetch.tai(url)), None
    except packs_fetch.LoiTai as e:
        return None, e


ZIP = "https://api.javisos.com/api/packs/javis.business/1.0.0.zip"
_Client.rule = lambda url, h: _Resp(200, b"ZIP")
got, err = fetch(ZIP)
check("3. api.javisos.com gets the Bearer code", got == b"ZIP"
      and _Client.seen[0][1].get("Authorization") == "Bearer " + CODE, _Client.seen)
fetch("https://git.javisos.com/javis-store/raw/index.json")
check("3. the store index host gets no code", "Authorization" not in _Client.seen[0][1], _Client.seen)
fetch("https://evil.api.javisos.com/x.zip")
check("3. another host under the same name gets no code", "Authorization" not in _Client.seen[0][1], _Client.seen)
_Client.rule = lambda url, h: (_Resp(302, location="https://files.example-r2.dev/signed/x.zip")
                               if "api.javisos.com" in url else _Resp(200, b"R2"))
got, err = fetch(ZIP)
check("3. a redirect to another host drops the code", got == b"R2" and len(_Client.seen) == 2
      and "Authorization" in _Client.seen[0][1] and "Authorization" not in _Client.seen[1][1], _Client.seen)

# ---- 4. 401 and 403 ----
_Client.rule = lambda url, h: _Resp(401)
got, err = fetch(ZIP)
check("4. 401 with a code: wrong", err is not None and err.license == "wrong" and len(_Client.seen) == 1,
      (err, _Client.seen))
_Client.rule = lambda url, h: _Resp(403)
got, err = fetch(ZIP)
check("4. 403: refused, in neutral words, see my.javisos.com", err is not None and err.license == "refused"
      and "my.javisos.com" in str(err) and "hết hạn" not in str(err) and "expired" not in str(err)
      and len(_Client.seen) == 1, (err, _Client.seen))
_Client.rule = lambda url, h: _Resp(404)
got, err = fetch(ZIP)
check("4. 404 from the cloud: asked once, with the code, says the version is not there", err is not None
      and len(_Client.seen) == 1 and "Authorization" in _Client.seen[0][1]
      and ("Phiên bản" in str(err) or "version" in str(err)), (err, _Client.seen))
_Client.rule = lambda url, h: _Resp(500)
got, err = fetch(ZIP)
check("4. any other error from the cloud is not asked again without the code", err is not None and len(_Client.seen) == 1)
packs_fetch.save_cloud_code("")
_Client.rule = lambda url, h: _Resp(401)
got, err = fetch(ZIP)
check("4. 401 without a code: missing", err is not None and err.license == "missing"
      and "Authorization" not in _Client.seen[0][1], err)
check("4. the messages never hold a code", all(CODE not in str(x) for x in (err,)))
got, err = fetch("https://example.com/x.zip")
check("4. a 401 from another host keeps the generic words", err is not None and not getattr(err, "license", ""), err)
r = client.post("/packs/install-url", json={"url": ZIP})
check("4. the install route passes `license` to the page", r.status_code == 400
      and r.json().get("license") == "missing" and r.json().get("stage") == "download", r.text)
httpx.AsyncClient = _real_client
packs_fetch.kiem_dia_chi = _check_addr

# ---- GET /settings never carries the Store tokens ----
packs_fetch.save_cloud_code(CODE)
import main  # noqa: E402
got = main.settings_get()
check("GET /settings carries no Store token", "tokens" not in (got.get("packs") or {})
      and CODE not in json.dumps(got, ensure_ascii=False, default=str), got.get("packs"))
check("...and the saved code is still there afterwards", packs_fetch.cloud_code() == CODE)
dash = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "dashboard").glob("*.js"))
check("no dashboard file reads packs.tokens from the settings", "packs.tokens" not in dash and ".packs.tokens" not in dash)
packs_fetch.save_cloud_code("")

# ---- 5. ctx.cloud_code() ----
packs_fetch.save_cloud_code(CODE)
ctx = plugins_host.PluginContext("biz", "pack", plugins_host.STATE_DIR, None)
check("5. a pack plugin reads the saved code", ctx.cloud_code() == CODE)
check("5. so does a bundled one", plugins_host.PluginContext("b", "bundled", plugins_host.STATE_DIR, None).cloud_code() == CODE)
try:
    plugins_host.PluginContext("v", "vault", plugins_host.STATE_DIR, None).cloud_code()
    check("5. a brain plugin is refused", False)
except PermissionError:
    check("5. a brain plugin is refused", True)
packs_fetch.save_cloud_code("")
check("5. \"\" once cleared", ctx.cloud_code() == "")

# ---- 6. the locked Staff item ----
import locked_slots  # noqa: E402
sold = packs_store._lam_sach(dict(base, paid={"product": "javis.business", "buy_url": "https://my.javisos.com/buy"}))
item = locked_slots.locked([], packs=[sold])[0]
check("6. a paid entry: Upgrade opens the Store card", item["store"] is True and item["pack"] == "javis.business", item)
item = locked_slots.locked([], packs=[packs_store._lam_sach(base)])[0]
check("6. a free entry keeps the outside link", item["store"] is False and item["upgrade_url"], item)

print("\nALL OK" if not _fails else f"\nFAILED ({len(_fails)}): " + ", ".join(_fails))
raise SystemExit(1 if _fails else 0)
