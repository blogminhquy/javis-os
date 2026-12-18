"""Signed store packs and a way back to the previous version (E3a).

    python tests/run.py pack_signatures      (no network)

1. `pack_signing`: the signed line, the trusted keys, and every way a signature must fail (wrong key, unknown key,
   replayed for another pack or version, tampered zip, missing) once a key is trusted; with no key nothing changes.
2. The store route: a store pack with a bad or missing signature is refused at install and leaves a security record;
   a signed one installs and the ledger says so; a hand-uploaded zip is only marked unverified.
3. An update keeps the replaced version outside the live packs folder, its data untouched; a failed update puts the
   running version back by itself.
4. Rollback swaps back and keeps the newer version, so it can go forward again; refused with nothing kept.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import base64
import hashlib
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-pack-sig-"))
os.environ.pop("JAVIS_PACK_KEYS", None)

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey  # noqa: E402

import pack_install  # noqa: E402
import pack_signing  # noqa: E402
import packs  # noqa: E402
import packs_fetch  # noqa: E402
import packs_store  # noqa: E402
import security_log  # noqa: E402

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        fails.append(name)


def raw_pub(priv) -> bytes:
    return priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def sign(priv, pid, version, sha) -> str:
    return b64(priv.sign(pack_signing.signed_message(pid, version, sha)))


def zip_pack(pid, version, extra=""):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("javis-pack.yaml", f'format: javis-pack\nspec: 1\nid: {pid}\nversion: {version}\n'
                                      f'name: {{en: "Test {version}"}}\n')
        z.writestr("docs/note.py", f"VERSION = {version!r}\n{extra}\n")
    return buf.getvalue()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def entry(pid, version, data, sig="", key_id="", url=None):
    return {"id": pid, "version": version,
            "download": {"url": url or f"https://store.example/dist/{pid}-{version}.zip",
                         "sha256": sha(data), "size": len(data), "sig": sig, "key_id": key_id}}


STORE = packs_store.STORE_MAC_DINH.rsplit("/", 1)[0] + "/"

# ═══════════ 1. pack_signing ═══════════
# RFC 8032 section 7.1, TEST 1: pins the key format (raw 32 bytes) and the library's pure Ed25519.
pk1 = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
sig1 = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
                     "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
try:
    Ed25519PublicKey.from_public_bytes(pk1).verify(sig1, b"")
    rfc_ok = True
except Exception:  # noqa: BLE001
    rfc_ok = False
check("RFC 8032 TEST 1 verifies with a raw 32-byte public key", rfc_ok)

check("the signed line is exactly javis-pack:v1:<id>:<version>:<sha256>",
      pack_signing.signed_message("acme.x", "1.2.0", "AB" * 32)
      == ("javis-pack:v1:acme.x:1.2.0:" + "ab" * 32).encode())

store_key, other_key = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
KEYS_ENV = f"store-1={b64(raw_pub(store_key))}"

check("no key: not enforced", not pack_signing.enforced())
d1 = zip_pack("acme.sig", "1.0.0")
ins1 = {"id": "acme.sig", "version": "1.0.0", "sha256": sha(d1)}
check("no key: an unsigned store pack is unchanged (state off)",
      pack_signing.check_download(ins1, "https://store.example/x.zip", [entry("acme.sig", "1.0.0", d1)], True)
      == {"state": "off"})
check("no key: a local zip is unchanged (state off)", pack_signing.check_local(ins1, []) == {"state": "off"})

os.environ["JAVIS_PACK_KEYS"] = KEYS_ENV + ", broken=notbase64!!, bad/id=" + b64(raw_pub(other_key)) + " short=" + b64(b"x" * 16)
keys = pack_signing.trusted_keys()
check("JAVIS_PACK_KEYS adds a key, malformed entries are skipped", list(keys) == ["store-1"], list(keys))
check("a key is trusted: enforced", pack_signing.enforced())

good = entry("acme.sig", "1.0.0", d1, sign(store_key, "acme.sig", "1.0.0", sha(d1)), "store-1")
v = pack_signing.check_download(ins1, good["download"]["url"], [good], True)
check("valid signature by a trusted key: verified", v == {"state": "verified", "key_id": "store-1"}, v)

wrong = entry("acme.sig", "1.0.0", d1, sign(other_key, "acme.sig", "1.0.0", sha(d1)), "store-1")
check("signed by another key under the trusted name: refused",
      pack_signing.check_download(ins1, "", [wrong], True) == {"state": "refused", "reason": "bad_signature"})
unknown = entry("acme.sig", "1.0.0", d1, sign(other_key, "acme.sig", "1.0.0", sha(d1)), "someone")
check("signed with a key id Javis does not trust: refused",
      pack_signing.check_download(ins1, "", [unknown], True)["reason"] == "unknown_key")

# Replay: the signature of pack A 1.0.0 offered for pack B, and for A 2.0.0, over the same bytes.
replay_id = dict(entry("acme.other", "1.0.0", d1), download=dict(good["download"]))
ins_other = dict(ins1, id="acme.other")
check("a signature replayed for another pack id: refused",
      pack_signing.check_download(ins_other, "", [replay_id], True)["reason"] == "bad_signature")
ins_v2 = dict(ins1, version="2.0.0")
replay_v = dict(good, version="2.0.0")
check("a signature replayed for another version: refused",
      pack_signing.check_download(ins_v2, "", [replay_v], True)["reason"] == "bad_signature")
check("store version differs from the version inside the zip: refused",
      pack_signing.check_download(ins_v2, "", [good], True)["reason"] == "other_version")

tampered = zip_pack("acme.sig", "1.0.0", "import os  # added")
ins_t = dict(ins1, sha256=sha(tampered))
check("tampered zip (another hash than the store signed): refused",
      pack_signing.check_download(ins_t, "", [good], True)["reason"] == "other_file")
forged = dict(good, download=dict(good["download"], sha256=sha(tampered)))
check("tampered zip with the index hash changed to match: the old signature fails",
      pack_signing.check_download(ins_t, "", [forged], True)["reason"] == "bad_signature")
check("missing signature while a key is trusted: refused",
      pack_signing.check_download(ins1, "", [entry("acme.sig", "1.0.0", d1)], True)["reason"] == "no_signature")
check("a store install of a pack the store does not list: refused",
      pack_signing.check_download(ins1, "https://x.example/a.zip", [], True)["reason"] == "not_listed")
check("a link the store does not list, for a pack it does not list: unverified, not refused",
      pack_signing.check_download(ins1, "https://x.example/a.zip", [], False) == {"state": "unverified"})
check("a link to another store pack's zip: refused",
      pack_signing.check_download(ins_other, good["download"]["url"], [good], False)["reason"] == "other_pack")
check("a hand-uploaded zip that is not a signed release: unverified",
      pack_signing.check_local(ins_t, [good]) == {"state": "unverified"})
check("a hand-uploaded zip that IS the signed release: verified",
      pack_signing.check_local(ins1, [good])["state"] == "verified")
check("the refusal reads as a sentence", "Javis" in pack_signing.refusal_text("bad_signature"))

# ═══════════ 2. the store route ═══════════
tmp = Path(tempfile.mkdtemp(prefix="javis-pack-sig-dirs-"))
packs.PACKS_DIR = tmp / "packs"
packs.LEDGER = pack_install.LEDGER = tmp / "packs.json"
pack_install.STAGING = tmp / "packs-staging"
packs.PACKS_DIR.mkdir()
packs.invalidate()

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import routes.packs as packs_routes  # noqa: E402

app = FastAPI()
packs_routes.register(app, packs_routes.PacksDeps(co_phien=lambda r: True, lam_moi_hub=lambda: None,
                                                  brain_root=lambda b: ""))
client = TestClient(app)

served = {}
catalog = {"packs": []}


async def fake_tai(url, **kw):
    if url not in served:
        raise packs_fetch.LoiTai("404")
    return served[url]


async def fake_lay(lam_moi=False):
    return {"ok": True, "packs": catalog["packs"], "store": {}, "stale": False}


packs_fetch.tai = fake_tai
packs_store.lay = fake_lay


def from_store(e):
    return client.post("/packs/install-url", json={"url": e["download"]["url"],
                                                   "expect_sha256": e["download"]["sha256"]})


def events(name):
    return [x for x in security_log.recent(500) if x.get("event") == name]


unsigned = entry("acme.sig", "1.0.0", d1, url=STORE + "dist/acme-sig-1.0.0.zip")
served[unsigned["download"]["url"]] = d1
catalog["packs"] = [unsigned]
r = from_store(unsigned)
body = r.json()
check("route: an unsigned store pack is refused while a key is trusted",
      r.status_code == 400 and body.get("stage") == "verify" and body["signature"]["reason"] == "no_signature", body)
check("route: the refusal is in the security log", events("pack_signature_refused")
      and "acme.sig" in events("pack_signature_refused")[0].get("detail", ""))
check("route: the refused download is not left staged",
      not pack_install.staging_dir(pack_install.STAGING, sha(d1)).exists())
check("route: and cannot be committed", not pack_install.cai(sha(d1), sha(d1))["ok"])

signed = dict(unsigned, download=dict(unsigned["download"], sig=sign(store_key, "acme.sig", "1.0.0", sha(d1)),
                                      key_id="store-1"))
catalog["packs"] = [signed]
r = from_store(signed)
body = r.json()
check("route: a signed store pack inspects as verified",
      r.status_code == 200 and body.get("signature", {}).get("state") == "verified", body)
r = client.post("/packs/install", json={"staging_id": body["staging_id"], "consent_sha256": body["sha256"]})
check("route: and installs", r.status_code == 200 and r.json().get("ok"), r.text)
check("route: the ledger records it as verified, with its key",
      pack_install.doc_so()["acme.sig"].get("signature") == "verified"
      and pack_install.doc_so()["acme.sig"].get("key_id") == "store-1")

# Update: the store now offers 2.0.0 signed for 1.0.0's line (a replayed signature) -> refused, 1.0.0 stays.
d2 = zip_pack("acme.sig", "2.0.0")
replayed = entry("acme.sig", "2.0.0", d2, sign(store_key, "acme.sig", "1.0.0", sha(d2)), "store-1",
                 url=STORE + "dist/acme-sig-2.0.0.zip")
served[replayed["download"]["url"]] = d2
catalog["packs"] = [replayed]
r = from_store(replayed)
check("route: an update with a bad signature is refused", r.status_code == 400, r.text)
check("route: and the installed version is untouched", pack_install.doc_so()["acme.sig"]["version"] == "1.0.0")

r = client.post("/packs/inspect", files={"file": ("x.zip", tampered, "application/zip")})
body = r.json()
check("route: a hand-uploaded zip is allowed but marked unverified",
      r.status_code == 200 and body.get("ok") and body.get("signature") == {"state": "unverified"}, body)

os.environ.pop("JAVIS_PACK_KEYS")
d3 = zip_pack("acme.plain", "1.0.0")
plain = entry("acme.plain", "1.0.0", d3, url=STORE + "dist/acme-plain-1.0.0.zip")
served[plain["download"]["url"]] = d3
catalog["packs"] = [plain]
r = from_store(plain)
check("route: with no trusted key an unsigned store pack inspects as before, nothing extra",
      r.status_code == 200 and r.json().get("ok") and "signature" not in r.json(), r.text)
r = client.post("/packs/inspect", files={"file": ("x.zip", tampered, "application/zip")})
check("route: and a hand-uploaded zip carries no signature field", "signature" not in r.json(), r.text)

# ═══════════ 3. update keeps the previous version ═══════════


def install(data, **kw):
    s = pack_install.soi(data, "x.zip")
    assert s["ok"], s
    return pack_install.cai(s["staging_id"], s["sha256"], **kw)


PID = "acme.roll"
data_dir = packs.PACKS_DIR.parent / "plugin-data" / "acme-roll"
data_dir.mkdir(parents=True)
(data_dir / "token.json").write_text('{"t": 1}', encoding="utf-8")

check("fresh install ok", install(zip_pack(PID, "1.0.0"), enable=True)["ok"])
check("a fresh install keeps nothing", pack_install.previous_version(PID) == "")

# A failed update (the commit step raises) restores the running version by itself.
orig_ghi = pack_install._ghi_so
pack_install._ghi_so = lambda d: (_ for _ in ()).throw(OSError("disk full"))
bad = install(zip_pack(PID, "2.0.0"))
pack_install._ghi_so = orig_ghi
packs.invalidate()
live = packs.PACKS_DIR / PID
check("failed update: reported, with the running version restored", not bad["ok"] and bad.get("restored"), bad)
check("failed update: the live folder is 1.0.0 again", "1.0.0" in (live / "docs" / "note.py").read_text())
check("failed update: the ledger still says 1.0.0", pack_install.doc_so()[PID]["version"] == "1.0.0")
check("failed update: no leftover folder in packs/",
      sorted(p.name for p in packs.PACKS_DIR.iterdir()) == ["acme.roll", "acme.sig"],
      sorted(p.name for p in packs.PACKS_DIR.iterdir()))

orig_thay = pack_install._thay_the
pack_install._thay_the = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
bad = install(zip_pack(PID, "2.0.0"))
pack_install._thay_the = orig_thay
check("failed update in a later step: restored too", not bad["ok"] and bad.get("restored")
      and "1.0.0" in (live / "docs" / "note.py").read_text(), bad)

digest_v1 = pack_install.doc_so()[PID]["code_digest"]
check("good update ok", install(zip_pack(PID, "2.0.0"))["ok"])
prev = pack_install.previous_root() / PID
check("update keeps the replaced version", pack_install.previous_version(PID) == "1.0.0"
      and "1.0.0" in (prev / "pack" / "docs" / "note.py").read_text())
check("the kept version sits outside the live packs folder",
      packs.PACKS_DIR.resolve() not in prev.resolve().parents)
check("and is never loaded as a pack", [p["id"] for p in packs.installed()].count(PID) == 1
      and all(p.get("version") != "1.0.0" or p["id"] != PID for p in packs.installed()))
check("the pack's data is untouched", (data_dir / "token.json").read_text() == '{"t": 1}')
check("the kept ledger row carries its own consent digest",
      json.loads((prev / "ledger.json").read_text())["code_digest"] == digest_v1)

check("a reinstall of the same version keeps the older copy",
      install(zip_pack(PID, "2.0.0", "# rebuilt"))["ok"] and pack_install.previous_version(PID) == "1.0.0")
check("update to 3.0.0 ok", install(zip_pack(PID, "3.0.0"))["ok"])
check("exactly one previous version is kept (the latest replaced)", pack_install.previous_version(PID) == "2.0.0"
      and [p.name for p in pack_install.previous_root().iterdir()] == [PID])

# ═══════════ 4. rollback ═══════════
pack_install.dat_bat_tat(PID, False)
r = client.post("/packs/rollback", json={"id": PID})
body = r.json()
check("rollback: ok, back to 2.0.0", r.status_code == 200 and body.get("ok") and body["version"] == "2.0.0", body)
check("rollback: the live folder is 2.0.0", "2.0.0" in (live / "docs" / "note.py").read_text())
row = pack_install.doc_so()[PID]
check("rollback: the ledger is 2.0.0 with that version's digest",
      row["version"] == "2.0.0" and row["code_digest"] == pack_install._digest_ma(live))
check("rollback: the on/off switch stays as it was", row["enabled"] is False)
check("rollback: the newer version is kept, to go forward again", body.get("previous_version") == "3.0.0"
      and pack_install.previous_version(PID) == "3.0.0")
check("rollback: logged", events("pack_rolled_back") and "3.0.0 -> 2.0.0" in events("pack_rolled_back")[0]["detail"])
check("rollback: the data is untouched", (data_dir / "token.json").read_text() == '{"t": 1}')

r = client.post("/packs/rollback", json={"id": PID})
check("forward again: 3.0.0 live, 2.0.0 kept", r.json().get("version") == "3.0.0"
      and pack_install.previous_version(PID) == "2.0.0" and "3.0.0" in (live / "docs" / "note.py").read_text())

r = client.post("/packs/rollback", json={"id": "acme.sig"})
check("rollback refused when nothing is kept (404)", r.status_code == 404 and r.json().get("nothing_kept"), r.text)
check("rollback refused for a pack that is not installed", not pack_install.rollback("acme.none")["ok"])
check("rollback refused for a bad id", not pack_install.rollback("../x")["ok"])

r = client.get("/packs")
check("GET /packs lists the kept versions", r.json().get("previous") == {PID: "2.0.0"}, r.json().get("previous"))
catalog["packs"] = [entry(PID, "3.0.0", zip_pack(PID, "3.0.0"))]
listed = {g["id"]: g for g in client.get("/packs/store").json()["packs"]}
check("the Store card carries the kept version", listed[PID].get("previous_version") == "2.0.0", listed.get(PID))

import asyncio  # noqa: E402
asyncio.run(pack_install.go(PID))
check("uninstall removes the kept version too", not prev.exists())

# ═══════════ 5. review fixes ═══════════
import threading  # noqa: E402
import time  # noqa: E402

import routes.plugin_zip as plugin_zip_routes  # noqa: E402


def zip_full(pid, version, connector="", replaces=(), code=True):
    """A pack zip with an optional connector and `replaces` list."""
    buf = io.BytesIO()
    mf = f'format: javis-pack\nspec: 1\nid: {pid}\nversion: {version}\nname: {{en: "T {version}"}}\n'
    if replaces:
        mf += "replaces: [" + ", ".join(replaces) + "]\n"
    if connector:
        mf += "provides:\n  connectors: [connectors/c.yaml]\n"
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("javis-pack.yaml", mf)
        if connector:
            z.writestr("connectors/c.yaml", f"id: {connector}\nname: C\ndescription: d\ntransport: http\n"
                                            "url: https://vi-du.dev/mcp\nauth: {type: apikey, fields: []}\n")
        if code:
            z.writestr("docs/note.py", f"V = {version!r}\n")
    return buf.getvalue()


# 5.1 A pack zip dropped on the Plugins page gets the same signature mark as on the Store page.
os.environ["JAVIS_PACK_KEYS"] = KEYS_ENV
packs_routes.packs_store._doc_cache = lambda: {"packs": [good]}
plugin_zip_routes.register(app, plugin_zip_routes.PluginZipDeps(co_phien=lambda r: True, brain_root=lambda b: "",
                                                                after_install=lambda b: None))
client = TestClient(app)
r = client.post("/plugins/inspect", files={"file": ("p.zip", tampered, "application/zip")})
body = r.json()
check("plugins page: a pack zip with a store id but other bytes is marked unverified",
      body.get("kind") == "pack" and body.get("signature") == {"state": "unverified"}, body)
r = client.post("/packs/install", json={"staging_id": body.get("staging_id"), "consent_sha256": body.get("sha256")})
check("plugins page: committing it records it as unverified in the ledger",
      r.status_code == 200 and pack_install.doc_so()["acme.sig"].get("signature") == "unverified", r.text)
r = client.post("/plugins/inspect", files={"file": ("p.zip", d1, "application/zip")})
check("plugins page: the exact signed release is marked verified",
      r.json().get("signature", {}).get("state") == "verified", r.json())

# 5.2 An update installed while the pack is switched off records the NEW version, tier and connectors.
OFF = "acme.offup"
install(zip_full(OFF, "1.0.0", connector="acme-off-a", code=False), enable=False)
res = install(zip_full(OFF, "2.0.0", connector="acme-off-b", code=True))
row = pack_install.doc_so()[OFF]
check("switched-off update: ok and still off", res["ok"] and row["enabled"] is False, res)
check("switched-off update: the ledger has the new version", row["version"] == "2.0.0", row)
check("switched-off update: the new tier", row["tier"] == "code", row)
check("switched-off update: the new connectors, not the old row's", row["connectors"] == ["acme-off-b"], row)
check("switched-off update: the reply lists them too", res["connectors"] == ["acme-off-b"], res)

# 5.3 One pack operation at a time: install and rollback wait while another holds the lock.
held = threading.Event()


def hold():
    with pack_install._LOCK:
        held.set()
        time.sleep(0.6)


for label, call in (("rollback", lambda: pack_install.rollback("acme.none")),
                    ("install", lambda: pack_install.cai("0" * 64, "0" * 64))):
    held.clear()
    t = threading.Thread(target=hold)
    t.start()
    held.wait(2)
    t0 = time.monotonic()
    call()
    check(f"lock: {label} waits for the pack operation in progress", time.monotonic() - t0 >= 0.4)
    t.join()
src_pi = (SERVER / "pack_install.py").read_text(encoding="utf-8")
check("lock: uninstall moves folders and the ledger under the same lock",
      "    with _LOCK:\n        # DỪNG plugin" in src_pi)

# 5.4 A new id that replaces an installed pack and then fails puts the old pack back.
OLD, NEW = "acme.oldid", "acme.newid"
install(zip_full(OLD, "1.0.0"), enable=True)
install(zip_full(OLD, "1.1.0"), enable=True)
check("replaces: the old pack has a kept version first", pack_install.previous_version(OLD) == "1.0.0")
import pack_vault  # noqa: E402
state_a = pack_vault._so_path(OLD)
state_a.parent.mkdir(parents=True, exist_ok=True)
state_a.write_text("{}", encoding="utf-8")
pack_install._ghi_so = lambda d: (_ for _ in ()).throw(OSError("disk full"))
bad = install(zip_full(NEW, "2.0.0", replaces=[OLD]), enable=True)
pack_install._ghi_so = orig_ghi
packs.invalidate()
check("replaces: the failed install is reported as restored", not bad["ok"] and bad.get("restored"), bad)
check("replaces: the old pack folder is back", (packs.PACKS_DIR / OLD / "javis-pack.yaml").is_file())
check("replaces: its ledger row is back", OLD in pack_install.doc_so() and NEW not in pack_install.doc_so())
check("replaces: its brain ledger is back under its own id",
      state_a.is_file() and not pack_vault._so_path(NEW).exists())
check("replaces: the new pack is not left behind", not (packs.PACKS_DIR / NEW).exists())
check("replaces: no trash folder is left", not any(p.name.startswith(".trash-") for p in packs.PACKS_DIR.iterdir()))
ok = install(zip_full(NEW, "2.0.0", replaces=[OLD]), enable=True)
check("replaces: a good install removes the old pack", ok["ok"] and not (packs.PACKS_DIR / OLD).exists()
      and OLD not in pack_install.doc_so())
check("replaces: and its kept version", not (pack_install.previous_root() / OLD).exists())
check("replaces: no trash folder is left after success",
      not any(p.name.startswith(".trash-") for p in packs.PACKS_DIR.iterdir()))

# 5.5 With a key trusted, "switched on" carries over to a replacing pack only for a SIGNED official release.
zip_r = zip_full("acme.rep", "1.0.0")
entry_r = entry("acme.rep", "1.0.0", zip_r)
orig_url, orig_cache = packs_store.url_kho, packs_store._doc_cache
packs_store.url_kho = lambda: packs_store.STORE_MAC_DINH
packs_store._doc_cache = lambda: {"packs": [entry_r]}
check("carry-over: with a key, the index hash alone is not enough",
      pack_install._ban_kho_chinh_thuc("acme.rep", sha(zip_r)) is False)
entry_r["download"].update(sig=sign(store_key, "acme.rep", "1.0.0", sha(zip_r)), key_id="store-1")
check("carry-over: with a key, a valid store signature is", pack_install._ban_kho_chinh_thuc("acme.rep", sha(zip_r)))
entry_r["download"].update(sig=sign(other_key, "acme.rep", "1.0.0", sha(zip_r)))
check("carry-over: a signature by another key is not", not pack_install._ban_kho_chinh_thuc("acme.rep", sha(zip_r)))
os.environ.pop("JAVIS_PACK_KEYS")
entry_r["download"].update(sig="", key_id="")
check("carry-over: with no key, the index hash still decides as before",
      pack_install._ban_kho_chinh_thuc("acme.rep", sha(zip_r)))
packs_store.url_kho, packs_store._doc_cache = orig_url, orig_cache

access = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
check("POST /packs/rollback is an owner route", access.get("POST /packs/rollback") == "owner")


def test_pack_signatures():
    assert not fails, fails


if __name__ == "__main__":
    raise SystemExit(1 if fails else 0)
