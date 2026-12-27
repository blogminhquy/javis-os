"""Extensions of the Browser page without a browser: what is accepted, what the owner is told, what is kept
(server/browser_extensions.py), how the running browser is brought in line (server/browser_ext_host.py), and the
endpoints. test_browser_extensions_smoke.py loads one into a real Chromium.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import asyncio
import base64
import fnmatch
import hashlib
import io
import json
import stat
import struct
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import browser_ext_host as host
import browser_extensions as be
import browser_panel as bp
from routes import browser as rb

MANIFEST = {"manifest_version": 3, "name": "Price check", "version": "1.2", "permissions": ["storage"],
            "host_permissions": ["https://*.shopee.vn/*"], "background": {"service_worker": "js/bg.js"},
            "action": {"default_popup": "p.html"}, "icons": {"16": "a.png", "128": "b.png"}}


def make_zip(manifest=None, files=None, prefix=""):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(prefix + "manifest.json", manifest if isinstance(manifest, str) else json.dumps(manifest or MANIFEST))
        for name, text in (files if files is not None else {"js/bg.js": "1", "p.html": "x", "b.png": "PNG"}).items():
            z.writestr(prefix + name, text)
    return out.getvalue()


def make_deflated(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in {"manifest.json": json.dumps(MANIFEST), **files}.items():
            z.writestr(name, text)
    return out.getvalue()


def _field(number, data):
    def varint(n):
        out = b""
        while True:
            out += bytes([n & 0x7F | (0x80 if n > 0x7F else 0)])
            n >>= 7
            if not n:
                return out
    return varint(number << 3 | 2) + varint(len(data)) + data


@pytest.fixture(scope="module")
def signer():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key().public_bytes(serialization.Encoding.DER,
                                               serialization.PublicFormat.SubjectPublicKeyInfo)
    return private, public


def make_crx(signer, archive, claim=None):
    """A .crx as the store packs it. `claim`: another key whose ID the package pretends to have."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    private, public = signer
    signed = _field(1, hashlib.sha256(claim or public).digest()[:16])
    covered = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed)) + signed + archive
    proof = _field(1, public) + _field(2, private.sign(covered, padding.PKCS1v15(), hashes.SHA256()))
    header = _field(2, proof) + _field(10000, signed)
    return b"Cr24" + struct.pack("<II", 3, len(header)) + header + archive


@pytest.fixture
def store(tmp_path):
    return be.ExtensionStore(lambda: tmp_path, lambda: "vi", lambda i, v: (_ for _ in ()).throw(AssertionError("no net")))


def refused(code, fn, *a):
    with pytest.raises(be.ExtensionError) as e:
        fn(*a)
    assert e.value.code == code, (e.value.code, str(e.value))
    assert str(e.value)


# ---------------------------------------------------------------- what the owner pastes


def test_store_links_and_ids_are_understood():
    i = "cjpalhdlnbpafiamejdnhcphjbkeiagm"
    for ok in (i, f" {i} ", f"https://chromewebstore.google.com/detail/ublock-origin/{i}",
               f"https://chromewebstore.google.com/detail/{i}?hl=vi&pli=1", f"chromewebstore.google.com/detail/x/{i}/reviews",
               f"https://chrome.google.com/webstore/detail/x/{i}"):
        assert be.parse_ref(ok) == i, ok
    for bad in ("", "ublock", f"https://evil.example/detail/x/{i}", i[:-1], i[:-1] + "z",
                f"https://chromewebstore.google.com.evil.example/detail/x/{i}", "https://chromewebstore.google.com/"):
        assert be.parse_ref(bad) == "", bad


# ---------------------------------------------------------------- packages


def test_a_store_package_must_be_signed_by_the_key_its_id_comes_from(signer, store):
    archive, ext_id = make_zip(), be.id_from_key(signer[1])
    good = make_crx(signer, archive)
    assert be.read_crx(good) == (ext_id, signer[1], archive)
    changed = bytearray(good)
    changed[-30] ^= 1
    for bad in (bytes(changed), good[:40], good[:4] + b"\x03\x00\x00\x00\xff\xff\xff\xff" + good[12:], b"Cr24",
                make_crx(signer, archive, claim=b"another key")):
        refused("bad_package", be.read_crx, bad)
    refused("old_package", be.read_crx, b"Cr24" + struct.pack("<II", 2, 4) + b"\0" * 40)
    # Asked for one extension, sent another one that is validly signed.
    store._fetch = lambda i, v: good
    refused("bad_package", store.prepare_ref, "a" * 32, "159.0.0.0")
    assert store.prepare_ref(ext_id, "159.0.0.0")["id"] == ext_id


