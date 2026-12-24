"""AI accounts for staff: the fixes of the fourth review of 2026-12-22 (what the owner's Grok card shows of a team
member's sign-in, and starts that launch a process and then fail).

Each block names the finding it pins. Every check marked "(fails before)" fails on the core of 5c21b1d2.

    python tests/python/test_ai_accounts_review4.py
"""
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

_STATE = Path(tempfile.mkdtemp(prefix="javis-ai-review4-"))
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
from fastapi.testclient import TestClient  # noqa: E402

faulthandler.dump_traceback_later(280, exit=True)
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def alive(p):
    return p is not None and p.poll() is None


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


def member_code_in(lines):
    return any("MEMB" in str(x) for x in (lines or []))


grok_cli.co_co = lambda *a: False
main._claude_signin_ready = lambda *a, **k: {"ok": True}

MEMBER_GROK = fake_cli("grok", r'''
import time
print("Open https://accounts.x.ai/device?user_code=MEMB-ERCD", flush=True)
time.sleep(1.5)
''')
OWNER_GROK = fake_cli("grok", r'''
import time
print("Open https://accounts.x.ai/device?user_code=OWNR-CODE", flush=True)
time.sleep(60)
''')

# ============================================================
# A: the Grok card's diagnostics never carry a team member's sign-in log.
# ============================================================
grok_cli.find_grok_cli = lambda: MEMBER_GROK
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
check("CANARY: a team member's Grok sign-in runs", r.get("ok") and r.get("code") == "MEMB-ERCD", r)
st = owner_c.get("/grok/status").json()
check("the owner's Grok status shows nothing of a member's running sign-in (fails before)",
      not member_code_in((st.get("chan_doan") or {}).get("nhat_ky")), (st.get("chan_doan") or {}).get("nhat_ky"))
grok_cli._LOGIN["proc"].wait(timeout=10)
time.sleep(0.4)
st = owner_c.get("/grok/status").json()
check("nor of one whose `grok login` ended (fails before)",
      not member_code_in((st.get("chan_doan") or {}).get("nhat_ky")), (st.get("chan_doan") or {}).get("nhat_ky"))
check("CANARY: the member's own sign-in still has its log", member_code_in(grok_cli.nhat_ky_dang_nhap()))
grok_cli.logout_huy_tien_trinh()
main._PLAN_LOGIN.clear()

# ============================================================
# B: a start whose process prints no link stops that process and frees the slot.
# ============================================================
SILENT_GROK = fake_cli("grok", "import time\ntime.sleep(300)\n")
grok_cli.find_grok_cli = lambda: SILENT_GROK
_start = grok_cli.login_start
grok_cli.login_start = lambda cho, *a, **k: _start(2.0, *a, **k)
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
silent = grok_cli._LOGIN.get("proc")
check("CANARY: a member's `grok login` that prints no link fails", not r.get("ok"), r)
check("its process is stopped and the slot is free (fails before)",
      not alive(silent) and grok_cli.login_live_holder() is None, (alive(silent), grok_cli.login_live_holder()))
r2 = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
check("the member may try again at once (fails before)", not r2.get("busy"), r2)
grok_cli.logout_huy_tien_trinh()
main._PLAN_LOGIN.clear()
o = owner_c.post("/grok/login-start").json()
check("CANARY: the card's own start that prints no link fails", not o.get("ok"), o)
check("and frees the slot too (fails before)", grok_cli.login_live_holder() is None and not alive(grok_cli._LOGIN.get("proc")))
grok_cli.login_start = _start
grok_cli.logout_huy_tien_trinh()

_supported = claude_setup_token.supported
claude_setup_token.supported = lambda: False
SILENT_CLAUDE = fake_cli("claude", "import time\ntime.sleep(300)\n")
claude_cli.find_claude_cli = lambda: SILENT_CLAUDE
main.find_claude_cli = lambda: SILENT_CLAUDE
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "anthropic-cli"}).json()
silent = claude_cli._LOGIN.get("proc")
check("CANARY: a member's `claude auth login` that prints no link fails", not r.get("ok"), r)
time.sleep(0.5)
check("its process is stopped and the slot is free (fails before)",
      not alive(silent) and claude_cli.login_holder() is None, (alive(silent), claude_cli.login_holder()))
r2 = lan_c.post("/plan-accounts/login-start", json={"provider": "anthropic-cli"}).json()
check("the member may try again at once (fails before)", not r2.get("busy"), r2)
claude_cli.login_stop()
main._PLAN_LOGIN.clear()
claude_setup_token.supported = _supported

