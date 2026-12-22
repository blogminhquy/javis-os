"""AI accounts for staff: the fixes of the fifth review of 2026-12-22 (account 1's own sign-in log, a sign-in started
twice at once, and the Grok servers a member's text-only turn masks).

Every check marked "(fails before)" fails on the core of 49a397f7.

    python tests/python/test_ai_accounts_review5.py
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

_STATE = Path(tempfile.mkdtemp(prefix="javis-ai-review5-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
_GROK_HOME = Path(tempfile.mkdtemp(prefix="javis-grok-home-"))
os.environ["GROK_HOME"] = str(_GROK_HOME)          # account 1's own Grok config, for item 3

import config as cfgmod   # noqa: E402

OWNER_NAME, OWNER_PW = "admin", "matkhau-chu-1"
_s = cfgmod.read_settings()
_s["auth"] = {"username": OWNER_NAME, **dict(zip(("password_hash", "salt"), cfgmod.hash_password(OWNER_PW)))}
cfgmod.write_settings(_s)

import main               # noqa: E402
import access             # noqa: E402
import accounts           # noqa: E402
import ai_accounts        # noqa: E402
import grok_cli           # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

faulthandler.dump_traceback_later(200, exit=True)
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


grok_cli.co_co = lambda *a: False

# ============================================================
# 1. Account 1's own start that prints no link keeps its log for the card.
# ============================================================
SILENT = fake_cli("grok", "import time\nprint('error: cannot reach auth.x.ai', flush=True)\ntime.sleep(300)\n")
grok_cli.find_grok_cli = lambda: SILENT
_start = grok_cli.login_start
grok_cli.login_start = lambda cho, *a, **k: _start(2.0, *a, **k)
o = owner_c.post("/grok/login-start").json()
grok_cli.login_start = _start
check("CANARY: the card's start that prints no link fails", not o.get("ok"), o)
check("its answer carries the CLI's last lines", any("auth.x.ai" in x for x in (o.get("nhat_ky") or [])), o)
check("CANARY: the slot is free again", grok_cli.login_live_holder() is None and grok_cli.login_owner() is None)
st = owner_c.get("/grok/status").json()
check("Re-check on the card still shows where the CLI stopped (fails before)",
      any("auth.x.ai" in x for x in ((st.get("chan_doan") or {}).get("nhat_ky") or [])), st.get("chan_doan"))
js = (ROOT / "dashboard" / "console-models.js").read_text(encoding="utf-8")
fail_branch = js[js.index('fetch("/grok/login-start"'):js.index("if (r.xong) { renderModelsCloudTab(el); return; }")]
check("the card draws those lines when the start fails (fails before)", "r.nhat_ky" in fail_branch)

# An extra account's failed start does not leave its log for the card.
grok_cli.login_start = lambda cho, *a, **k: _start(2.0, *a, **k)
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
grok_cli.login_start = _start
st = owner_c.get("/grok/status").json()
check("CANARY: a member's failed start leaves nothing on the card",
      not r.get("ok") and not ((st.get("chan_doan") or {}).get("nhat_ky")), st.get("chan_doan"))
grok_cli.logout_huy_tien_trinh()

# ============================================================
# 2. The same pending sign-in started twice within the link wait: the newer start goes on.
# ============================================================
QUICK = fake_cli("grok", "import time\nprint('Open https://accounts.x.ai/device?user_code=MEMB-AAAA', flush=True)\n"
                         "time.sleep(60)\n")
SLOW = fake_cli("grok", "import time\ntime.sleep(1.5)\n"
                        "print('Open https://accounts.x.ai/device?user_code=MEMB-BBBB', flush=True)\ntime.sleep(60)\n")
grok_cli.find_grok_cli = lambda: QUICK
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
aid = r.get("account_id")
check("CANARY: a member's sign-in is pending", r.get("ok") and aid, r)
grok_cli.find_grok_cli = lambda: SLOW
got = {}


def again(k):
    got[k] = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli", "account_id": aid}).json()


t1 = threading.Thread(target=again, args=("first",))
t1.start()
time.sleep(0.6)
t2 = threading.Thread(target=again, args=("second",))
t2.start()
t1.join()
t2.join()
proc = grok_cli._LOGIN.get("proc")
check("CANARY: the earlier of the two gives way", not got["first"].get("ok"), got)
check("the later one goes on with its link (fails before)", got["second"].get("ok")
      and got["second"].get("code") == "MEMB-BBBB", got)
check("and keeps its entry and its process (fails before)",
      aid in main._PLAN_LOGIN and alive(proc) and grok_cli.login_owner() == aid, (list(main._PLAN_LOGIN), alive(proc)))
grok_cli.logout_huy_tien_trinh()
main._PLAN_LOGIN.clear()

# ============================================================
# 3. A member's text-only Grok turn masks the servers of the config it really loads.
# ============================================================
(_GROK_HOME / "config.toml").write_text('[mcp_servers.ownersrv]\ncommand = "x"\n', encoding="utf-8")
acct = Path(tempfile.mkdtemp(prefix="javis-grok-acct-"))
(acct / "config.toml").write_text('[mcp_servers.membersrv]\ncommand = "y"\n', encoding="utf-8")
turn = Path(tempfile.mkdtemp(prefix="javis-grok-turn-"))
p = attempt(grok_cli.mask_home_servers, str(turn), str(acct))
text = Path(p).read_text(encoding="utf-8") if isinstance(p, str) else ""
check("the account folder's servers are masked (fails before)", "membersrv" in text, p)
check("and account 1's too", "ownersrv" in text, p)
p = grok_cli.mask_home_servers(str(Path(tempfile.mkdtemp())))
check("CANARY: with no account folder, account 1's servers as before",
      isinstance(p, str) and "ownersrv" in Path(p).read_text(encoding="utf-8"), p)
src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
body = src[src.index("async def _grok_member_stream"):src.index("held, tripped = [], \"\"", src.index("async def _grok_member_stream"))]
check("the member turn picks its account first, then masks that account's config (fails before)",
      body.index("_plan_account_apply(g") < body.index("grok_cli.mask_home_servers, g.cwd") and "grok_home" in body)

for f in ("tests/python/test_ai_accounts_review5.py", "server/grok_cli.py", "server/main.py",
          "server/claude_setup_token.py", "dashboard/console-models.js"):
    t = (ROOT / f).read_text(encoding="utf-8")
    check(f"no long dash in {f}", "\u2014" not in t and "\u2013" not in t)

grok_cli.logout_huy_tien_trinh()
print()
if _fails:
    print(f"{len(_fails)} FAILED")
    sys.exit(1)
print("ALL OK")