@pytest.mark.parametrize("name", ["../out.js", "a/../../out.js", "/etc/out.js", "C:/out.js", "a\\..\\..\\out.js", "a//b.js"])
def test_no_file_lands_outside_its_folder(store, tmp_path, name):
    refused("bad_package", store.prepare_file, make_zip(files={name: "x"}))
    assert not list(tmp_path.rglob("out.js")) and not list(store.root.glob("pending-*"))


def test_links_and_bombs_in_a_package_are_refused(store, monkeypatch):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("manifest.json", json.dumps(MANIFEST))
        link = zipfile.ZipInfo("key")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(link, "/etc/passwd")
    refused("bad_package", store.prepare_file, out.getvalue())
    monkeypatch.setattr(be, "MAX_UNPACKED", 1000)
    refused("too_big", store.prepare_file, make_zip(files={"a.js": "x" * 5000}))
    monkeypatch.setattr(be, "MAX_FILES", 2)
    refused("too_big", store.prepare_file, make_zip(files={"a": "", "b": "", "c": ""}))
    assert not list(store.root.glob("pending-*")), "a refused package leaves nothing behind"


def test_only_what_chromium_can_run_is_taken(store):
    refused("old_manifest", store.prepare_file, make_zip({**MANIFEST, "manifest_version": 2}))
    refused("not_extension", store.prepare_file, make_zip({**MANIFEST, "theme": {"colors": {}}}))
    refused("bad_package", store.prepare_file, make_zip({**MANIFEST, "name": ""}))
    refused("bad_package", store.prepare_file, make_zip("[1]"))
    refused("bad_package", store.prepare_file, make_zip("{not json"))
    refused("bad_package", store.prepare_file, b"PK not a zip")
    refused("bad_package", store.prepare_file, b"")
    # A repository's zip wraps everything in one folder, and Chromium allows comments in the manifest.
    text = "\ufeff// mine\n" + json.dumps({**MANIFEST, "homepage_url": "https://a.vn/x"}) + "/* end */"
    assert store.prepare_file(make_zip(text, prefix="repo-main/"))["name"] == "Price check"


# ---------------------------------------------------------------- installing


def test_nothing_is_installed_before_the_owner_agrees(store):
    pending = store.prepare_file(make_zip())
    assert store.rows() == [] and pending["asks_more"] and pending["installed_version"] == ""
    assert pending["icon"] == "data:image/png;base64," + base64.b64encode(b"PNG").decode()
    done = store.commit(pending["token"])
    assert done["fresh"] and [(r["id"], r["enabled"]) for r in store.rows()] == [(done["id"], True)]
    refused("expired", store.commit, pending["token"])
    for bad in ("", None, "../../x", "0" * 16):
        refused("expired", store.commit, bad)
    other = store.prepare_file(make_zip({**MANIFEST, "name": "Other"}))
    store.discard(other["token"])
    refused("expired", store.commit, other["token"])


def test_the_installed_copy_runs_in_the_tabs_under_its_own_id(signer, store):
    store._fetch = lambda i, v: make_crx(signer, make_zip({**MANIFEST, "update_url": "https://clients2.google.com/x"},
                                                          {"js/bg.js": "1", "_metadata/verified_contents.json": "[]"}))
    ext_id = store.commit(store.prepare_ref(be.id_from_key(signer[1]), "1")["token"])["id"]
    folder = store.folder(ext_id)
    m = json.loads((folder / "manifest.json").read_text("utf-8"))
    assert be.id_from_key(base64.b64decode(m["key"])) == ext_id, "or Chromium would give it another ID"
    assert m["incognito"] == "split" and "update_url" not in m
    assert not (folder / "_metadata").exists(), "Chromium refuses an unpacked extension that has it"
    # The starter runs first, from the same folder as the extension's own script.
    assert m["background"]["service_worker"] == "js/javis-start.js"
    assert (folder / "js/javis-start.js").read_text("utf-8") == "importScripts('javis-first.js', 'bg.js');\n"
    assert "onInstalled" in (folder / "js/javis-first.js").read_text("utf-8")


