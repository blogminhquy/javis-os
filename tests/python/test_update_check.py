"""Installed packs and plugins are checked against a new core before it is installed (C2, 2026-12-15).

    python tests/run.py update_check      (no network: the release's plugin_api.py is served by a mock transport)

Contract:
1. plugin_api: a Javis offers plugin API numbers OLDEST..VERSION. A plugin stating none works with every number. The
   range of a release is read from the text of its plugin_api.py without running it; a release from before OLDEST
   existed offers 1..VERSION.
2. packs.compat_with(version): the installed, enabled packs whose `compat.app` range leaves `version` out.
3. update_check.conflicts: those packs, plus every plugin running now and not shipped with the app (pack, user,
   brain) whose `requires_api` the new range leaves out. A release whose plugin_api.py cannot be read checks only the
   packs. A plugin refused for a retired number says so.
4. POST /update: when the latest version is newer and something would stop, it answers 409 with `packs_conflict` and
   the reason, starts nothing and frees the update claim. Sent again with {"accept_packs": true}, it goes on. Nothing
   to warn about, or no newer version: it goes on as before. The check is asked last: an update refused for another
   reason (a self-built Docker image) gets that refusal, not a question it cannot act on.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-update-check-"))
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
(_TMP / "brains" / "Work").mkdir(parents=True)

import httpx                # noqa: E402
import main                 # noqa: E402
import packs                # noqa: E402
import plugin_api           # noqa: E402
import plugins_host         # noqa: E402
import update_check         # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. the plugin API range ----
check("1. a plugin stating no number works with any range", plugin_api.supports({}, 5, 5))
check("1. a number inside the range works", plugin_api.supports({"requires_api": 2}, 3, 2))
check("1. a number above the range does not", not plugin_api.supports({"requires_api": 4}, 3, 2))
check("1. a number the range retired does not", not plugin_api.supports({"requires_api": 1}, 3, 2))
check("1. this Javis offers OLDEST..VERSION", plugin_api.OLDEST <= plugin_api.VERSION
      and plugin_api.supports({"requires_api": plugin_api.OLDEST})
      and plugin_api.supports({"requires_api": plugin_api.VERSION}))
check("1. a release's range read from its text", plugin_api.api_range("x = 1\nVERSION = 3\nOLDEST = 2  # note\n")
      == (3, 2))
check("1. a release from before OLDEST offers 1..VERSION", plugin_api.api_range("VERSION = 2\n") == (2, 1))
check("1. text with no VERSION gives nothing", plugin_api.api_range("OLDEST = 1\n") is None
      and plugin_api.api_range("") is None)
check("1. an indented or quoted VERSION is not read", plugin_api.api_range("  VERSION = 9\nx = 'VERSION = 9'\n") is None)
own = (Path(SERVER) / "plugin_api.py").read_text(encoding="utf-8")
check("1. this Javis's own file reads as its own range", plugin_api.api_range(own)
      == (plugin_api.VERSION, plugin_api.OLDEST))

# ---- 2. packs ----
PACKS = Path(os.environ["JAVIS_STATE_DIR"]) / "packs"


def make_pack(pid, rng, enabled=True):
    d = PACKS / pid
    d.mkdir(parents=True, exist_ok=True)
    (d / "javis-pack.yaml").write_text(
        f"format: javis-pack\nspec: 1\nid: {pid}\nversion: 1.0.0\nname: {{vi: Gói {pid}, en: Pack {pid}}}\n"
        f"compat: {{app: \"{rng}\"}}\n", encoding="utf-8")
    led = json.loads(packs.LEDGER.read_text()) if packs.LEDGER.exists() else {}
    led[pid] = {"enabled": enabled}
    packs.LEDGER.parent.mkdir(parents=True, exist_ok=True)
    packs.LEDGER.write_text(json.dumps(led))
    packs.invalidate()


make_pack("old-pack", ">=0.1.0 <1.0.0")
make_pack("wide-pack", ">=0.1.0")
make_pack("off-pack", ">=0.1.0 <1.0.0", enabled=False)
make_pack("dead-pack", ">=99.0.0")   # does not load on this version already
ids = [p["id"] for p in packs.installed() if p.get("ok")]
check("2. (the packs load on this version)", {"old-pack", "wide-pack"} <= set(ids), packs.installed())
bad = packs.compat_with("1.2.0")
check("2. a pack whose range leaves the new version out is named", [p["id"] for p in bad] == ["old-pack"], bad)
check("2. with its range and its name", bad and bad[0]["range"] == ">=0.1.0 <1.0.0" and bad[0]["name"] == "Gói old-pack",
      bad)
check("2. named in the language asked for", [p["name"] for p in packs.compat_with("1.2.0", "en")] == ["Pack old-pack"])
check("2. a version inside every range names nothing", packs.compat_with("0.900.0") == [])
check("2. a pack that does not load today, or is turned off, is not named (the update changes nothing for it)",
      not any(p["id"] in ("dead-pack", "off-pack") for p in packs.compat_with("1.2.0")))

# ---- 3. plugins ----


def make_plugin(base, slug, need, enabled=True):
    d = Path(base) / slug
    d.mkdir(parents=True, exist_ok=True)
    (d / "plugin.yaml").write_text(f"name: {slug}\nenabled: {'true' if enabled else 'false'}\nrequires_api: {need}\n",
                                   encoding="utf-8")
    (d / "plugin.py").write_text("def register(ctx):\n    pass\n", encoding="utf-8")


make_plugin(plugins_host.GLOBAL_DIR, "old-user", plugin_api.VERSION)
make_plugin(plugins_host.GLOBAL_DIR, "off-user", plugin_api.VERSION, enabled=False)
make_plugin(plugins_host.GLOBAL_DIR, "any-user", 0)
brain_plugins = plugins_host.vault_plugins_dir(str(_TMP / "brains" / "Work"))
make_plugin(brain_plugins, "old-brain", plugin_api.VERSION)
NEXT = f"VERSION = {plugin_api.VERSION + 1}\nOLDEST = {plugin_api.VERSION + 1}\n"
got = update_check.conflicts("1.2.0", NEXT, [str(_TMP / "brains" / "Work")])
names = sorted((i["kind"], i["id"]) for i in got["items"])
check("3. packs and plugins the new core would not load are named",
      names == [("pack", "old-pack"), ("plugin", "old-brain"), ("plugin", "old-user")], got)
check("3. a turned-off plugin and one stating no number are not", not any(i["id"] in ("off-user", "any-user")
                                                                          for i in got["items"]))
check("3. bundled plugins update with the core and are never named", not any(
    p.get("source") == "bundled" and p.get("slug") == i["id"] for p in plugins_host.describe() for i in got["items"]))
got = update_check.conflicts("0.900.0", None, [])
check("3. a release whose plugin_api.py cannot be read checks the packs only",
      got == {"items": [], "api_unknown": True}, got)

_describe = plugins_host.describe
plugins_host.describe = lambda root=None: [
    {"source": "bundled", "dir": "/b", "slug": "core-tool", "enabled": True, "loaded": True, "requires_api": 999},
    {"source": "user", "dir": "/u", "slug": "held-back", "enabled": True, "loaded": False, "requires_api": 999},
    {"source": "user", "dir": "/r", "slug": "running", "enabled": True, "loaded": True, "requires_api": 999}]
try:
    got = update_check.plugin_conflicts(plugin_api.VERSION, plugin_api.OLDEST)
finally:
    plugins_host.describe = _describe
check("3. only a running plugin not shipped with the app is named (bundled and held-back ones are not)",
      [i["id"] for i in got] == ["running"], got)

make_plugin(plugins_host.GLOBAL_DIR, "retired", 1)
_api = (plugin_api.VERSION, plugin_api.OLDEST)
plugin_api.VERSION, plugin_api.OLDEST = _api[0] + 1, _api[0] + 1
plugins_host._cache.clear()
try:
    why = plugins_host._load_all(None, scope_vault=False)["errors"].get("retired", "")
finally:
    plugin_api.VERSION, plugin_api.OLDEST = _api
    plugins_host._cache.clear()
    import shutil
    shutil.rmtree(Path(plugins_host.GLOBAL_DIR) / "retired")
check("3. a plugin built for a retired number is told to update the plugin, not Javis",
      "API 1" in why and f"{_api[0] + 1}-{_api[0] + 1}" in why, why)

# ---- 4. POST /update ----
cfg = main.cfgmod.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), main.cfgmod.hash_password("matkhau-chu-1")))}
main.cfgmod.write_settings(cfg)
owner = TestClient(main.app, cookies={"javis_session": main.cfgmod.new_session("", "")}, headers={"host": "localhost"})
LATEST = {"v": "1.2.0"}


async def fake_latest(cur=""):
    return LATEST["v"], None


main._latest_remote_version = fake_latest
main._read_version = lambda: "0.900.0"
SERVED = []
API = {"text": NEXT}
_RealClient = httpx.AsyncClient


def serve(request):
    SERVED.append(str(request.url))
    if request.url.path.endswith("/server/plugin_api.py"):
        return httpx.Response(200, text=API["text"])
    return httpx.Response(404)


httpx.AsyncClient = lambda *a, **k: _RealClient(transport=httpx.MockTransport(serve))
# Past the check, the update starts on an official Docker image through a fake Watchtower.
STARTED = []


async def _yes(*a, **k):
    return True


async def fake_watchtower(token, started_at):
    STARTED.append(started_at)


main._deploy_mode = lambda: "docker"
main.deploy_info.image_source = lambda: "git.javisos.com/javis-os"
main._watchtower_reachable = _yes
main._docker_image_published = _yes
main._watchtower_update = fake_watchtower


def went_on(r):
    ok = r.status_code == 200 and r.json().get("ok") is True and r.json().get("mode") == "docker"
    main._write_update_state({"phase": "idle"})   # the fake Watchtower never finishes: free the claim for the next
    return ok


r = owner.post("/update")
body = r.json()
check("4. something would stop: 409 with the list", r.status_code == 409 and body.get("packs_conflict"), r.text)
check("4. the release's plugin_api.py was read from where releases live",
      any(u == f"{main.RELEASE_RAW}/server/plugin_api.py" for u in SERVED), SERVED)
check("4. the reason names them", "old-pack" in body.get("error", "") or "Gói old-pack" in body.get("error", ""), body)
check("4. nothing started and the claim is free", main._read_update_state().get("phase") == "idle" and not STARTED,
      main._read_update_state())
r = owner.post("/update", content=json.dumps({"accept_packs": True}), headers={"content-type": "application/json"})
check("4. the owner updates anyway: it goes on past the check", went_on(r) and len(STARTED) == 1, r.text)
r = owner.post("/update", content=json.dumps({"accept_packs": "yes"}))
check("4. only a real true goes past", r.status_code == 409, r.text)
r = owner.post("/update", content=b'{"accept_packs": true' + b" " * 5000 + b"}")
check("4. an oversized body is not taken as consent, even one that says true", r.status_code == 409, r.text)
main.deploy_info.image_source = lambda: ""
r = owner.post("/update")
check("4. the check is asked last: a self-built image gets its own refusal", r.status_code == 400
      and r.json().get("self_built") and not r.json().get("packs_conflict"), r.text)
main.deploy_info.image_source = lambda: "git.javisos.com/javis-os"
LATEST["v"] = "0.950.0"
API["text"] = own
r = owner.post("/update")
check("4. nothing would stop: it goes on as before", went_on(r), r.text)
LATEST["v"] = "0.900.0"
API["text"] = NEXT   # the plugins WOULD stop on that API, but there is no newer version to update to
r = owner.post("/update")
check("4. no newer version: no check", went_on(r), r.text)
# The UI language of the device asking names the packs.
LATEST["v"] = "1.2.0"
r = owner.post("/update", cookies={"javis_lang": "en"})
check("4. the warning names packs in the language of the page", r.status_code == 409
      and "Pack old-pack" in r.json().get("error", ""), r.text)

# The native and Windows path (a git checkout spawning updater.py) asks the same question, last.
import subprocess  # noqa: E402
SPAWNED = []
_popen = subprocess.Popen
subprocess.Popen = lambda args, **kw: SPAWNED.append(args)
main._deploy_mode = lambda: "native"
main._is_git_checkout = lambda root: True
main._git_head = lambda root: "0" * 40
try:
    r = owner.post("/update")
    check("4. a native install is asked too: 409, nothing spawned, claim free", r.status_code == 409
          and r.json().get("packs_conflict") and not SPAWNED and main._read_update_state().get("phase") == "idle",
          r.text)
    r = owner.post("/update", content=json.dumps({"accept_packs": True}))
    check("4. and updating anyway starts the updater", r.status_code == 200 and r.json().get("mode") == "native"
          and len(SPAWNED) == 1, r.text)
finally:
    subprocess.Popen = _popen
    main._write_update_state({"phase": "idle"})
check("4. the route stays owner-only", main.access.route_class("POST", "/update") == main.access.OWNER)
httpx.AsyncClient = _RealClient

print()
if _fails:
    print(f"FAIL: {len(_fails)}")
    raise SystemExit(1)
print("All checks passed")