# A failed start in main also stops a process its own sign-in left running.
grok_cli.find_grok_cli = lambda: OWNER_GROK
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
aid = r.get("account_id")
running = grok_cli._LOGIN.get("proc")
_ls = grok_cli.login_start
grok_cli.login_start = lambda *a, **k: {"ok": False, "error": "x"}
r2 = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli", "account_id": aid}).json()
grok_cli.login_start = _ls
time.sleep(0.3)
check("a restart that fails stops the sign-in's earlier process (fails before)",
      not r2.get("ok") and not alive(running) and grok_cli.login_live_holder() is None, (r2, alive(running)))
grok_cli.logout_huy_tien_trinh()
main._PLAN_LOGIN.clear()

# ============================================================
# C: the card's Grok poll checks whose the slot is together with what it reads.
# ============================================================
OWNER_FAIL = fake_cli("grok", r'''
print("Open https://accounts.x.ai/device?user_code=OWNR-CODE", flush=True)
raise SystemExit(1)
''')
MEMBER_WAIT = fake_cli("grok", r'''
import time
print("Open https://accounts.x.ai/device?user_code=MEMB-ERCD", flush=True)
time.sleep(60)
''')
grok_cli.find_grok_cli = lambda: OWNER_FAIL
owner_c.post("/grok/login-start")
p = grok_cli._LOGIN.get("proc")
if p is not None:
    p.wait(timeout=10)
time.sleep(0.3)
_as = grok_cli.auth_status


def slow_status(home=None):
    if home is None:
        time.sleep(1.5)
    return {"connected": False, "error": "not signed in"}


grok_cli.auth_status = slow_status
res = {}
t = threading.Thread(target=lambda: res.setdefault("o", owner_c.get("/grok/login-poll").json()))
t.start()
time.sleep(0.4)
grok_cli.find_grok_cli = lambda: MEMBER_WAIT
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
t.join()
grok_cli.auth_status = _as
o = res.get("o") or {}
check("CANARY: a member's sign-in started during the card's poll", r.get("ok") and r.get("code") == "MEMB-ERCD", r)
check("that poll hands the card none of the member's link, code or log (fails before)",
      "MEMB" not in str(o.get("url")) + str(o.get("code")) and not member_code_in(o.get("nhat_ky")), o)
grok_cli.logout_huy_tien_trinh()
main._PLAN_LOGIN.clear()

# ============================================================
# D: the Grok reader checks and writes under the slot lock.
# ============================================================
MEMBER_SLOW = fake_cli("grok", r'''
import time
print("Open https://accounts.x.ai/device?user_code=MEMB-ERCD", flush=True)
time.sleep(1.0)
print("Waiting for approval of MEMB-ERCD ...", flush=True)
time.sleep(60)
''')
OWNER_LATE = fake_cli("grok", r'''
import time
time.sleep(0.5)
print("Open https://accounts.x.ai/device?user_code=OWNR-CODE", flush=True)
time.sleep(60)
''')
_mask = grok_cli._che_bi_mat


def slow_mask(d):
    if "Waiting" in d:
        time.sleep(1.0)
    return _mask(d)


grok_cli._che_bi_mat = slow_mask
grok_cli.find_grok_cli = lambda: MEMBER_SLOW
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
time.sleep(1.3)                 # the member's reader is writing its "Waiting" line
grok_cli.find_grok_cli = lambda: OWNER_LATE
o = owner_c.post("/grok/login-start").json()
grok_cli._che_bi_mat = _mask
check("CANARY: the owner's card took the slot", o.get("code") == "OWNR-CODE", o)
time.sleep(0.8)
log = owner_c.get("/grok/login-poll").json().get("nhat_ky")
check("the owner's log holds no line of the member's process (fails before)", not member_code_in(log), log)
grok_cli.logout_huy_tien_trinh()
main._PLAN_LOGIN.clear()

# Every caller in the server names whose sign-in it asks about.
src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
check("no server caller relies on the who=None bypass (fails before)",
      "login_trang_thai()" not in src and "auth_login_ui_poll()" not in src and "auth_login_ui_code(code)" not in src)

for f in ("tests/python/test_ai_accounts_review4.py", "server/grok_cli.py", "server/claude_cli.py", "server/main.py"):
    t = (ROOT / f).read_text(encoding="utf-8")
    check(f"no long dash in {f}", "\u2014" not in t and "\u2013" not in t)

grok_cli.logout_huy_tien_trinh()
claude_cli.login_stop()
print()
if _fails:
    print(f"{len(_fails)} FAILED")
    sys.exit(1)
print("ALL OK")