def test_a_module_background_script_stays_a_module(store):
    m = {**MANIFEST, "background": {"service_worker": "/bg.js", "type": "module"}}
    folder = store.folder(store.commit(store.prepare_file(make_zip(m, {"bg.js": "1"}))["token"])["id"])
    assert (folder / "javis-start.js").read_text("utf-8") == "import './javis-first.js';\nimport './bg.js';\n"
    without = store.prepare_file(make_zip({k: v for k, v in MANIFEST.items() if k != "background"}))
    assert "background" not in json.loads((store.folder(store.commit(without["token"])["id"]) / "manifest.json").read_text())


def test_a_newer_file_replaces_the_old_one_and_asks_only_for_what_is_new(store):
    first = store.commit(store.prepare_file(make_zip())["token"])
    store.set_enabled(first["id"], False)
    same = store.prepare_file(make_zip({**MANIFEST, "version": "1.3"}))
    assert same["id"] == first["id"] and same["installed_version"] == "1.2" and not same["asks_more"]
    more = store.prepare_file(make_zip({**MANIFEST, "version": "1.4", "permissions": ["storage", "cookies"]}))
    assert more["asks_more"]
    done = store.commit(more["token"])
    assert not done["fresh"] and done["version"] == "1.4"
    assert [(r["version"], r["enabled"]) for r in store.rows()] == [("1.4", False)], "off stays off"


def test_turning_off_and_removing(store):
    i = store.commit(store.prepare_file(make_zip())["token"])["id"]
    assert store.enabled_ids() == [i]
    store.set_enabled(i, False)
    assert store.enabled_ids() == [] and store.public()[0]["enabled"] is False
    store.remove(i)
    assert store.rows() == [] and not (store.root / i).exists()
    refused("not_found", store.get, i)
    refused("not_found", store.remove, "../../etc")
    refused("not_found", store.set_enabled, i, True)


def test_there_is_a_most(store, monkeypatch):
    monkeypatch.setattr(be, "MAX_INSTALLED", 1)
    store.commit(store.prepare_file(make_zip())["token"])
    refused("too_many", store.commit, store.prepare_file(make_zip({**MANIFEST, "name": "Two"}))["token"])


def test_a_broken_package_is_refused_and_leaves_nothing(store):
    good = make_zip(files={"js/bg.js": "x" * 5000})
    broken = bytearray(make_deflated({"js/bg.js": "abc" * 5000}))
    at = broken.index(b"js/bg.js") + len("js/bg.js") + 4
    broken[at:at + 12] = b"\xff" * 12
    for data in (bytes(broken), make_zip({**MANIFEST, "action": "x", "options_ui": "y"}),
                 make_zip(json.dumps(MANIFEST).replace("Price check", "\\ud800")),
                 make_zip({**MANIFEST, "content_scripts": 5})):
        refused("bad_package", store.prepare_file, data)
        assert not [p for p in store.root.iterdir() if p.name.startswith("pending-")]
    assert store.prepare_file(good)["token"]


def test_every_way_to_say_all_sites_gets_the_heavy_line():
    for host in ("<all_urls>", "*://*/*", "*://*:*/*", "https://*:443/*", "http://*.com/*"):
        first = be.powers({"hosts": [host], "permissions": []})[0]
        assert first["heavy"], host
    assert not be.powers({"hosts": ["https://*.shopee.vn:*/*"], "permissions": []})[0]["heavy"]


def test_the_owner_reads_what_it_can_do_heaviest_first():
    def told(**m):
        row = {"permissions": m.get("permissions", []), "hosts": m.get("hosts", [])}
        return [(p["text"], p["heavy"]) for p in be.powers(row)]
    out = told(permissions=["storage", "tabs", "cookies", "newThing"], hosts=["https://*.shopee.vn/*", "<all_urls>"])
    assert [h for _, h in out] == [True, True, False, False] and "newThing" in out[-1][0]
    assert not any("storage" in t for t, _ in out), "harmless ones only make the list harder to read"
    assert "shopee.vn" in told(hosts=["https://*.shopee.vn/*"])[0][0]
    for wide in ("*://*/*", "https://*/*", "http://*.com/*"):
        assert told(hosts=[wide])[0][1], wide
    assert told(permissions=["storage"]) == []


def test_names_come_from_the_extensions_own_translations(store):
    m = {**MANIFEST, "name": "__MSG_appName__", "default_locale": "en", "description": "__MSG_none__"}
    row = store.prepare_file(make_zip(m, {"_locales/en/messages.json": '{"appname": {"message": "Hello"}}',
                                          "_locales/vi/messages.json": '{"appName": {"message": "Xin chào"}}'}))
    assert row["name"] == "Xin chào" and row["description"] == ""


