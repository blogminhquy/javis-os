"""AI accounts for staff: the fixes of the third review of 2026-12-22 (sign-in slots after the process ends, slot
take-over, launches that fail, save boxes).

Each block names the finding it pins. Every check marked "(fails before)" fails on the core of 31e822ca.

    python tests/python/test_ai_accounts_review3.py
"""
import asyncio
import faulthandler
import os
import stat
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

_STATE = Path(tempfile.mkdtemp(prefix="javis-ai-review3-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import config as cfgmod   # noqa: E402

OWNER_NAME, OWNER_PW = "admin", "matkhau-chu-1"
_s = cfgmod.read_settings()
_s["auth"] = {"username": OWNER_NAME, **dict(zip(("password_hash", "salt"), cfgmod.hash_password(OWNER_PW)))}
cfgmod.write_settings(_s)

import main               # noqa: E402
import access             # noqa: E402
import accounts           # noqa: E402
import ai_accounts        # noqa: E402
import claude_cli         # noqa: E402
import claude_setup_token  # noqa: E402
import grok_cli           # noqa: E402
import plan_accounts      # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

faulthandler.dump_traceback_later(240, exit=True)
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def attempt(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:  # noqa: BLE001
        return e


def alive(p):
    return p is not None and p.poll() is None


def slot_owner(st):
    """Whose sign-in a slot holds, process running or not (None: empty), read straight from its state."""
    if st.get("proc") is None and st.get("claim") is None:
        return None
    return st.get("who", "")


def wait_exit(p, s=10.0):
    try:
        p.wait(timeout=s)
    except Exception:  # noqa: BLE001
        pass
    time.sleep(0.4)      # the reader takes the last line


access.set_provider(lambda q: True, name="fake", kinds=("ai_account",))
ai_accounts.set_hooks("fake", lambda *a: None, lambda *a: None)
accounts.create("lan", "Lan")
accounts.set_password("lan", "matkhau-lan-1")


def login(name, pw):
    c = TestClient(main.app)
    r = c.post("/auth/login", data={"username": name, "password": pw})
    assert r.json().get("ok"), r.text[:200]
    return c


owner_c = login(OWNER_NAME, OWNER_PW)
lan_c = login("lan", "matkhau-lan-1")


def fake_cli(name, body):
    f = Path(tempfile.mkdtemp(prefix="fake-cli-")) / name
    f.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return str(f)


# `grok login` that exits 0 once "approved": the session lands in its GROK_HOME first.
GROK_EXIT = fake_cli("grok", r'''
import os, time
print("Open https://accounts.x.ai/device?user_code=ABCD-EFGH", flush=True)
time.sleep(1.0)
h = os.environ.get("GROK_HOME")
if h:
    open(os.path.join(h, "auth.json"), "w").write('{"access_token": "tok-' + "x" * 40 + '"}')
''')
# `claude auth login` that signs in on its own (a browser answered it) and exits 0.
CLAUDE_EXIT = fake_cli("claude", r'''
import os, time
print("Visit https://claude.ai/oauth/authorize?x=1", flush=True)
time.sleep(1.0)
d = os.environ.get("CLAUDE_CONFIG_DIR")
if d:
    open(os.path.join(d, ".credentials.json"), "w").write('{"claudeAiOauth": {"accessToken": "a"}}')
print("Login successful.", flush=True)
''')
# `claude auth login` that waits for a code, printing a late line after a while.
CLAUDE_WAIT = fake_cli("claude", r'''
import sys, time
print("Visit https://claude.ai/oauth/authorize?x=2", flush=True)
time.sleep(1.0)
print("LATE-LINE", flush=True)
sys.stdin.readline()
time.sleep(60)
''')

_orig_auth_status = grok_cli.auth_status
grok_cli.auth_status = lambda home=None: {"connected": bool(home) and (Path(home) / "auth.json").exists()}
grok_cli.co_co = lambda *a: False
grok_cli.find_grok_cli = lambda: GROK_EXIT
main._claude_signin_ready = lambda strict=True: {"ok": True}
claude_cli.auth_status_folder = lambda folder: {"connected": (Path(folder) / ".credentials.json").exists()}


def poll(c, prov, aid):
    return c.get("/plan-accounts/login-poll", params={"provider": prov, "account_id": aid}).json()


# ============================================================
# Finding 1 (blocker): a sign-in whose CLI exits after approval still finishes on its poll.
# ============================================================
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
gaid = r.get("account_id")
gproc = grok_cli._LOGIN.get("proc")
check("CANARY: a team member's Grok sign-in starts", r.get("ok") and gaid and gproc is not None, r)
wait_exit(gproc)
check("CANARY: its `grok login` exited 0", gproc.poll() == 0, gproc.poll())

# Finding 2: the owner's card does not show that sign-in's link, code or log, even after its process ended.
o = owner_c.get("/grok/login-poll").json()
check("the card's own poll hides an ended extra sign-in's link, code and log (fails before)",
      not o.get("url") and not o.get("code") and not any("x.ai" in x for x in (o.get("nhat_ky") or [])), o)

p = poll(lan_c, "grok-cli", gaid)
check("a Grok sign-in whose `grok login` exited after approval connects on its poll (fails before)",
      p.get("connected") is True and gaid in [a["id"] for a in plan_accounts.accounts(
          cfgmod.read_settings()["model"], "grok-cli")], p)
check("and the slot is free again", slot_owner(grok_cli._LOGIN) is None and not grok_cli.login_busy_for("x"))
o = owner_c.get("/grok/login-poll").json()
check("then the card shows nothing of it either", not o.get("url") and not o.get("code")
      and not any("x.ai" in x for x in (o.get("nhat_ky") or [])), o)

# Another sign-in took the slot after the member's CLI ended: its own folder still finishes it.
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
gaid2 = r.get("account_id")
wait_exit(grok_cli._LOGIN.get("proc"))
r2 = owner_c.post("/grok/login-start").json()
check("CANARY: the owner's card sign-in takes the free slot", slot_owner(grok_cli._LOGIN) == "", (r2, slot_owner(grok_cli._LOGIN)))
p = poll(lan_c, "grok-cli", gaid2)
check("the member's Grok sign-in still connects from its own folder after the slot moved on",
      p.get("connected") is True, p)
check("and that leaves the owner's sign-in alone", slot_owner(grok_cli._LOGIN) == "")
wait_exit(grok_cli._LOGIN.get("proc"))
grok_cli.logout_huy_tien_trinh()

# The Windows path: `claude auth login` into the account's folder, signed in by a browser, exits 0.
_supported = claude_setup_token.supported
claude_setup_token.supported = lambda: False
claude_cli.find_claude_cli = lambda: CLAUDE_EXIT
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "anthropic-cli"}).json()
caid = r.get("account_id")
cproc = claude_cli._LOGIN.get("proc")
check("CANARY: a team member's Claude sign-in starts with `claude auth login`",
      r.get("ok") and caid and main._PLAN_LOGIN.get(caid, {}).get("via") == "login" and cproc is not None, r)
wait_exit(cproc)
check("CANARY: its `claude auth login` exited 0", cproc.poll() == 0, cproc.poll())
p = poll(lan_c, "anthropic-cli", caid)
check("a Claude sign-in whose `claude auth login` exited after signing in connects on its poll (fails before)",
      p.get("connected") is True, p)
check("and its slot is free again", slot_owner(claude_cli._LOGIN) is None)

# Finding 4: the card's code box never types into an extra account's process, running or ended.
claude_cli.find_claude_cli = lambda: CLAUDE_WAIT
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "anthropic-cli"}).json()
caid = r.get("account_id")
cproc = claude_cli._LOGIN.get("proc")
check("CANARY: a waiting Claude sign-in of a team member", r.get("ok") and alive(cproc), r)
claude_cli._LOGIN["error"] = "member-error"
d = owner_c.post("/claude/login-code", data={"code": "owner#1"}).json()
check("the card's code box refuses a team member's running `claude auth login`",
      not d.get("ok") and claude_cli._LOGIN.get("error") == "member-error", d)

