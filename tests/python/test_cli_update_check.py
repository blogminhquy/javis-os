"""Claude Code and Codex: a newer version on npm shows on the card, updates in one press, and by itself on page open.

    python tests/run.py cli_update_check

2026-12-08: the ChatGPT card said "0 model, Codex is probably too old, run npm i -g @openai/codex@latest" and had no
button for it, and the Claude Code card only updated blind once a day. Now the Models page asks GET /cli/updates when it
opens: installed version against npm's `latest`, and with the switch on the server updates right away (once per new
version, never in a loop). Codex gets an update button and a switch like Claude Code's.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-cli-upd-")

import claude_cli  # noqa: E402
import claude_update  # noqa: E402
import cli_updates  # noqa: E402
import codex_update  # noqa: E402
import deploy_info  # noqa: E402
import npm_latest  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- npm_latest: remembered for a while, a failure is "" and never raises ----
_orig_fetch = npm_latest._fetch
calls = []
npm_latest._fetch = lambda pkg: calls.append(pkg) or "1.2.3"
try:
    check("latest reads the registry", npm_latest.latest("@x/y", now=1000.0) == "1.2.3")
    npm_latest.latest("@x/y", now=1000.0 + 60)
    check("a second look within minutes is not a second request", calls == ["@x/y"], calls)
    npm_latest.latest("@x/y", fresh=True, now=1000.0 + 61)
    check("fresh asks again", len(calls) == 2, calls)

    def _boom(pkg):
        raise OSError("offline")
    npm_latest._fetch = _boom
    check("offline gives '' instead of an error", npm_latest.latest("@a/b", now=5000.0) == "")
finally:
    npm_latest._fetch = _orig_fetch

# ---- the page-open rule ----
check("newer: 0.153.4 < 0.174.0", cli_updates.newer("0.153.4", "0.174.0"))
check("not newer when equal", not cli_updates.newer("0.174.0", "0.174.0"))
check("not newer when npm could not be read", not cli_updates.newer("0.153.4", ""))
info = {"auto": True, "can_update": True, "newer": True, "latest": "0.174.0"}
now = 100000.0
check("switch on + newer + no recent try = update now", cli_updates.auto_due(info, {}, now))
check("switch off = never by itself", not cli_updates.auto_due(dict(info, auto=False), {}, now))
check("Docker Claude (cannot update) = never", not cli_updates.auto_due(dict(info, can_update=False), {}, now))
check("a try a few minutes ago = wait", not cli_updates.auto_due(info, {"ts": now - 60}, now))
check("CANARY: the same version already tried = no loop on every page open",
      not cli_updates.auto_due(info, {"ts": now - 7200, "for_latest": "0.174.0", "ok": False}, now))
check("a newer release than the one tried = try again",
      cli_updates.auto_due(info, {"ts": now - 7200, "for_latest": "0.170.0"}, now))


# ---- codex_update: how it installs ----
class _Fake:
    """Stands in for `codex --version` and npm: after a successful install the version moves."""

    def __init__(self, before, after, results):
        self.ver, self.after, self.results, self.cmds = before, after, list(results), []
        self.broken = 0      # how many more installs leave a copy that cannot run

    def run(self, cmd, timeout=0):
        if cmd[-1] == "--version":
            return (0, "codex-cli " + (self.ver or "")) if not self.broken else (1, "Error: Missing optional dependency X")
        self.cmds.append(cmd)
        rc, out = self.results.pop(0)
        if rc == 0:
            self.ver = self.after
            self.broken = max(0, self.broken - 1)
        return rc, out

    def version(self, path):
        return tuple(int(x) for x in self.ver.split(".")) if self.ver else None


orig = (codex_update._run, claude_cli._codex_version, claude_cli.find_codex_cli, deploy_info.deploy_mode,
        codex_update._npm_command, codex_update.shutil.which, os.name)
try:
    claude_cli.find_codex_cli = lambda: "/usr/local/bin/codex"
    codex_update._npm_command = lambda: ["npm"]
    deploy_info.deploy_mode = lambda: "native"

    fake = _Fake("0.153.4", "0.174.0", [(0, "added 1 package")])
    codex_update._run, claude_cli._codex_version = fake.run, fake.version
    res = codex_update.update("manual", "0.174.0")
    check("update moves the version and says so", res.get("ok") and res.get("changed")
          and (res["from"], res["to"]) == ("0.153.4", "0.174.0"), res)
    check("npm install -g @openai/codex@latest", fake.cmds[0] == ["npm", "install", "-g", "@openai/codex@latest"],
          fake.cmds)
    state = codex_update.read_state()
    check("the try is kept, with the version it aimed at", state.get("for_latest") == "0.174.0" and state.get("ts"))
    check("just tried = not due for the daily pass", not codex_update.due())

    if os.name != "nt":
        fake = _Fake("0.153.4", "0.174.0", [(243, "npm error code EACCES\nnpm error A complete log of this run"),
                                             (0, "added 1 package")])
        codex_update._run, claude_cli._codex_version = fake.run, fake.version
        res = codex_update.update("page_open", "0.174.0")
        check("CANARY: no write access to the global npm folder = install into ~/.local instead",
              res.get("ok") and len(fake.cmds) == 2 and "--prefix" in fake.cmds[1]
              and str(codex_update.user_prefix()) in fake.cmds[1], fake.cmds)

    deploy_info.deploy_mode = lambda: "docker"
    fake = _Fake("0.153.4", "0.174.0", [(0, "ok")])
    codex_update._run, claude_cli._codex_version = fake.run, fake.version
    res = codex_update.update("page_open", "0.174.0")
    check("Docker: straight to ~/.local (the image's npm folder belongs to root)",
          res.get("ok") and fake.cmds[0][fake.cmds[0].index("--prefix") + 1] == str(codex_update.user_prefix()),
          fake.cmds)
    deploy_info.deploy_mode = lambda: "native"

    fake = _Fake("0.153.4", "0.174.0", [(1, "npm error code ENETUNREACH\nnpm error network down\n"
                                            "npm error A complete log of this run can be found in: /x.log")])
    codex_update._run, claude_cli._codex_version = fake.run, fake.version
    res = codex_update.update("manual", "0.174.0")
    check("a failure never raises, says npm's reason, not the log path",
          not res.get("ok") and "ENETUNREACH" in res.get("error", "") and "complete log" not in res["error"], res)
    check("a failure hands the one command to type", res.get("manual") == "npm install -g @openai/codex@latest")

    fake = _Fake("0.153.4", "0.153.4", [(0, "added 1 package")])
    fake.after = "0.153.4"
    codex_update._run, claude_cli._codex_version = fake.run, fake.version
    res = codex_update.update("manual", "0.174.0")
    check("installed but Javis still runs the old copy = said plainly, not 'done'",
          not res.get("ok") and "0.153.4" in res.get("error", ""), res)

    fake = _Fake("0.153.4", "0.174.0", [(1, "npm error code EBUSY\nnpm error resource busy or locked, rename "
                                            "'C:\\Users\\x\\AppData\\Roaming\\npm\\node_modules\\@openai\\codex'")])
    codex_update._run, claude_cli._codex_version = fake.run, fake.version
    res = codex_update.update("page_open", "0.174.0")
    check("Windows: Codex in use (a chat turn) = a plain sentence, not npm's EBUSY line",
          not res.get("ok") and "EBUSY" not in res.get("error", "") and res.get("error"), res)
    check("in use is not a lasting failure: the page-open check may try that version again",
          not res.get("for_latest") and cli_updates.auto_due(
              {"auto": True, "can_update": True, "newer": True, "latest": "0.174.0"},
              codex_update.read_state(), time.time() + cli_updates.RECENT_TRY_S + 1))

    # #2706: npm said fine, but the package with the real program is missing
    fake = _Fake("0.179.0", "0.180.0", [(0, "added 1 package"), (0, "added 2 packages")])
    fake.broken = 2
    codex_update._run, claude_cli._codex_version = fake.run, fake.version
    res = codex_update.update("manual", "0.180.0")
    check("a new copy that cannot run is installed once more", len(fake.cmds) == 2 and "--force" in fake.cmds[1]
          and res.get("ok"), (fake.cmds, res))
    fake = _Fake("0.179.0", "0.179.0", [(0, "added 1 package"), (0, "added 1 package")])
    fake.broken = 5
    codex_update._run, claude_cli._codex_version = fake.run, fake.version
    res = codex_update.update("manual", "0.180.0")
    check("still broken = the copy's own error is shown", not res.get("ok")
          and "Missing optional dependency" in res.get("error", ""), res)
    deploy_info.deploy_mode = lambda: "docker"
    check("Docker: the command to type goes to ~/.local", "--prefix ~/.local" in codex_update.manual_command())
    deploy_info.deploy_mode = lambda: "native"

    # #2675: npm from Homebrew's Node puts Codex under /opt/homebrew too
    check("npm's Codex under /opt/homebrew is not Homebrew's Codex",
          not codex_update._is_brew("/opt/homebrew/lib/node_modules/@openai/codex/bin/codex.js"))

    claude_cli.find_codex_cli = lambda: "/opt/homebrew/Cellar/codex/0.150.0/bin/codex"
    codex_update.shutil.which = lambda name, *a, **k: "/opt/homebrew/bin/brew" if name == "brew" else None
    fake = _Fake("0.150.0", "0.174.0", [(0, "upgraded")])
    codex_update._run, claude_cli._codex_version = fake.run, fake.version
    res = codex_update.update("manual", "0.174.0")
    check("Homebrew Codex = brew upgrade codex", fake.cmds[0][1:] == ["upgrade", "codex"] and res.get("ok"), fake.cmds)
    check("Homebrew manual command", codex_update.manual_command() == "brew upgrade codex")
finally:
    (codex_update._run, claude_cli._codex_version, claude_cli.find_codex_cli, deploy_info.deploy_mode,
     codex_update._npm_command, codex_update.shutil.which, _) = orig

# ---- the daily pass: a look that finds nothing newer waits a day, not an hour ----
st_path = codex_update._state_path()
st_path.unlink(missing_ok=True)
check("never looked = due", codex_update.due())
codex_update.mark_checked(now=50000.0)
check("looked, nothing newer = not due an hour later", not codex_update.due(now=50000.0 + 3600))
check("due again a day later", codex_update.due(now=50000.0 + codex_update.PERIOD_S + 1))
main_src0 = (SERVER / "main.py").read_text(encoding="utf-8")
check("CANARY: the daily loop updates Codex too", '_update_codex("auto"' in main_src0
      and "codex_update.mark_checked()" in main_src0)

# ---- npm is found in Node's usual folders, not only on PATH (Windows exe install) ----
orig_tb = claude_cli.tim_binary
try:
    claude_cli.tim_binary = lambda name: {"npm": "/opt/node/bin/npm"}.get(name)
    check("npm found through claude_cli.tim_binary", os.name == "nt" or codex_update._npm_command() == ["/opt/node/bin/npm"])
finally:
    claude_cli.tim_binary = orig_tb

# ---- the switch ----
check("switch missing = on", codex_update.setting_on({"model": {}}))
check("switch off is respected", not codex_update.setting_on({"model": {codex_update.SETTING_KEY: False}}))
os.environ["JAVIS_CODEX_AUTO_UPDATE"] = "0"
check("JAVIS_CODEX_AUTO_UPDATE=0 wins over the switch", not codex_update.enabled({"model": {}}))
del os.environ["JAVIS_CODEX_AUTO_UPDATE"]

# ---- claude_update keeps the version it aimed at ----
orig_c = (claude_update._chay, claude_cli.find_claude_cli, deploy_info.deploy_mode)
try:
    class _R:
        def __init__(self, rc, out):
            self.returncode, self.stdout, self.stderr = rc, out, ""
    claude_cli.find_claude_cli = lambda: "/usr/local/bin/claude"
    deploy_info.deploy_mode = lambda: "native"
    claude_update._chay = lambda cmd, timeout: _R(0, "2.1.337 (Claude Code)")
    res = claude_update.cap_nhat("page_open", "2.1.340")
    check("claude update remembers for_latest", res.get("for_latest") == "2.1.340"
          and claude_update.doc_trang_thai().get("for_latest") == "2.1.340", res)
finally:
    claude_update._chay, claude_cli.find_claude_cli, deploy_info.deploy_mode = orig_c

# ---- the page: routes, card box, strings ----
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
check("GET /cli/updates exists", '@app.get("/cli/updates")' in main_src)
check("POST /codex/update exists", '@app.post("/codex/update")' in main_src)
check("the Codex switch is saved by POST /settings", "codex_update.SETTING_KEY in patch" in main_src)
# 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
js = (ROOT / "dashboard" / "console-models.js").read_text(encoding="utf-8")
cu = (ROOT / "dashboard" / "cli-updates.js").read_text(encoding="utf-8")
html = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
check("the ChatGPT card has the Codex update box", 'id="codexUpd"' in js)
check("CANARY: opening the Models page looks for new versions (auto=1)",
      "JavisCliUpdates.load(el, true" in js and '"/cli/updates" + (auto ? "?auto=1" : "")' in cu)
check("the update button posts /codex/update",
      'url: "/codex/update"' in cu and 'fetch(url, { method: "POST" })' in cu)
check("cli-updates.js loads with the lazy group models, not at start-up",
      '"/static/cli-updates.js?v=' in html and '<script src="/static/cli-updates.js' not in html
      and html.index('"models": [') < html.index('"/static/cli-updates.js'))
for lang in ("vi", "en"):
    d = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    for key in ("models.cli_upd_newer", "models.cli_upd_to", "models.cli_upd_auto_running", "models.cli_upd_auto_done",
                "models.cx_upd_btn", "models.cx_upd_ver", "models.cx_auto_label",
                "models.cx_auto_info", "models.cx_auto_env_off"):
        check(f"{lang}: {key}", bool(d.get(key)))

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    raise SystemExit(1)
print("ALL OK")