# ---------------------------------------------------------------- into the running browser


def test_the_shell_swap_always_ends_with_the_real_manifest(store):
    i = store.commit(store.prepare_file(make_zip())["token"])["id"]
    folder = store.folder(i)
    real = (folder / "manifest.json").read_bytes()
    be.put_shell(folder, "Price check")
    shell = json.loads((folder / "manifest.json").read_text("utf-8"))
    assert shell["key"] == json.loads(real)["key"]
    assert not {"permissions", "host_permissions", "background", "content_scripts"} & set(shell)
    assert store.rows(), "the list does not lose it meanwhile"
    assert be.restore_manifest(folder) and (folder / "manifest.json").read_bytes() == real
    assert not be.restore_manifest(folder)


def test_the_shell_names_the_language_folder(store):
    # Chromium refuses a folder with _locales whose manifest has no default_locale: most Web Store extensions.
    m = dict(MANIFEST, name="__MSG_n__", default_locale="en")
    i = store.commit(store.prepare_file(make_zip(m, {"_locales/en/messages.json": '{"n": {"message": "Hi"}}'}))["token"])["id"]
    be.put_shell(store.folder(i), "Hi")
    assert json.loads((store.folder(i) / "manifest.json").read_text("utf-8"))["default_locale"] == "en"


class FakeChromium:
    """The chrome://extensions page and the DevTools commands ExtensionHost uses."""

    def __init__(self, store):
        self.store, self.log, self.have = store, [], {}
        self.host = None
        self.keeps_file_access = False

    async def call_quiet(self, method, params=None, session="", timeout=None):
        try:
            return await self.call(method, params, session, timeout)
        except bp.CdpError:
            return {}

    async def call(self, method, params=None, session="", timeout=None):
        p = params or {}
        if method == "Target.createTarget":
            assert p["url"] == "chrome://extensions/" and p["hidden"]
            self.host._controls["c1"] = "C"
            return {"targetId": "c1"}
        if method == "Extensions.uninstall":
            self.log.append(("uninstall", p["id"]))
            self.have.pop(p["id"], None)
        if method == "Extensions.loadUnpacked":
            m = json.loads((Path(p["path"]) / "manifest.json").read_text("utf-8"))
            i = be.id_from_key(base64.b64decode(m["key"]))
            self.log.append(("load", i, m["version"], not self.host.gate.is_set()))
            self.have[i] = {"id": i, "path": p["path"], "on": True, "files": self.have.get(i, {}).get("files", True),
                            "inc": True}
            return {"id": i}
        if method == "Runtime.evaluate":
            return {"result": {"value": self.value(p["expression"])}}
        return {}

    def value(self, js):
        if "getExtensionsInfo({" in js:
            return json.dumps(list(self.have.values()))
        ext_id = next((i for i in self.have if i in js), "")
        if "fileAccess: false" in js:
            m = json.loads((self.store.folder(ext_id) / "manifest.json").read_text("utf-8"))
            self.log.append(("lock", ext_id, m["version"]))
            self.have[ext_id]["files"] = self.keeps_file_access
        elif "setEnabled" in js:
            on = js.endswith("true)")
            self.log.append(("switch", ext_id, on))
            self.have[ext_id]["on"] = on
        elif ".reload(" in js:
            self.log.append(("reload", ext_id))
            return ""
        return True


@pytest.fixture
def running(store):
    chromium = FakeChromium(store)
    chromium.host = host.ExtensionHost(chromium, store, list)
    return chromium


def test_a_new_extension_loses_file_access_before_any_of_its_code_is_there(store, running):
    i = store.commit(store.prepare_file(make_zip())["token"])["id"]
    asyncio.run(running.host.sync())
    assert running.log == [("load", i, be.SHELL_VERSION, True), ("lock", i, "1.2")]
    assert running.host.failed == {} and running.host.gate.is_set()
    running.log.clear()
    asyncio.run(running.host.sync())
    assert running.log == [], "nothing changed, nothing is loaded again"


def test_one_that_can_still_read_the_machines_files_is_turned_off(store, running, monkeypatch):
    monkeypatch.setattr(host, "CHECK_S", 0.2)
    running.keeps_file_access = True
    i = store.commit(store.prepare_file(make_zip())["token"])["id"]
    asyncio.run(running.host.sync())
    assert running.log[-1] == ("switch", i, False) and running.host.failed[i]