# Finding 3: the code and poll functions answer only the sign-in they were asked for.
d = attempt(claude_cli.auth_login_ui_code, "x#1", "")
check("a code for another sign-in is refused as busy and leaves its error alone (fails before)",
      isinstance(d, dict) and d.get("busy") is True and claude_cli._LOGIN.get("error") == "member-error", d)
d = attempt(claude_cli.auth_login_ui_poll, "")
check("a poll for another sign-in is refused as busy (fails before)", isinstance(d, dict) and d.get("busy") is True, d)

# Finding 10: the reader checks and writes under the slot lock.
with claude_cli._LOGIN_LOCK:
    time.sleep(1.6)               # the CLI prints LATE-LINE meanwhile
    late = any("LATE-LINE" in x for x in claude_cli._LOGIN.get("lines") or [])
    saved_proc = claude_cli._LOGIN["proc"]
    claude_cli._LOGIN["proc"] = type("P", (), {"poll": lambda self: None})()   # another sign-in took the slot
time.sleep(0.5)
check("the reader writes nothing while the slot lock is held (fails before)", not late)
check("and nothing for a process the slot no longer holds",
      not any("LATE-LINE" in x for x in claude_cli._LOGIN.get("lines") or []))
claude_cli._LOGIN["proc"] = saved_proc


