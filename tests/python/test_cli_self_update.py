"""Grok Build and Antigravity get an update box on the Models page, like Claude Code and Codex (2026-12-14).

    python tests/run.py cli_self_update

Grok Build never updated at all: Javis turns the CLI's own updater off for every turn and nothing else ran
`grok update`, so new Grok models never reached the picker. Antigravity was updated daily but only an environment
variable could stop it and the card said nothing about it. Checks the module (cli_self_update), the routes, the daily
loop and the card box.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-cli-self-upd-")
os.environ.pop("JAVIS_GROK_AUTO_UPDATE", None)
os.environ.pop("JAVIS_AGY_AUTO_UPDATE", None)

import agy_update  # noqa: E402
import antigravity_cli  # noqa: E402
import claude_update  # noqa: E402
import cli_self_update as csu  # noqa: E402
import grok_cli  # noqa: E402
import main  # noqa: E402

_fails = []


def check(name, cond, got=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(got) + "]") if got != "" and not cond else ""))
    if not cond:
        _fails.append(name)


class FakeCli:
    """`grok --version` and `grok update`: after a good update --version gives the new version."""

    def __init__(self, before, after, rc=0, out="Updated"):
        self.before, self.after, self.rc, self.out = before, after, rc, out
        self.updated = False
        self.env = None

    def version(self, cli):
        return self.after if self.updated else self.before

    def run(self, cli):
        self.env = dict(os.environ)
        self.updated = self.rc == 0
        return self.rc, self.out


_orig = (csu.version, csu._run_grok_update, grok_cli.find_grok_cli, antigravity_cli.find_antigravity_cli,
         claude_update._chay, main.provider_models_index)
try:
    grok_cli.find_grok_cli = lambda: "/home/u/.grok/bin/grok"

    # 1. Grok update moves the version and saves the try
    fake = FakeCli("0.2.1", "0.3.0")
    csu.version, csu._run_grok_update = fake.version, fake.run
    os.environ["GROK_DISABLE_AUTOUPDATER"] = "1"
    res = csu.update("grok", "manual")
    check("grok update: ok, from/to and changed", res.get("ok") and res.get("changed")
          and (res["from"], res["to"]) == ("0.2.1", "0.3.0"), res)
    st = csu.read_state("grok")
    check("grok: the last try is saved for the card", st.get("to") == "0.3.0" and st.get("reason") == "manual", st)
    check("grok: not due again right after a try", not csu.due("grok"))
    check("grok: due again after a day", csu.due("grok", time.time() + csu.PERIOD_S + 1))
    grok_cli._HELP_CACHE["ts"] = time.time()
    csu.update("grok", "manual")
    check("grok: a good update reads `grok --help` again (new flags)", grok_cli._HELP_CACHE["ts"] == 0.0)

    # 2. The variable that keeps the updater quiet in turns is left out of the update run itself
    real_run = _orig[1]
    seen = {}

    def _fake_subprocess_run(cmd, **kw):
        seen["cmd"], seen["env"] = cmd, kw.get("env") or {}

        class _R:
            returncode, stdout, stderr = 0, "Updated", ""
        return _R()
    import subprocess
    _sp = subprocess.run
    subprocess.run = _fake_subprocess_run
    try:
        rc, _ = real_run("/home/u/.grok/bin/grok")
    finally:
        subprocess.run = _sp
    check("grok: runs `grok update`", seen.get("cmd") == ["/home/u/.grok/bin/grok", "update"], seen.get("cmd"))
    check("grok: GROK_DISABLE_AUTOUPDATER is not passed to the update run",
          "GROK_DISABLE_AUTOUPDATER" not in seen.get("env", {}))
    os.environ.pop("GROK_DISABLE_AUTOUPDATER", None)

    # 3. A failure never raises, keeps the CLI's last line and the command to type
    fake = FakeCli("0.3.0", "0.3.0", rc=1, out="Checking...\npermission denied: /usr/local/bin/grok")
    csu.version, csu._run_grok_update = fake.version, fake.run
    res = csu.update("grok", "manual")
    check("grok failure: ok=False with the CLI's last line", not res.get("ok")
          and "permission denied" in (res.get("error") or ""), res)
    check("grok failure: names the command to type", res.get("manual") == "grok update", res)
    info = csu.info("grok")
    check("info: installed version, switch on by default, last try", info.get("found") and info.get("installed") == "0.3.0"
          and info.get("auto") is True and info.get("last", {}).get("ok") is False, info)

    # 3b. A second click while an update runs answers at once instead of queueing another `grok update`
    csu._LOCKS["grok"].acquire()
    try:
        res = csu.update("grok", "manual")
    finally:
        csu._LOCKS["grok"].release()
    check("grok busy: answers running at once", res.get("running") and not res.get("ok") and res.get("error"), res)
    csu._LOCKS["agy"].acquire()
    try:
        res = csu.update("agy", "manual")
        raw = csu.run_agy("tu_dong")
    finally:
        csu._LOCKS["agy"].release()
    check("agy busy: answers running at once", res.get("running") and not res.get("ok"), res)
    check("agy busy: the daily loop's call skips too", raw.get("dang_chay") and not raw.get("ok"), raw)

    # 4. No grok on the machine
    grok_cli.find_grok_cli = lambda: None
    res = csu.update("grok", "manual")
    check("grok missing: says so in words", not res.get("ok") and res.get("error") and res.get("manual"), res)
    check("info: found=False when grok is missing", csu.info("grok").get("found") is False)
    grok_cli.find_grok_cli = lambda: "/home/u/.grok/bin/grok"

    # 5. Antigravity goes through agy_update and comes back in the same English shape
    antigravity_cli.find_antigravity_cli = lambda: "/home/u/.local/bin/agy"
    state = {"updated": False}

    def _agy_run(cmd, timeout):
        class _R:
            pass
        r = _R()
        r.stderr = ""
        if cmd[1:] == ["update"]:
            state["updated"] = True
            r.returncode, r.stdout = 0, "Updated"
        else:
            r.returncode, r.stdout = 0, ("1.4.0" if state["updated"] else "1.3.5") + "\n"
        return r
    claude_update._chay = _agy_run
    csu.version = _orig[0]
    res = csu.update("agy", "manual")
    check("agy update: English shape from agy_update", res.get("ok") and res.get("changed")
          and (res["from"], res["to"]) == ("1.3.5", "1.4.0"), res)
    check("agy: the reason is saved in agy_update's own words", agy_update.doc_trang_thai().get("ly_do") == "tay",
          agy_update.doc_trang_thai())
    check("agy: read_state maps the reason back", csu.read_state("agy").get("reason") == "manual", csu.read_state("agy"))

    def _agy_fail(cmd, timeout):
        class _R:
            pass
        r = _R()
        r.stderr = ""
        r.returncode, r.stdout = (1, "network unreachable") if cmd[1:] == ["update"] else (0, "1.4.0\n")
        return r
    claude_update._chay = _agy_fail
    res = csu.update("agy", "manual")
    check("agy failure: error and the command to type", not res.get("ok") and res.get("manual") == "agy update", res)
    check("agy failure: the card's last try shows the failure",
          csu.info("agy").get("last", {}).get("ok") is False, csu.info("agy"))

    # 5b. `--version` runs without Javis's secrets, with Grok's updater quiet, and is kept until the binary changes
    import subprocess as _sp2
    calls = []
    _orig_run = _sp2.run

    def _ver_run(cmd, **kw):
        calls.append(kw.get("env") or {})

        class _R:
            returncode, stdout, stderr = 0, "grok 0.6.1\n", ""
        return _R()
    binp = os.path.join(os.environ["JAVIS_STATE_DIR"], "grok-bin")
    open(binp, "w").close()
    os.environ["JAVIS_TOKEN"] = "secret-for-test"
    _sp2.run = _ver_run
    try:
        v1, v2 = _orig[0](binp), _orig[0](binp)
        os.utime(binp, (time.time() + 50, time.time() + 50))
        _orig[0](binp)
    finally:
        _sp2.run = _orig_run
        os.environ.pop("JAVIS_TOKEN", None)
    check("version: read once, kept while the binary is the same, read again when it changes",
          v1 == v2 == "0.6.1" and len(calls) == 2, (v1, v2, len(calls)))
    check("version: Grok's updater stays off for `--version`", calls and calls[0].get("GROK_DISABLE_AUTOUPDATER") == "1")
    check("version: Javis's own secrets are not passed", calls and "JAVIS_TOKEN" not in calls[0])

    # 6. The switch and the environment variable
    check("switch: on when unset", csu.setting_on("grok", {"model": {}}))
    check("switch: off when saved false", not csu.setting_on("agy", {"model": {"agy_auto_update": False}}))
    os.environ["JAVIS_GROK_AUTO_UPDATE"] = "0"
    check("JAVIS_GROK_AUTO_UPDATE=0 turns grok off", not csu.enabled("grok", {"model": {}}) and csu.env_off("grok"))
    check("the grok variable leaves agy alone", csu.enabled("agy", {"model": {}}))
    os.environ.pop("JAVIS_GROK_AUTO_UPDATE", None)

    # 7. The route drops the model list cache only when the version moved, and names new models
    fake = FakeCli("0.3.0", "0.4.0")
    csu.version, csu._run_grok_update = fake.version, fake.run

    async def _models(pid, refresh=False):
        return {"models": ["grok-4", "grok-5"], "live": True}
    main.provider_models_index = _models
    main._PROV_MODELS_CACHE["grok-cli"] = {"ids": ["grok-4"], "ts": time.time()}
    res = asyncio.run(main._update_self_cli("grok", "manual"))
    check("route: a new version reads the list again and names the new model", res.get("new_models") == ["grok-5"]
          and res.get("models") == 2, res)
    fake = FakeCli("0.4.0", "0.4.0")
    csu.version, csu._run_grok_update = fake.version, fake.run
    main._PROV_MODELS_CACHE["grok-cli"] = {"ids": ["grok-4"], "ts": time.time()}
    asyncio.run(main._update_self_cli("grok", "manual"))
    check("route: the same version keeps the list cache", "grok-cli" in main._PROV_MODELS_CACHE)

    async def _fallback(pid, refresh=False):
        return {"models": ["grok-4", "grok-old"], "live": False}
    main.provider_models_index = _fallback
    fake = FakeCli("0.4.0", "0.5.0")
    csu.version, csu._run_grok_update = fake.version, fake.run
    main._PROV_MODELS_CACHE["grok-cli"] = {"ids": ["grok-4"], "ts": time.time()}
    res = asyncio.run(main._update_self_cli("grok", "manual"))
    check("route: the built-in fallback list is not reported as new models", res.get("new_models") == [], res)
finally:
    (csu.version, csu._run_grok_update, grok_cli.find_grok_cli, antigravity_cli.find_antigravity_cli,
     claude_update._chay, main.provider_models_index) = _orig

# 8. Wiring in the server and on the card
src = (SERVER / "main.py").read_text(encoding="utf-8")
check("routes: POST /grok/update and /antigravity/update",
      '@app.post("/grok/update")' in src and '@app.post("/antigravity/update")' in src)
loop = src[src.index("async def _grok_daily_update"):src.index("async def _grok_daily_update") + 1200]
check("daily grok loop checks the switch, the day and the binary",
      'cli_self_update.enabled("grok")' in loop and 'cli_self_update.due("grok")' in loop)
check("the agy daily loop follows the card switch", 'cli_self_update.setting_on("agy")' in src)
check("/cli/updates carries grok and agy", "for name in cli_self_update.NAMES:" in src)
access = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
flat = json.dumps(access)
check("route access: both update routes are owner only",
      '"POST /grok/update": "owner"' in flat and '"POST /antigravity/update": "owner"' in flat)

js = (ROOT / "dashboard" / "cli-updates.js").read_text(encoding="utf-8")
check("card JS: draws a box for grok and agy", 'drawSelf(el, "grok"' in js and 'drawSelf(el, "agy"' in js)
check("card JS: the buttons call the new routes", '"/grok/update"' in js and '"/antigravity/update"' in js)
check("card JS: Codex's quiet daily look (checked_ts) counts as the last check", "last.checked_ts" in js)
check("card JS: no answer from /cli/updates still draws the Claude Code box",
      "if (el.isConnected && el._ccDraw) el._ccDraw();" in js)
check("card JS: no command to type on the update boxes (owner's ask)", "function manual(" not in js and "cx_upd_manual" not in js)
cfg_src = (SERVER / "config.py").read_text(encoding="utf-8")
check("daily update on by default for all four plan CLIs",
      all(f'"{k}": True' in cfg_src for k in ("claude_auto_update", "codex_auto_update", "grok_auto_update", "agy_auto_update")))
cm = (ROOT / "dashboard" / "console-models.js").read_text(encoding="utf-8")
claude_box = cm[cm.index("function drawClaudeUpdate("):cm.index("function drawClaudeUpdate(") + 2600]
check("one design: the Claude Code box is drawn with the shared frame", "U.frame({" in claude_box)
check("one design: Codex, Grok Build and Antigravity share one drawer",
      "function drawCli(" in js and 'drawCli(el, "codex"' in js and "box.innerHTML = frame({" in js)
check("one design: every box shows the version, Docker included", "o.ver" in js and 'U.frame({ k: K, ver, docker:' in claude_box)
check("cards: a box for each update", 'id="grokUpd"' in cm and 'id="agyUpd"' in cm)
for lang in ("vi", "en"):
    d = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    keys = ("models.gk_upd_btn", "models.ag_upd_btn", "models.gk_auto_label", "models.ag_auto_label",
            "models.su_last_fail")
    check(f"i18n {lang}: the new keys", all(d.get(k) for k in keys), [k for k in keys if not d.get(k)])

print()
if _fails:
    print(f"FAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("ALL OK")