def test_the_browser_follows_the_list(store, running):
    i = store.commit(store.prepare_file(make_zip())["token"])["id"]
    asyncio.run(running.host.sync())
    running.log.clear()
    store.set_enabled(i, False)
    asyncio.run(running.host.sync())
    store.set_enabled(i, True)
    asyncio.run(running.host.sync())
    asyncio.run(running.host.sync(reload=i))
    store.remove(i)
    asyncio.run(running.host.sync())
    assert running.log == [("switch", i, False), ("switch", i, True), ("reload", i), ("uninstall", i)]


def test_a_shell_left_by_a_crash_is_replaced(store, running):
    i = store.commit(store.prepare_file(make_zip())["token"])["id"]
    asyncio.run(running.host.sync())
    running.log.clear()
    be.put_shell(store.folder(i), "Price check")
    asyncio.run(running.host.sync())
    assert running.log == [("reload", i)]
    assert json.loads((store.folder(i) / "manifest.json").read_text("utf-8"))["version"] == "1.2"


def test_the_profile_starts_clean_after_a_kill(tmp_path):
    import os
    profile = tmp_path / "p"
    (profile / "Default").mkdir(parents=True)
    os.symlink("another-host-123", profile / "SingletonLock")
    (profile / "Default" / "Preferences").write_text(json.dumps({"extensions": {"settings": {
        "a" * 32: {"location": 4, "path": "/x"}, "b" * 32: {"location": 5, "path": "/y"}}}, "profile": "odd"}), "utf-8")
    host.seed_profile(profile, tmp_path / "dl")
    prefs = json.loads((profile / "Default" / "Preferences").read_text("utf-8"))
    assert not (profile / "SingletonLock").is_symlink(), "or Chromium takes it for a live browser and does not start"
    assert prefs["profile"]["default_content_setting_values"]["geolocation"] == 2
    assert prefs["download"]["default_directory"] == str(tmp_path / "dl")
    assert host.remembered(profile) == {"a" * 32}
    (profile / "Default" / "Preferences").write_text("{broken", "utf-8")
    host.seed_profile(profile, tmp_path / "dl")
    assert host.remembered(profile) == set()


def test_nothing_in_a_browser_with_extensions_reaches_this_machine():
    """The smoke test tries it for real; here the exceptions: Javis's port on any name, a proxy on this machine."""
    rules = bp.machine_rules(8765, {}).split(", ")
    assert rules[0] == "MAP *:8765 ~NOTFOUND"
    patterns = [r.split()[1] for r in rules]
    for host in ("localhost", "localhost.", "a.localhost.", "127.0.0.1", "127.1.2.3", "0.0.0.0", "::1", "169.254.169.254"):
        assert any(fnmatch.fnmatchcase(host, p) for p in patterns), host
    for host in ("0.gravatar.com", "127.example.com", "localhost.vn", "192.168.1.5", "10.0.0.1"):
        assert not any(fnmatch.fnmatchcase(host, p) for p in patterns), host
    assert "MAP *:443 ~NOTFOUND" not in bp.machine_rules(443, {}), "or no website opens"
    # A desktop whose way out is a proxy on the same machine still opens pages, and that is all it lets through.
    rules = bp.machine_rules(8765, {"http": "127.0.0.1:7890", "https": "socks5://[::1]:1080", "no": "localhost:3000", "vite_api": "http://localhost:3000",
                                    "all": "http://10.0.0.2:3128", "ftp": "http://127.0.0.1:8765"}).split(", ")
    assert [r for r in rules if "~" not in r] == ["MAP 127.0.0.1:7890 127.0.0.1:7890", "MAP [::1]:1080 [::1]:1080",
                                                  "MAP 127.0.0.1:8765 127.0.0.1:8765"]
    assert rules.index("MAP *:8765 ~NOTFOUND") == 0, "the first match counts, so Javis stays out of reach"
    for url in ("http://localhost:3000", "http://a.localhost/", "http://127.0.0.9", "http://[::1]:8/", "http://0.0.0.0/"):
        assert bp.on_this_machine(url), url
    for url in ("http://192.168.1.5", "https://localhost.vn", "about:blank", "http://[bad"):
        assert not bp.on_this_machine(url), url


