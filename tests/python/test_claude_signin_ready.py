"""Claude Code signs in on every machine, whatever version it had (owner's report 2026-11-30).

    python tests/run.py claude_signin_ready     (no network, no real CLI)

Owner that day, with a screenshot of the Claude Code card ("Not signed in", and under Connect Claude: "This machine
cannot get the token automatically. Open a terminal, run claude setup-token, then paste the token here"): many owners
could not sign in after updating Javis. Three causes, each checked here:

  1. The card drew Connect Claude from `auth_token_auto`, which /claude/status never sent, so a machine without a
     pseudo-terminal (Windows) got a `setup-token` button that could only fail. /claude/status now says it, and there
     Connect Claude is the full `claude auth login` (it runs with plain pipes), for extra accounts too.
  2. `claude auth` exists only since Claude Code 2.1.41, and `auth login` takes a pasted code only since 2.1.126. A
     machine with the daily update off sat on an older CLI and every sign-in failed. Every sign-in now updates an older
     CLI first, once, whatever the daily switch says (the owner: "no need to update daily, update at sign-in when it is
     missing").
  3. An old CLI prints no JSON for `claude auth status --json`, and the card read that as "Not signed in" forever. It
     is now "could not check", never "signed out".
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-claude-signin-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import claude_cli  # noqa: E402
import claude_setup_token  # noqa: E402
import claude_update as cu  # noqa: E402
import config as cfgmod  # noqa: E402
import deploy_info  # noqa: E402
import main  # noqa: E402
import plan_accounts  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        _fails.append(name)


# ============================================================
# 1. versions
# ============================================================
check("CANARY: 2.1.125 is too old to sign in", cu.older_than("2.1.125", cu.MIN_SIGNIN))
check("2.1.126 is enough", not cu.older_than("2.1.126", cu.MIN_SIGNIN))
check("2.1.332 and 2.2.0 are enough", not cu.older_than("2.1.332 (Claude Code)", cu.MIN_SIGNIN)
      and not cu.older_than("2.2.0", cu.MIN_SIGNIN))
check("numbers compare as numbers, not text (2.1.99 < 2.1.126)", cu.older_than("2.1.99", cu.MIN_SIGNIN))
check("1.0.99 is too old", cu.older_than("1.0.99", cu.MIN_SIGNIN))
check("an unknown version is never called old (no update on a guess)",
      not cu.older_than("", cu.MIN_SIGNIN) and not cu.older_than("garbage", cu.MIN_SIGNIN))
check("the floor is the version whose `auth login` takes a pasted code", cu.MIN_SIGNIN == "2.1.126"
      and cu.MIN_AUTH_CMD == "2.1.41")


# ============================================================
# 2. the check before every sign-in
# ============================================================
class _R:
    def __init__(self, rc, out, err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


def fake_cli(before, after, update_rc=0, update_out="Successfully updated", version_rc=0):
    """`claude --version` / `claude update`: after an update that worked, --version says `after`."""
    st = {"updated": False, "cmds": []}

    def run(cmd, timeout):
        st["cmds"].append(cmd[1:])
        if cmd[1:] == ["update"]:
            st["updated"] = update_rc == 0
            return _R(update_rc, update_out)
        if version_rc:
            return _R(version_rc, "", "boom")
        return _R(0, f"{after if st['updated'] else before} (Claude Code)\n")
    return run, st


_orig = (cu._chay, claude_cli.find_claude_cli, deploy_info.deploy_mode, os.environ.get(cu._ENV))


def fresh_state():
    cu._SIGNIN_UPDATE.update(thread=None, from_ver="", to_ver="", done_at=0.0, error="", told=False)


def finish_update():
    th = cu._SIGNIN_UPDATE.get("thread")
    if th is not None:
        th.join(10)


try:
    claude_cli.find_claude_cli = lambda: "/fake/claude"
    deploy_info.deploy_mode = lambda: "linux"
    os.environ.pop(cu._ENV, None)
    # The owner keeps the daily update off (the screenshot): the sign-in still brings an old CLI up.
    cfgmod.write_settings({**cfgmod.read_settings(), "model": {cu.SETTING_KEY: False}})
    check("the daily update is off in these checks", not cu.bat())

    fresh_state()
    cu._chay, st = fake_cli("2.1.332", "2.1.332")
    d = cu.ensure_for_signin()
    check("a recent CLI signs in as it is, no update", d.get("ok") and not d.get("updated")
          and ["update"] not in st["cmds"] and d.get("version") == "2.1.332", d)

    # An old CLI: the update runs in the background, the request answers at once, the card asks again.
    fresh_state()
    cu._chay, st = fake_cli("2.1.40", "2.1.332")
    t0 = time.time()
    d = cu.ensure_for_signin()
    check("CANARY: an old CLI is updated before the sign-in, even with the daily update off",
          d.get("ok") is False and d.get("updating") and d.get("version") == "2.1.40", d)
    check("the request does not wait for the update (a tunnel cuts a request at about 100 s)", time.time() - t0 < 5)
    finish_update()
    check("the update ran once, in the background", st["cmds"].count(["update"]) == 1, st["cmds"])
    d = cu.ensure_for_signin()
    check("asked again once it is done: the sign-in goes on and says from which version to which",
          d.get("ok") and d.get("updated") and (d.get("from"), d.get("to")) == ("2.1.40", "2.1.332"), d)
    check("the card's version line hears of it (state file, reason dang-nhap)",
          cu.doc_trang_thai().get("sau") == "2.1.332" and cu.doc_trang_thai().get("ly_do") == "dang-nhap")
    d = cu.ensure_for_signin()
    check("the update note is given once", d.get("ok") and not d.get("updated"), d)

    # Two clicks while it runs: one update.
    import threading
    fresh_state()
    gate = threading.Event()
    run0, st = fake_cli("2.1.40", "2.1.332")

    def slow(cmd, timeout):
        if cmd[1:] == ["update"]:
            gate.wait(10)
        return run0(cmd, timeout)
    cu._chay = slow
    d1, d2 = cu.ensure_for_signin(), cu.ensure_for_signin()
    gate.set()
    finish_update()
    check("a second click while it runs gets 'updating', not a second update",
          d1.get("updating") and d2.get("updating") and st["cmds"].count(["update"]) == 1, (d1, d2, st["cmds"]))

    # An update that fails
    fresh_state()
    cu._chay, st = fake_cli("2.1.100", "2.1.100", update_rc=1,
                           update_out="Checking...\nClaude is managed by Homebrew. Run brew upgrade.")
    cu.ensure_for_signin()
    finish_update()
    d = cu.ensure_for_signin(strict=True)
    check("CANARY: `claude auth login` on a CLI that stays too old stops with the one command to run",
          d.get("ok") is False and d.get("outdated") and "claude update" in d.get("error", "")
          and "2.1.100" in d.get("error", ""), d)
    check("and the CLI's own reason", "Homebrew" in d.get("error", ""), d)
    check("no em or en dash in it", not any(ch in d.get("error", "") for ch in "\u2013\u2014"))
    d = cu.ensure_for_signin(strict=False)
    check("CANARY: `setup-token` goes on there (it works on older versions, as before this change)", d.get("ok"), d)
    check("clicks right after a failed update do not run it again", st["cmds"].count(["update"]) == 1, st["cmds"])
    d = cu.ensure_for_signin(now=time.time() + cu.RETRY_AFTER_S + 1)
    finish_update()
    check("ten minutes later a click tries the update again", d.get("updating") and st["cmds"].count(["update"]) == 2,
          (d, st["cmds"]))

    fresh_state()
    cu._chay, st = fake_cli("2.1.100", "2.1.110")
    cu.ensure_for_signin()
    finish_update()
    d = cu.ensure_for_signin()
    check("an update that lands still below the floor is reported, not signed in",
          d.get("ok") is False and "2.1.110" in d.get("error", ""), d)

    fresh_state()
    os.environ[cu._ENV] = "0"
    cu._chay, st = fake_cli("2.1.100", "2.1.332")
    d = cu.ensure_for_signin()
    check("JAVIS_CLAUDE_AUTO_UPDATE=0 pins the CLI: no update, the command to run instead",
          d.get("ok") is False and ["update"] not in st["cmds"] and cu._ENV in d.get("error", ""), d)
    check("there `setup-token` still goes on", cu.ensure_for_signin(strict=False).get("ok"))
    os.environ.pop(cu._ENV, None)

    deploy_info.deploy_mode = lambda: "docker"
    cu._chay, st = fake_cli("2.1.100", "2.1.332")
    d = cu.ensure_for_signin()
    check("Docker: no update (the image ships Claude Code), says to update Javis",
          d.get("ok") is False and ["update"] not in st["cmds"] and "Docker" in d.get("error", ""), d)
    deploy_info.deploy_mode = lambda: "linux"

    cu._chay, st = fake_cli("", "", version_rc=1)
    d = cu.ensure_for_signin()
    check("a version that cannot be read lets the sign-in go on, no update", d.get("ok") and ["update"] not in st["cmds"], d)

    claude_cli.find_claude_cli = lambda: None
    check("no CLI: the sign-in itself says Claude Code is missing", cu.ensure_for_signin().get("ok"))
    claude_cli.find_claude_cli = lambda: "/fake/claude"

    def boom(cmd, timeout):
        raise RuntimeError("x")
    cu._chay = boom
    check("a broken check never blocks the sign-in", cu.ensure_for_signin().get("ok"))

    # The card's hint reads the remembered version: one `--version` per binary, not one per page draw.
    cu._VERSION_CACHE.update(key=None, ver="", ts=0.0)
    cu._chay, st = fake_cli("2.1.100", "2.1.332")
    v1, v2 = cu.cli_version(), cu.cli_version()
    check("the card's version is remembered", v1 == v2 == "2.1.100" and st["cmds"].count(["--version"]) == 1, st["cmds"])
    check("an old one is flagged for the card", cu.outdated_for_signin())
    check("an hour later it is read again", cu.cli_version(now=time.time() + cu.VERSION_TTL + 1) == "2.1.100"
          and st["cmds"].count(["--version"]) == 2)
    check("Check again reads it anew", cu.cli_version(fresh=True) == "2.1.100" and st["cmds"].count(["--version"]) == 3)
    cu.cap_nhat("tay")
    check("after an update it is read again at once", cu.cli_version() == "2.1.332", cu._VERSION_CACHE)
    cu._VERSION_CACHE.update(key=None, ver="", ts=0.0)
    cu._chay, st = fake_cli("", "", version_rc=1)
    cu.cli_version(), cu.cli_version()
    check("a version that cannot be read is not asked for on every page draw",
          st["cmds"].count(["--version"]) == 1, st["cmds"])
    cu.cli_version(now=time.time() + cu.VERSION_FAIL_TTL + 1)
    check("but a few minutes later it is", st["cmds"].count(["--version"]) == 2, st["cmds"])
finally:
    cu._chay, claude_cli.find_claude_cli, deploy_info.deploy_mode = _orig[:3]
    if _orig[3] is None:
        os.environ.pop(cu._ENV, None)
    else:
        os.environ[cu._ENV] = _orig[3]
    fresh_state()


# ============================================================
# 3. an old CLI is "could not check", never "signed out"
# ============================================================
_run = subprocess.run
_answer = {}


def fake_run(cmd, *a, **k):
    if list(cmd[1:]) == ["auth", "status", "--json"]:
        return _answer["r"]
    return _run(cmd, *a, **k)


claude_cli.find_claude_cli = lambda: "/fake/claude"
subprocess.run = fake_run
try:
    _answer["r"] = _R(1, "", "error: unknown option '--json'")
    claude_cli.auth_quen_cache()
    d = claude_cli.auth_status(bo_qua_cache=True)
    check("CANARY: a CLI with no `auth` command reads as unknown, not as signed out",
          d.get("unknown") and not d.get("connected"), d)
    check("and says why", "unknown option" in (d.get("error") or ""), d)

    _answer["r"] = _R(1, '{"loggedIn": false, "authMethod": "none"}')
    claude_cli.auth_quen_cache()
    d = claude_cli.auth_status(bo_qua_cache=True)
    check("a real signed-out answer is still signed out", d.get("connected") is False and not d.get("unknown"), d)

    _answer["r"] = _R(0, 'Warning: something\n{"loggedIn": true, "email": "a@b.c", "subscriptionType": "max"}')
    claude_cli.auth_quen_cache()
    d = claude_cli.auth_status(bo_qua_cache=True)
    check("a line printed before the JSON does not hide the answer", d.get("connected") and d.get("email") == "a@b.c", d)

    _answer["r"] = SimpleNamespace(returncode=0, stdout="")   # a fake without stderr, as other tests build them
    check("an extra account's folder: no JSON is unknown too",
          claude_cli.auth_status_folder("/tmp/x").get("unknown"))
finally:
    subprocess.run = _run
    claude_cli.auth_quen_cache()


# ============================================================
# 4. the routes
# ============================================================
calls = []
_saved = (main.find_claude_cli, main.auth_login_ui_start, main.auth_login_ui_code, claude_setup_token.start,
          claude_setup_token.supported, cu.ensure_for_signin, main.claude_auth_status, claude_cli.auth_login_ui_poll,
          cu.cli_version)
try:
    main.find_claude_cli = lambda: "/fake/claude"
    main.warm_pool.POOL.drop_kind = lambda kind: calls.append(("drop", kind))
    main.claude_auth_status = lambda bo_qua_cache=False: {"connected": False}
    cu.cli_version = lambda cli=None, fresh=False, now=None: "2.1.40"

    # /claude/status tells the card whether Connect Claude can run `setup-token` here
    claude_setup_token.supported = lambda: False
    d = main.claude_status()
    check("CANARY: /claude/status says when this machine cannot run setup-token (Windows)",
          d.get("auth_token_auto") is False, {k: d.get(k) for k in ("auth_token_auto", "auth_login_first")})
    check("and that the full sign-in is not chained there", d.get("auth_login_first") is False)
    check("and flags a CLI too old to sign in, with its version", d.get("cli_outdated") is True
          and d.get("cli_version") == "2.1.40" and d.get("cli_min") == cu.MIN_SIGNIN, d)
    claude_setup_token.supported = lambda: True
    check("a machine that can: auth_token_auto is true", main.claude_status().get("auth_token_auto") is True)

    # Connect Claude: the CLI is brought up first, and the card hears of it
    strict_seen = []

    def ensure(answer):
        def f(cli=None, strict=True, now=None):
            strict_seen.append(strict)
            return dict(answer)
        return f
    cu.ensure_for_signin = ensure({"ok": True, "updated": True, "from": "2.1.40", "to": "2.1.332"})
    class _Alive:
        def poll(self):
            return None

    # Like the real one, the fake takes the `claude auth login` slot for the sign-in `who` (2026-12-22).
    main.auth_login_ui_start = lambda env=None, who="", preempt=False: calls.append(("login", env)) or claude_cli._LOGIN.update(
        who=who, proc=_Alive(), claim=None, born=time.time()) or {"ok": True, "url": "https://x/oauth/authorize?a"}
    claude_setup_token.start = lambda cli, env=None, who="", preempt=False: calls.append(("token", env)) or {"ok": True, "url": "https://x/oauth/authorize?b"}
    main._PROV_MODELS_CACHE["anthropic-cli"] = {"ids": ["old"]}
    d = main.claude_login_start()
    check("CANARY: the sign-in starts after the update and says it ran",
          d.get("ok") and d.get("cli_updated") == {"from": "2.1.40", "to": "2.1.332"} and ("login", None) in calls, d)
    check("the newer CLI's models are read again, warm processes of the old binary dropped",
          "anthropic-cli" not in main._PROV_MODELS_CACHE and ("drop", "claude") in calls)
    d = main.claude_token_start()
    check("the token's start gets the same check", d.get("ok") and d.get("cli_updated") and any(c[0] == "token" for c in calls), d)
    check("CANARY: strict for `claude auth login`, not for `setup-token` (it works on older versions)",
          strict_seen == [True, False], strict_seen)

    calls.clear()
    cu.ensure_for_signin = ensure({"ok": False, "updating": True, "version": "2.1.40", "error": "updating"})
    d = main.claude_login_start()
    check("while the update runs, the start answers at once with 'updating' and starts nothing",
          d.get("updating") and not calls, (d, calls))
    cu.ensure_for_signin = ensure({"ok": False, "outdated": True, "error": "too old: claude update"})
    d = main.claude_login_start()
    check("CANARY: a CLI that stays too old: no sign-in is started, the reason goes to the card",
          d.get("ok") is False and d.get("outdated") and not calls, (d, calls))
    check("the same for the token", main.claude_token_start().get("ok") is False and not calls, calls)
    cu.ensure_for_signin = ensure({"ok": True, "version": "2.1.332"})
    check("an up-to-date CLI: no update note", "cli_updated" not in main.claude_login_start())

    # Extra Claude accounts. The card's own sign-in above is over: its process slot is free again.
    claude_cli._LOGIN.update(proc=None, who="", claim=None, born=0.0)
    from fastapi.testclient import TestClient
    c = TestClient(main.app, base_url="http://127.0.0.1:8080")
    CLAUDE = "anthropic-cli"
    calls.clear()
    strict_seen.clear()
    claude_setup_token.supported = lambda: False
    r = c.post("/plan-accounts/login-start", json={"provider": CLAUDE, "label": "Win"}).json()
    aid = r.get("account_id")
    folder = plan_accounts.home(CLAUDE, aid)
    login = [x for x in calls if x[0] == "login"]
    check("CANARY: Windows: an extra account signs in with `claude auth login` into its own folder",
          r.get("ok") and r.get("needs_code") and login and login[-1][1].get("CLAUDE_CONFIG_DIR") == str(folder)
          and not any(x[0] == "token" for x in calls), (r, calls))
    check("its version check is strict (it is `claude auth login`)", strict_seen == [True], strict_seen)

    got = {}
    main.auth_login_ui_code = lambda code, who=None: got.setdefault("code", code) and {"ok": True}
    (Path(folder) / ".credentials.json").write_text('{"claudeAiOauth": {"accessToken": "a"}}', encoding="utf-8")
    d = c.post("/plan-accounts/login-code", json={"provider": CLAUDE, "account_id": aid, "code": "abc#1"}).json()
    ids = [a["id"] for a in plan_accounts.accounts(cfgmod.read_settings()["model"], CLAUDE)]
    check("its code goes to that sign-in, and the account is added", d.get("ok") and d.get("connected")
          and got.get("code") == "abc#1" and aid in ids, d)

    r = c.post("/plan-accounts/login-start", json={"provider": CLAUDE, "label": "Win2"}).json()
    aid2 = r.get("account_id")
    claude_cli.auth_login_ui_poll = lambda who=None: {"ok": True, "waiting": True, "connected": False}
    p1 = c.get(f"/plan-accounts/login-poll?provider={CLAUDE}&account_id={aid2}").json()
    (Path(plan_accounts.home(CLAUDE, aid2)) / ".credentials.json").write_text("{}", encoding="utf-8")
    claude_cli.auth_login_ui_poll = lambda who=None: {"ok": True, "connected": True}
    p2 = c.get(f"/plan-accounts/login-poll?provider={CLAUDE}&account_id={aid2}").json()
    check("a sign-in finished in the browser is caught by the poll", p1.get("connected") is False
          and p2.get("connected") is True, (p1, p2))

    calls.clear()
    strict_seen.clear()
    claude_setup_token.supported = lambda: True
    r = c.post("/plan-accounts/login-start", json={"provider": CLAUDE, "label": "Linux"}).json()
    check("Linux and Mac: extra accounts keep the long-lived token", r.get("ok")
          and any(x[0] == "token" for x in calls) and not any(x[0] == "login" for x in calls), calls)
    check("and their version check is not strict", strict_seen == [False], strict_seen)
    c.post("/plan-accounts/login-cancel", json={"provider": CLAUDE, "account_id": r.get("account_id")})

    calls.clear()
    before = sorted(p.name for p in plan_accounts.root().iterdir())
    cu.ensure_for_signin = ensure({"ok": False, "updating": True, "version": "2.1.40", "error": "updating"})
    r = c.post("/plan-accounts/login-start", json={"provider": CLAUDE, "label": "Wait"}).json()
    check("CANARY: an extra account waiting for the update: 'updating' at once, no folder left behind",
          r.get("updating") and not calls and sorted(p.name for p in plan_accounts.root().iterdir()) == before,
          (r, calls))
    cu.ensure_for_signin = ensure({"ok": False, "outdated": True, "error": "too old"})
    r = c.post("/plan-accounts/login-start", json={"provider": CLAUDE, "label": "Old"}).json()
    check("an extra account on a CLI that stays too old: nothing starts, the reason shows",
          r.get("ok") is False and r.get("error") == "too old" and not calls, (r, calls))
finally:
    (main.find_claude_cli, main.auth_login_ui_start, main.auth_login_ui_code, claude_setup_token.start,
     claude_setup_token.supported, cu.ensure_for_signin, main.claude_auth_status, claude_cli.auth_login_ui_poll,
     cu.cli_version) = _saved


# ============================================================
# 5. the card's strings
# ============================================================
VI = json.loads((ROOT / "dashboard" / "i18n" / "vi.json").read_text(encoding="utf-8"))
EN = json.loads((ROOT / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8"))
for k in ("models.tok_info_manual", "models.tok_info_manual_on", "models.cc_old", "models.cc_upd_first", "models.cc_upd_signin", "models.tok_skip"):
    check(f"{k} in vi and en, no em or en dash", VI.get(k) and EN.get(k)
          and not any(ch in VI[k] + EN[k] for ch in "\u2013\u2014"))
check("the Windows (i) gives the command to run on this machine", "claude setup-token" not in VI["models.tok_info_manual"]
      and "PowerShell" in VI["models.tok_info_manual"] and "PowerShell" in EN["models.tok_info_manual"])

print()
if _fails:
    print(f"FAILED {len(_fails)}: " + " | ".join(_fails))
    sys.exit(1)
print("All passed")
