"""Paid packs the public Store index does not list: the core's built-in catalog (server/paid_packs.py, 2026-12-24).

    python tests/run.py paid_builtin      (no network: every call to the Javis cloud is mocked)

A. The built-in entry: Store shaped, paid (Buy link on my.javisos.com), used only for an id the index does not list
   (an index entry always wins); the Store list shows its card with the install id the Buy link needs; the locked
   Staff page reads "upgrade" through the Store card.
B. With a code saved, latest.json is asked from api.javisos.com with `Authorization: Bearer <code>`; its version and
   download fill the card; Install goes through /packs/install-url and /packs/install as for any Store pack.
C. Paid packs are checked against the paid keys only (pack_signing.PAID_KEYS), always: missing, unknown or bad
   signature refused; a download from the API origin of a pack nobody lists refused; an index `paid` entry is checked
   the same way. Free packs: PAID_KEYS never turns enforced() on, an unsigned free store pack still installs, and an
   index entry without `paid` for the same id keeps the free rules.
D. Updates: the installed pack with a saved code and no index entry gets its notice from latest.json (also when the
   index cannot be read); 401 or 403 means no update and no notice; a network error is quiet and keeps the last
   good answer; the answer is cached for the index's cadence, Refresh asks again at most every few minutes, and a
   new code is asked at once.
E. `latest_check` on the card's entry says how the question went, so the page never calls the installed version the
   newest when nobody could say so: ok, no_code, signin (401), ended (403), offline.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import base64
import hashlib
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-paid-builtin-")
os.environ.pop("JAVIS_PACK_KEYS", None)

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import locked_slots  # noqa: E402
import pack_install  # noqa: E402
import pack_signing  # noqa: E402
import pack_updates  # noqa: E402
import packs  # noqa: E402
import packs_fetch  # noqa: E402
import packs_store  # noqa: E402
import paid_packs  # noqa: E402
import routes.packs as packs_routes  # noqa: E402

fails = []
PID = "javis.business"
CODE = "JB-AB12-CD34"


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{str(extra)[:300]}]"))
    if not cond:
        fails.append(name)


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def zip_pack(pid, version):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("javis-pack.yaml", f'format: javis-pack\nspec: 1\nid: {pid}\nversion: {version}\n'
                                      f'name: {{en: "Test {version}"}}\n')
        z.writestr("docs/note.md", f"version {version}\n")
    return buf.getvalue()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


paid_key, other_key = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
PAID_PUB = b64(paid_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def sign(priv, pid, version, digest):
    return b64(priv.sign(pack_signing.signed_message(pid, version, digest)))


def latest_json(pid, version, data, priv=paid_key, key_id="store-test"):
    url = f"https://api.javisos.com/api/packs/{pid}/{version}.zip"
    return {"id": pid, "version": version,
            "download": {"url": url, "sha256": sha(data), "size": len(data),
                         "sig": sign(priv, pid, version, sha(data)) if priv else "", "key_id": key_id if priv else ""}}


# The real public key first: it is a paid key and nothing else.
check("C. PAID_KEYS holds the cloud's key store-2026-12", list(pack_signing.paid_keys()) == ["store-2026-12"])
check("C. PAID_KEYS never turns enforced() on", not pack_signing.enforced() and pack_signing.trusted_keys() == {})
pack_signing.PAID_KEYS = {"store-test": PAID_PUB}      # a key this test can sign with, in place of the real one

# ---- mocked network: the index, the cloud ----
served = {}        # url -> bytes, or an int status
asked = []         # urls the fetcher was asked for
catalog = {"packs": [], "ok": True, "stale": False}


async def fake_tai(url, **kw):
    asked.append(url)
    got = served.get(url)
    if got is None:
        raise packs_fetch.LoiTai("network")
    if isinstance(got, int):
        e = packs_fetch.LoiTai(f"status {got}")
        e.status, e.had_token = got, True
        raise e
    return got


async def fake_lay(lam_moi=False):
    return {"ok": catalog["ok"], "packs": list(catalog["packs"]), "store": {}, "stale": catalog["stale"]}


real_tai = packs_fetch.tai
packs_fetch.tai = fake_tai
packs_store.lay = fake_lay

tmp = Path(tempfile.mkdtemp(prefix="javis-paid-builtin-dirs-"))
packs.PACKS_DIR = tmp / "packs"
packs.LEDGER = pack_install.LEDGER = tmp / "packs.json"
pack_install.STAGING = tmp / "packs-staging"
packs.PACKS_DIR.mkdir()
packs.invalidate()

packs_routes._connector_cua_app = lambda: []
packs_routes._id_app_dang_cap = lambda: set()
app = FastAPI()
packs_routes.register(app, packs_routes.PacksDeps(co_phien=lambda r: True, lam_moi_hub=lambda: None,
                                                  brain_root=lambda b: ""))
client = TestClient(app)


def store_card(pid=PID, refresh=False):
    d = client.get("/packs/store" + ("?refresh=1" if refresh else "")).json()
    return d, next((g for g in d.get("packs") or [] if g.get("id") == pid), None)


def install_url(url, expect=""):
    return client.post("/packs/install-url", json={"url": url, "expect_sha256": expect})


def reset_cache():
    try:
        paid_packs.CACHE.unlink()
    except OSError:
        pass


# ═══════════ A. the built-in entry ═══════════
e = paid_packs.entry(PID)
check("A. Store shaped and paid, with the shop's Buy link", e["id"] == PID and e["paid"] == {
    "product": PID, "buy_url": "https://my.javisos.com/buy"} and e["tier"] == "code" and e["catalog"] == "builtin", e)
check("A. no code yet: no version, no fingerprint", e["version"] == "" and e["download"]["sha256"] == ""
      and e["download"]["url"] == "https://api.javisos.com/api/packs/javis.business/latest.zip", e["download"])
check("A. the Buy link passes the index's own check", packs_store._buy_url(paid_packs.BUY_URL) == paid_packs.BUY_URL)
check("A. it lists its channels (none), so Update all can check it", e["provides"]["channels"] == [])
check("A. the product id is the pack id (the cloud serves a pack only to its product)",
      paid_packs.CATALOG[PID]["product"] == PID and paid_packs.CATALOG[PID]["api_origin"] == "https://api.javisos.com")
merged = asyncio.run(paid_packs.merge([]))
check("A. merged when the index does not list it", [g["id"] for g in merged] == [PID], merged)
free_entry = packs_store._lam_sach({"id": PID, "version": "9.0.0",
                                    "download": {"url": "https://git.javisos.com/javis-store/raw/dist/b.zip"}})
check("A. an index entry wins", asyncio.run(paid_packs.merge([free_entry])) == [free_entry])
d, card = store_card()
check("A. the Store list shows the card with Buy", card and card["paid"]["buy_url"] == "https://my.javisos.com/buy"
      and card["installed"] is False, card)
check("A. ...with the install id the Buy link carries", len(str(d.get("install_id") or "")) == 32, d.get("install_id"))
check("A. ...and no call to the cloud without a code", asked == [] and d.get("license") == {"code_saved": False}, asked)
item = locked_slots.locked([], packs=[])[0]
check("A. the locked Staff page: upgrade through the Store card", item["state"] == "upgrade" and item["store"] is True
      and item["pack"] == PID and item["upgrade_url"] == "https://my.javisos.com/buy", item)

# ═══════════ B. install with a saved code ═══════════
packs_fetch.save_cloud_code(CODE)
d1 = zip_pack(PID, "1.0.0")
L1 = latest_json(PID, "1.0.0", d1)

# The real fetcher, transport mocked: latest.json goes to api.javisos.com with the Bearer code.
import httpx  # noqa: E402


class _Resp:
    def __init__(self, body):
        self.status_code, self.body, self.headers = 200, body, {}

    async def aiter_bytes(self, n):
        yield self.body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _Client:
    seen = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def stream(self, method, url, headers=None):
        _Client.seen.append((method, url, dict(headers or {})))
        return _Resp(json.dumps(L1).encode())


real_client, real_check = httpx.AsyncClient, packs_fetch.kiem_dia_chi
httpx.AsyncClient, packs_fetch.kiem_dia_chi, packs_fetch.tai = _Client, (lambda url: "ok"), real_tai
got = asyncio.run(paid_packs.latest(PID))
httpx.AsyncClient, packs_fetch.kiem_dia_chi, packs_fetch.tai = real_client, real_check, fake_tai
check("B. latest.json: GET https://api.javisos.com/api/packs/javis.business/latest.json",
      _Client.seen and _Client.seen[0][:2] == ("GET", "https://api.javisos.com/api/packs/javis.business/latest.json"),
      _Client.seen)
check("B. ...with Authorization: Bearer <code>", _Client.seen and _Client.seen[0][2].get("Authorization") == "Bearer " + CODE)
check("B. ...read into version and download", got == {"version": "1.0.0", "download": L1["download"]}, got)
check("B. the cache never holds the code", CODE not in paid_packs.CACHE.read_text(encoding="utf-8"))

for bad in ({"id": "javis.other", "version": "1.0.0", "download": L1["download"]},
            {"id": PID, "version": "latest", "download": L1["download"]},
            {"id": PID, "version": "1.0.0", "download": dict(L1["download"], url="https://evil.example/x.zip")},
            {"id": PID, "version": "1.0.0", "download": dict(L1["download"], sha256="xyz")}, ["not", "an", "object"]):
    check(f"B. an answer off the contract is not used: {str(bad)[:60]}", paid_packs._clean(PID, bad) is None)

reset_cache()
served[paid_packs.latest_url(PID)] = json.dumps(L1).encode()
served[L1["download"]["url"]] = d1
asked.clear()
d, card = store_card()
check("B. with a code: the card has the version and the fingerprint", card and card["version"] == "1.0.0"
      and card["download"]["sha256"] == sha(d1) and card["download"]["url"] == L1["download"]["url"], card)
r = install_url(card["download"]["url"], card["download"]["sha256"])
body = r.json()
check("B. download and inspect: verified by the paid key", r.status_code == 200 and body.get("id") == PID
      and body.get("signature") == {"state": "verified", "key_id": "store-test"}, body)
r = client.post("/packs/install", json={"staging_id": body.get("staging_id"), "consent_sha256": body.get("sha256")})
check("B. installs through the usual consent step", r.status_code == 200 and r.json().get("ok"), r.text[:300])
row = pack_install.doc_so().get(PID) or {}
check("B. the ledger says 1.0.0, verified", row.get("version") == "1.0.0" and row.get("signature") == "verified", row)
d, card = store_card()
check("B. the card now reads installed, latest", card["installed"] is True and card["installed_version"] == "1.0.0"
      and card["version"] == "1.0.0", card)

# ═══════════ C. paid signatures ═══════════
def refused(r, reason):
    b = r.json()
    return r.status_code == 400 and b.get("stage") == "verify" and (b.get("signature") or {}).get("reason") == reason


d2 = zip_pack(PID, "1.1.0")
for label, latest_doc, reason in (
        ("unsigned", latest_json(PID, "1.1.0", d2, priv=None), "no_signature"),
        ("signed by a key nobody trusts", latest_json(PID, "1.1.0", d2, priv=other_key, key_id="store-x"), "unknown_key"),
        ("signed by another key under the paid name", latest_json(PID, "1.1.0", d2, priv=other_key), "bad_signature")):
    reset_cache()
    served[paid_packs.latest_url(PID)] = json.dumps(latest_doc).encode()
    served[latest_doc["download"]["url"]] = d2
    r = install_url(latest_doc["download"]["url"], sha(d2))
    check(f"C. a paid pack {label}: refused ({reason})", refused(r, reason), r.text[:300])
    check(f"C. ...not left staged ({label})", not pack_install.staging_dir(pack_install.STAGING, sha(d2)).exists())
check("C. the installed version is untouched", pack_install.doc_so()[PID]["version"] == "1.0.0")

stray = zip_pack("acme.stray", "1.0.0")
served["https://api.javisos.com/api/packs/acme.stray/1.0.0.zip"] = stray
r = install_url("https://api.javisos.com/api/packs/acme.stray/1.0.0.zip")
check("C. a download from the API origin that nothing lists: refused", refused(r, "not_listed"), r.text[:300])

# An index entry marked paid is checked against the paid keys too.
dx = zip_pack("acme.paid", "2.0.0")
paid_index = packs_store._lam_sach({"id": "acme.paid", "version": "2.0.0", "paid": {"product": "acme.paid"},
                                    "download": {"url": "https://api.javisos.com/api/packs/acme.paid/2.0.0.zip",
                                                 "sha256": sha(dx), "size": len(dx)}})
served[paid_index["download"]["url"]] = dx
catalog["packs"] = [paid_index]
r = install_url(paid_index["download"]["url"], sha(dx))
check("C. an index paid entry without a signature: refused", refused(r, "no_signature"), r.text[:300])
paid_index["download"]["sig"] = sign(paid_key, "acme.paid", "2.0.0", sha(dx))
paid_index["download"]["key_id"] = "store-test"
r = install_url(paid_index["download"]["url"], sha(dx))
check("C. ...and with the paid key: verified", r.status_code == 200
      and r.json().get("signature", {}).get("state") == "verified", r.text[:300])
catalog["packs"] = []

# A release newer than the cached answer: asked again once before a refusal stands.
reset_cache()
served[paid_packs.latest_url(PID)] = json.dumps(L1).encode()
asyncio.run(paid_packs.latest(PID))
L2 = latest_json(PID, "1.1.0", d2)
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
served[L2["download"]["url"]] = d2
r = install_url(L2["download"]["url"], sha(d2))
check("C. a newer release than the cache: latest.json asked again, then verified", r.status_code == 200
      and r.json().get("signature", {}).get("state") == "verified", r.text[:300])

# Free packs: exactly as before.
STORE = "https://git.javisos.com/javis-store/raw/dist/"
d3 = zip_pack("acme.plain", "1.0.0")
plain = packs_store._lam_sach({"id": "acme.plain", "version": "1.0.0",
                               "download": {"url": STORE + "acme-plain-1.0.0.zip", "sha256": sha(d3)}})
served[plain["download"]["url"]] = d3
catalog["packs"] = [plain]
r = install_url(plain["download"]["url"], sha(d3))
check("C. an unsigned free store pack inspects with no signature field", r.status_code == 200 and r.json().get("ok")
      and "signature" not in r.json(), r.text[:300])
r = client.post("/packs/install", json={"staging_id": r.json().get("staging_id"), "consent_sha256": sha(d3)})
check("C. ...and installs, no key enforced", r.status_code == 200 and r.json().get("ok")
      and not pack_signing.enforced(), r.text[:300])
d4 = zip_pack(PID, "9.0.0")
free_biz = packs_store._lam_sach({"id": PID, "version": "9.0.0",
                                  "download": {"url": STORE + "biz-9.0.0.zip", "sha256": sha(d4)}})
served[free_biz["download"]["url"]] = d4
catalog["packs"] = [free_biz]
r = install_url(free_biz["download"]["url"], sha(d4))
check("C. an index entry without `paid` for the same id keeps the free rules", r.status_code == 200
      and "signature" not in r.json(), r.text[:300])
pack_install.drop_staging(sha(d4))
catalog["packs"] = []

# ═══════════ D. updates ═══════════
noticed = []
pack_updates.notify = lambda ups: noticed.append(list(ups)) or None
reset_cache()
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
asked.clear()
asyncio.run(pack_updates.check())
check("D. installed 1.0.0, latest.json says 1.1.0: one update", noticed and noticed[-1] == [
    {"id": PID, "name": "Javis Business", "from": "1.0.0", "to": "1.1.0"}], noticed)
check("D. ...asked once", asked.count(paid_packs.latest_url(PID)) == 1, asked)
d, card = store_card()
check("D. the Store card offers the update (Kho Cap nhat)", card["version"] == "1.1.0"
      and card["installed_version"] == "1.0.0" and card["download"]["sha256"] == sha(d2), card)
check("D. ...from the cache, no new call", asked.count(paid_packs.latest_url(PID)) == 1, asked)
asyncio.run(pack_updates.check())
check("D. a second check inside the cache time asks nothing", asked.count(paid_packs.latest_url(PID)) == 1, asked)
store_card(refresh=True)
check("D. Refresh right after asks nothing either", asked.count(paid_packs.latest_url(PID)) == 1, asked)
asyncio.run(paid_packs.latest(PID, refresh=True, now=__import__("time").time() + paid_packs.MIN_REFRESH + 1))
check("D. Refresh after a few minutes asks again", asked.count(paid_packs.latest_url(PID)) == 2, asked)

catalog["ok"] = False
noticed.clear()
asyncio.run(pack_updates.check())
check("D. the index unreachable: the paid update is still found", noticed and noticed[-1]
      and noticed[-1][0]["to"] == "1.1.0", noticed)
catalog["ok"] = True

for status in (401, 403):
    reset_cache()
    served[paid_packs.latest_url(PID)] = status
    noticed.clear()
    asyncio.run(pack_updates.check())
    check(f"D. {status}: no update, no notice", noticed == [[]], noticed)
    d, card = store_card()
    check(f"D. {status}: the card shows no update", card["version"] == "" and card["installed"] is True, card)
    n = asked.count(paid_packs.latest_url(PID))
    store_card()
    check(f"D. {status}: remembered, not asked again on every page", asked.count(paid_packs.latest_url(PID)) == n)

# Network error after a good answer: the good answer stays, quietly, and is retried later.
reset_cache()
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
asyncio.run(paid_packs.latest(PID))
served.pop(paid_packs.latest_url(PID))
later = __import__("time").time() + paid_packs.TTL + 1
got = asyncio.run(paid_packs.latest(PID, now=later))
check("D. a network error keeps the last good answer", got and got["version"] == "1.1.0", got)
n = asked.count(paid_packs.latest_url(PID))
asyncio.run(paid_packs.latest(PID, now=later + 10))
check("D. ...and waits before trying again", asked.count(paid_packs.latest_url(PID)) == n)
reset_cache()
got = asyncio.run(paid_packs.latest(PID))
check("D. a network error with nothing cached: None, no exception", got is None)

# A new code is asked at once, never answered with the old code's cache.
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
reset_cache()
asyncio.run(paid_packs.latest(PID))
n = asked.count(paid_packs.latest_url(PID))
packs_fetch.save_cloud_code("JB-ZZ99-YY88")
asyncio.run(paid_packs.latest(PID))
check("D. a new code: asked at once", asked.count(paid_packs.latest_url(PID)) == n + 1)
packs_fetch.save_cloud_code("")
check("D. no code: no call, no entry", asyncio.run(paid_packs.latest(PID)) is None
      and asked.count(paid_packs.latest_url(PID)) == n + 1)
noticed.clear()
asyncio.run(pack_updates.check())
check("D. no code: no paid update", noticed == [[]], noticed)

# ═══════════ E. what the card is told when the newest version is not known ═══════════
clock = __import__("time").time
MINUTE = 60


def told(refresh=False):
    return store_card(refresh=refresh)[1].get("latest_check")


def ask_at(now, refresh=False):
    """(latest, check, how many times the cloud was asked) at a given time."""
    n = asked.count(paid_packs.latest_url(PID))
    got, how = asyncio.run(paid_packs.newest(PID, refresh=refresh, now=now))
    return got, how, asked.count(paid_packs.latest_url(PID)) - n


reset_cache()
check("E. no code saved: no_code, nobody asked", told() == "no_code")
packs_fetch.save_cloud_code(CODE)
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
check("E. a good answer: ok", told() == "ok")

# The code stops working (the plan was released or moved): once the cache is due, the card says to sign in.
served[paid_packs.latest_url(PID)] = 401
start = clock()
got, how, n = ask_at(start + paid_packs.TTL + 1)
check("E. 401: signin, and no version", got is None and how == "signin" and n == 1, (got, how, n))
check("E. ...told from the cache too", ask_at(start + paid_packs.TTL + 2)[1:] == ("signin", 0))
got, how, n = ask_at(start + paid_packs.TTL + 1 + MINUTE, refresh=True)
check("E. ...Refresh does not press the cloud about a code that never works again", how == "signin" and n == 0, (how, n))
packs_fetch.save_cloud_code("JM-" + "a" * 43)
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
check("E. signed in again: the new code is asked at once, the card knows the version", told() == "ok")

# 403: the plan is over or locked. After a renewal the same code works again, so Refresh soon after finds out.
reset_cache()
served[paid_packs.latest_url(PID)] = 403
now = clock()
got, how, n = ask_at(now)
check("E. 403: ended", got is None and how == "ended" and n == 1, (got, how, n))
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
check("E. ...a page opened a minute later asks nothing", ask_at(now + MINUTE)[1:] == ("ended", 0))
check("E. ...nor does Refresh half a minute later (the cloud answers one code 60 times an hour)",
      ask_at(now + 30, refresh=True)[1:] == ("ended", 0))
got, how, n = ask_at(now + 2 * MINUTE, refresh=True)
check("E. ...Refresh two minutes later sees the renewed plan", how == "ok" and got and got["version"] == "1.1.0", (got, how, n))

# No answer: offline, also while an older good answer is kept, and Refresh really tries again.
served.pop(paid_packs.latest_url(PID))
late = now + 2 * MINUTE + paid_packs.TTL + 1
got, how, n = ask_at(late)
check("E. network error over a good answer: the version is kept, the check says offline",
      got and got["version"] == "1.1.0" and how == "offline" and n == 1, (got, how, n))
check("E. ...a second press right away asks nothing", ask_at(late + 5, refresh=True)[1:] == ("offline", 0))
check("E. ...a press half a minute later asks again", ask_at(late + 30, refresh=True)[1:] == ("offline", 1))
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
check("E. ...and the next one that gets through clears it", ask_at(late + 60, refresh=True)[1:] == ("ok", 1))
reset_cache()
served.pop(paid_packs.latest_url(PID))
check("E. network error with nothing cached: offline", ask_at(late)[:2] == (None, "offline"))
served[paid_packs.latest_url(PID)] = 503
reset_cache()
check("E. an answer that is neither yes nor no (503): offline, not signin", told() == "offline")

# Rows stamped by a clock that was a month ahead must not hold the next question back once it is right again.
MONTH = 30 * 24 * 3600
reset_cache()
served.pop(paid_packs.latest_url(PID))
ask_at(now + MONTH)
check("E. offline stamped a month ahead: asked again as soon as the clock is right", ask_at(now)[1:] == ("offline", 1))
served[paid_packs.latest_url(PID)] = 403
reset_cache()
ask_at(now + MONTH)
served[paid_packs.latest_url(PID)] = json.dumps(L2).encode()
check("E. a 403 stamped a month ahead: the same", ask_at(now)[1:] == ("ok", 1))

# A refusal remembered by a Javis before this one has no reason in it: asked once more, not guessed.
served[paid_packs.latest_url(PID)] = 403
row = {"tag": paid_packs._tag(packs_fetch.cloud_code()), "state": "refused", "fetched_at": now, "latest": None}
paid_packs._write(PID, row)
check("E. an old refusal without its reason is asked again", ask_at(now + 1)[1:] == ("ended", 1))
check("E. the saved code never reaches the page or the cache file", "JM-aaa" not in client.get("/packs/store").text
      and "JM-aaa" not in paid_packs.CACHE.read_text(encoding="utf-8"))
catalog["packs"] = [{"id": PID, "version": "9.9.9", "name": {"en": "Listed"}, "download": {"url": "https://x.example/a.zip"}}]
check("E. a pack the index lists keeps the index's version, with no check of its own",
      store_card()[1]["version"] == "9.9.9" and "latest_check" not in store_card()[1])
catalog["packs"] = []

print("\nALL OK" if not fails else f"\nFAILED ({len(fails)}): " + ", ".join(fails))
raise SystemExit(1 if fails else 0)