# Finding 3: a code whose process is taken over during the wait gives way.
def take_over():
    time.sleep(0.6)
    with claude_cli._LOGIN_LOCK:
        claude_cli._LOGIN["proc"] = type("P", (), {"poll": lambda self: None})()
        claude_cli._LOGIN["error"] = "someone-else"


t = threading.Thread(target=take_over)
t.start()
d = attempt(claude_cli.auth_login_ui_code, "x#2", caid)
t.join()
check("a code whose sign-in was taken over during the wait answers busy, not the next one's error (fails before)",
      isinstance(d, dict) and d.get("busy") is True and claude_cli._LOGIN.get("error") == "someone-else", d)
claude_cli._LOGIN["proc"] = cproc
claude_cli.login_stop()
main._PLAN_LOGIN.clear()
claude_setup_token.supported = _supported

# ============================================================
# Finding 6: the owner's start cancels a team member's sign-in only in the slot it uses.
# ============================================================
SLEEPER = fake_cli("claude", r'''
import sys, time
print("Visit https://claude.ai/oauth/authorize?x=3", flush=True)
sys.stdin.readline()
time.sleep(60)
''')
claude_cli.find_claude_cli = lambda: SLEEPER
main.find_claude_cli = lambda: SLEEPER
claude_setup_token.supported = lambda: False
r = lan_c.post("/plan-accounts/login-start", json={"provider": "anthropic-cli"}).json()
maid = r.get("account_id")
check("CANARY: a team member's `claude auth login` runs", r.get("ok") and claude_cli.login_holder() == maid, r)
claude_setup_token.supported = lambda: True
_st_start = claude_setup_token.start
claude_setup_token.start = lambda *a, **k: {"ok": True, "url": "https://claude.ai/x"}
d = owner_c.post("/claude/token/start").json()
check("the owner's `setup-token` start leaves a member's `claude auth login` running (fails before)",
      maid in main._PLAN_LOGIN and claude_cli.login_holder() == maid, (d, list(main._PLAN_LOGIN)))
r = owner_c.post("/plan-accounts/login-start", json={"provider": "anthropic-cli", "label": "Own"}).json()
check("the owner's extra account (it uses `setup-token` here) leaves it running too (fails before)",
      maid in main._PLAN_LOGIN and claude_cli.login_holder() == maid, (r, list(main._PLAN_LOGIN)))
claude_setup_token.start = _st_start
d = owner_c.post("/claude/login-start").json()
check("CANARY: the owner's own `claude auth login` does take that slot over",
      maid not in main._PLAN_LOGIN and claude_cli.login_holder() == "", d)