def test_removing_one_takes_its_data_along_while_no_browser_runs(client):
    ids = []
    for name in ("One", "Two"):
        r = client.post("/browser/extensions/prepare-file", files={"file": ("x.zip", make_zip({**MANIFEST, "name": name}))})
        ids.append(client.post("/browser/extensions/install",
                               json={"token": r.json()["pending"]["token"]}).json()["installed"])
    profile = Path(client.panel.deps.state_dir()) / "browser-panel" / bp.EXT_PROFILE
    kept = [profile / "Default" / "Local Extension Settings" / i for i in ids]
    kept += [profile / "Default" / "IndexedDB" / f"chrome-extension_{i}_0.indexeddb.leveldb" for i in ids]
    for folder in kept:
        folder.mkdir(parents=True)
        (folder / "data").write_text("vault", "utf-8")
    assert client.post("/browser/extensions/remove", json={"id": ids[0]}).json()["ok"]
    assert [f.exists() for f in kept] == [False, True, False, True]
    assert client.post("/browser/extensions/remove", json={"id": ids[1]}).json()["ok"]
    assert not profile.exists()


# ---------------------------------------------------------------- endpoints


@pytest.fixture
def client(tmp_path, monkeypatch):
    app = FastAPI()
    panel = rb.register(app, rb.BrowserDeps(has_session=lambda r: True, brain_root=lambda b: str(tmp_path),
                                            kept_files=lambda root: set(), state_dir=lambda: tmp_path,
                                            javis_port=lambda: 1))
    monkeypatch.setattr(bp, "find_executable", lambda full=False: ("", "missing"))
    c = TestClient(app)
    c.panel = panel
    return c


def test_install_switch_and_remove_over_http(client):
    r = client.post("/browser/extensions/prepare-file", files={"file": ("x.zip", make_zip())}).json()
    assert r["ok"] and r["extensions"] == [] and r["pending"]["powers"]
    r = client.post("/browser/extensions/install", json={"token": r["pending"]["token"]}).json()
    i = r["installed"]
    assert [(x["id"], x["enabled"], x["error"]) for x in r["extensions"]] == [(i, True, "")] and r["full"] is False
    assert client.post("/browser/extensions/enable", json={"id": i, "on": False}).json()["extensions"][0]["enabled"] is False
    assert client.post("/browser/extensions/update", json={"id": i}).json()["code"] == "not_store"
    r = client.post("/browser/extensions/options", json={"id": i})
    assert r.status_code == 409 and r.json()["code"] == "no_extensions"
    assert client.post("/browser/extensions/remove", json={"id": i}).json()["extensions"] == []
    assert client.post("/browser/extensions/prepare", json={"ref": "https://evil.example"}).json()["code"] == "bad_ref"


def test_an_update_that_asks_for_more_waits_for_the_owner(client, signer):
    version = ["1.2", ["storage"]]
    client.panel.extensions._fetch = lambda i, v: make_crx(signer, make_zip(
        {**MANIFEST, "version": version[0], "permissions": version[1]}))
    i = be.id_from_key(signer[1])
    r = client.post("/browser/extensions/prepare", json={"ref": i}).json()
    client.post("/browser/extensions/install", json={"token": r["pending"]["token"]})
    assert client.post("/browser/extensions/update", json={"id": i}).json()["current"] is True
    version[0] = "1.3"
    r = client.post("/browser/extensions/update", json={"id": i}).json()
    assert r["installed"] == i and r["extensions"][0]["version"] == "1.3"
    version[:] = ["1.4", ["storage", "debugger"]]
    r = client.post("/browser/extensions/update", json={"id": i}).json()
    assert r["pending"]["asks_more"] and r["extensions"][0]["version"] == "1.3"


def test_one_chromium_refuses_is_not_kept(client, monkeypatch):
    seen = []

    class Ext:
        failed = {}

        async def sync(self, reload=""):
            seen.append(reload)
            self.failed = {i: "Invalid value" for i in client.panel.extensions.enabled_ids()}
    run = type("Run", (), {"ext": Ext()})()
    client.panel._run = run
    r = client.post("/browser/extensions/prepare-file", files={"file": ("x.zip", make_zip())}).json()
    r = client.post("/browser/extensions/install", json={"token": r["pending"]["token"]})
    client.panel._run = None
    assert r.status_code == 400 and r.json()["code"] == "not_loaded" and "Invalid value" in r.json()["error"]
    assert client.panel.extensions.rows() == [] and len(seen) == 2


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