claude_cli.login_stop()
main._PLAN_LOGIN.clear()
claude_setup_token.supported = _supported

# ============================================================
# Finding 8: a word about a cancelled sign-in does not wait forever.
# ============================================================
main._PLAN_LOGIN_BUMPED["acc_0ld0ld0ld0"] = ("lan", time.time() - main.PLAN_LOGIN_MAX_S - 60)
check("a word older than a sign-in can live is dropped (fails before)",
      main._bumped_word("acc_0ld0ld0ld0", "lan") is None and "acc_0ld0ld0ld0" not in main._PLAN_LOGIN_BUMPED)
main._PLAN_LOGIN_BUMPED["acc_n3wn3wn3w0"] = ("lan", time.time())
check("CANARY: a fresh one is still told", main._bumped_word("acc_n3wn3wn3w0", "lan") is not None)

# ============================================================
# Finding 7: a start that fails before its process runs frees the slot.
# ============================================================
grok_cli.find_grok_cli = lambda: GROK_EXIT


def boom(*a, **k):
    raise RuntimeError("boom")


grok_cli.co_co = boom
d = attempt(grok_cli.login_start, 5.0, None, "acc_f41l00000")
check("a `grok login` start that fails while preparing returns an error (fails before)",
      isinstance(d, dict) and not d.get("ok"), d)
check("and leaves the slot free (fails before)", grok_cli._LOGIN.get("claim") is None
      and not grok_cli.login_busy_for("someone") and slot_owner(grok_cli._LOGIN) is None)
grok_cli.co_co = lambda *a: False
grok_cli.logout_huy_tien_trinh()

if claude_setup_token.supported():
    import pty
    _openpty = pty.openpty
    pty.openpty = boom
    d = attempt(claude_setup_token.start, SLEEPER, None, "acc_f41l00001")
    pty.openpty = _openpty
    check("a `setup-token` start whose terminal cannot open returns an error (fails before)",
          isinstance(d, dict) and not d.get("ok"), d)
    check("and leaves the slot free (fails before)", claude_setup_token._S.get("claim") is None
          and not claude_setup_token.busy_for("someone"))
    claude_setup_token.stop()

_nw = claude_cli._no_window
claude_cli._no_window = boom
claude_cli.find_claude_cli = lambda: SLEEPER
d = attempt(claude_cli.auth_login_ui_start, None, "acc_f41l00002")
claude_cli._no_window = _nw
check("a `claude auth login` start that fails while preparing returns an error",
      isinstance(d, dict) and not d.get("ok"), d)
check("and leaves the slot free", claude_cli._LOGIN.get("claim") is None and claude_cli.login_holder() is None)

# ============================================================
# Finding 9: what a save without a box queued is told with the next commit (and logged).
# ============================================================
heard = []
ai_accounts.set_hooks("fake", lambda *a: None, lambda *a: heard.append(a))
m = {}
ai_accounts.put(m, "groq", "acc_n0b0x00001")
ai_accounts.drop(m, "groq", "acc_n0b0x00001")
with ai_accounts.saving() as box:
    pass
ai_accounts.commit(box)
check("a removal queued outside a box reaches the plugin at the next commit (fails before)",
      any("acc_n0b0x00001" in map(str, a) for a in heard), heard)

for f in ("tests/python/test_ai_accounts_review3.py", "server/grok_cli.py", "server/claude_cli.py",
          "server/claude_setup_token.py", "server/ai_accounts.py"):
    t = (ROOT / f).read_text(encoding="utf-8")
    check(f"no long dash in {f}", "\u2014" not in t and "\u2013" not in t)

grok_cli.auth_status = _orig_auth_status
grok_cli.logout_huy_tien_trinh()
claude_cli.login_stop()
claude_setup_token.stop()
print()
if _fails:
    print(f"{len(_fails)} FAILED")
    sys.exit(1)
print("ALL OK")
