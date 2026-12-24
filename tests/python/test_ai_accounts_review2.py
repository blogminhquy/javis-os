"""AI accounts for staff: the fixes of the second review of 2026-12-22 (sign-in processes, pauses, locks, hooks).

Each block names the finding it pins. Every check here fails on the core of 809162a0 (before those fixes).

    python tests/python/test_ai_accounts_review2.py
"""
import asyncio
import faulthandler
import json
import os
import stat
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

_STATE = Path(tempfile.mkdtemp(prefix="javis-ai-review2-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
OUT = Path(tempfile.mkdtemp(prefix="javis-fake-env-"))
os.environ["FAKE_OUT_DIR"] = str(OUT)

import config as cfgmod   # noqa: E402

OWNER_NAME, OWNER_PW = "admin", "matkhau-chu-1"
_s = cfgmod.read_settings()
_s["auth"] = {"username": OWNER_NAME, **dict(zip(("password_hash", "salt"), cfgmod.hash_password(OWNER_PW)))}
cfgmod.write_settings(_s)

import main               # noqa: E402
import access             # noqa: E402
import accounts           # noqa: E402
import ai_accounts        # noqa: E402
import bot_oauth_rotation  # noqa: E402
import claude_cli         # noqa: E402
import claude_setup_token  # noqa: E402
import grok_cli           # noqa: E402
import openai_oauth       # noqa: E402
import plan_accounts      # noqa: E402
import plan_ban           # noqa: E402
import stt                # noqa: E402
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


def model():
    return cfgmod.read_settings().get("model") or {}


def alive(p):
    return p is not None and p.poll() is None


ANSWER = {"fn": lambda q: True}
access.set_provider(lambda q: ANSWER["fn"](q), name="fake", kinds=("ai_account",))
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


GROK = fake_cli("grok", r'''
import json, os, sys, time
out = os.environ.get("FAKE_OUT_DIR", "")
if out:
    json.dump({k: os.environ.get(k) for k in ("BROWSER", "DISPLAY", "GROK_HOME", "HOME")},
              open(os.path.join(out, "grok-%d.json" % os.getpid()), "w"))
print("Open https://accounts.x.ai/device?user_code=ABCD-EFGH", flush=True)
time.sleep(120)
''')
CLAUDE = fake_cli("claude", r'''
import os, sys, time
print("Visit https://claude.ai/oauth/authorize?" + str(os.getpid()), flush=True)
sys.stdin.readline()
time.sleep(120)
''')
grok_cli.find_grok_cli = lambda: GROK
grok_cli.co_co = lambda *a: False
claude_cli.find_claude_cli = lambda: CLAUDE


def reset_grok():
    grok_cli.logout_huy_tien_trinh()


def reset_claude_ui():
    stop = getattr(claude_cli, "login_stop", None)
    if callable(stop):
        stop()
    else:
        p = claude_cli._LOGIN.get("proc")
        if alive(p):
            p.kill()
        claude_cli._LOGIN.update(proc=None)


# ============================================================
# Finding 2: `grok login` start claims its slot before the process runs; never two processes.
# ============================================================
a = attempt(grok_cli.login_start, 10.0, None, "acc_aaaaaaaaaa")
pa = grok_cli._LOGIN.get("proc")
check("CANARY: a grok sign-in starts", isinstance(a, dict) and a.get("ok") and alive(pa), a)
b = attempt(grok_cli.login_start, 10.0, None, "acc_bbbbbbbbbb")
check("grok: another sign-in's start is refused, the first keeps running",
      isinstance(b, dict) and b.get("busy") and alive(pa) and grok_cli._LOGIN.get("proc") is pa, b)
reset_grok()
# A second start arriving while the first is still launching its process.
_popen, inner = grok_cli.subprocess.Popen, {}


def popen_with_race(*args, **kw):
    if not inner:
        inner["r"] = attempt(grok_cli.login_start, 10.0, None, "acc_racer00001")
    return _popen(*args, **kw)


grok_cli.subprocess.Popen = popen_with_race
first = attempt(grok_cli.login_start, 10.0, None, "acc_first00001")
grok_cli.subprocess.Popen = _popen
check("grok: a start racing one still launching is refused", isinstance(inner.get("r"), dict)
      and inner["r"].get("busy"), inner.get("r"))
check("and the first start keeps its process", isinstance(first, dict) and first.get("ok")
      and grok_cli._LOGIN.get("who") == "acc_first00001", first)
reset_grok()

# ============================================================
# Finding 1: Windows `claude auth login`: the same slot rules.
# ============================================================
a = attempt(claude_cli.auth_login_ui_start, None, "")
po = claude_cli._LOGIN.get("proc")
check("CANARY: the card's `claude auth login` starts", isinstance(a, dict) and a.get("ok") and alive(po), a)
b = attempt(claude_cli.auth_login_ui_start, {"CLAUDE_CONFIG_DIR": str(_STATE / "x")}, "acc_member0001")
check("claude login: a team member's start never replaces the owner's process",
      isinstance(b, dict) and b.get("busy") and alive(po) and claude_cli._LOGIN.get("proc") is po, b)
check("claude login: the member's cancel cannot stop it", attempt(getattr(claude_cli, "login_stop", None) or
                                                                  (lambda w: None), "acc_member0001") is False
      and alive(po))
reset_claude_ui()
check("claude login: stopping the slot resets whose it is", claude_cli._LOGIN.get("who", "") == "")
_cpopen, inner = claude_cli.subprocess.Popen, {}


def cpopen_with_race(*args, **kw):
    if not inner:
        inner["r"] = attempt(claude_cli.auth_login_ui_start, None, "acc_racer00002")
    return _cpopen(*args, **kw)


claude_cli.subprocess.Popen = cpopen_with_race
first = attempt(claude_cli.auth_login_ui_start, None, "acc_first00002")
claude_cli.subprocess.Popen = _cpopen
check("claude login: a start racing one still launching is refused",
      isinstance(inner.get("r"), dict) and inner["r"].get("busy"), inner.get("r"))
check("and the first keeps the slot", isinstance(first, dict) and first.get("ok")
      and claude_cli._LOGIN.get("who") == "acc_first00002", first)
reset_claude_ui()

# ============================================================
# Finding 7: `claude setup-token` claims its slot before the command runs.
# ============================================================
if claude_setup_token.supported():
    _spopen, inner = claude_setup_token.subprocess.Popen, {}

    def spopen_with_race(*args, **kw):
        if not inner:
            inner["r"] = attempt(claude_setup_token.start, CLAUDE, None, "acc_racer00003")
        return _spopen(*args, **kw)

    claude_setup_token.subprocess.Popen = spopen_with_race
    first = attempt(claude_setup_token.start, CLAUDE, None, "acc_first00003")
    claude_setup_token.subprocess.Popen = _spopen
    check("setup-token: a start racing one still launching is refused",
          isinstance(inner.get("r"), dict) and inner["r"].get("busy"), inner.get("r"))
    check("and the first keeps the slot", isinstance(first, dict) and first.get("ok")
          and claude_setup_token._S.get("who") == "acc_first00003", first)
    claude_setup_token.stop()

# ============================================================
# Finding 4 and 5: a member never holds the owner's sign-in hostage; its process opens no browser here.
# ============================================================
main._PLAN_LOGIN.clear()
for f in OUT.glob("*.json"):
    f.unlink()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
maid = r.get("account_id")
mproc = grok_cli._LOGIN.get("proc")
check("CANARY: a team member's grok sign-in starts", r.get("ok") and alive(mproc), r)
time.sleep(0.5)
envs = [json.loads(f.read_text(encoding="utf-8")) for f in OUT.glob("grok-*.json")]
check("its process opens no browser on this machine", envs and all(
    e.get("BROWSER") in ("true", "rem") and (not sys.platform.startswith("linux") or e.get("DISPLAY") == "")
    for e in envs), envs)
env = attempt(getattr(main, "_signin_env", lambda *a: {}), "anthropic-cli", _STATE / "acc" / "claude")
check("nor does an extra Claude account's sign-in", isinstance(env, dict) and env.get("BROWSER") in ("true", "rem"),
      env)
ts0 = (main._PLAN_LOGIN.get(maid) or {}).get("ts")
e0 = main._PLAN_LOGIN.get(maid)
time.sleep(0.05)
r2 = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli", "account_id": maid}).json()
check("a restart keeps the sign-in's age", r2.get("ok") and (main._PLAN_LOGIN.get(maid) or {}).get("ts") == ts0, r2)
# Finding 9 (third part): a poll that read the record before the restart still finishes it.
check("a restart keeps the same record, so a poll of the earlier run still finishes it",
      main._PLAN_LOGIN.get(maid) is e0)
mproc = grok_cli._LOGIN.get("proc")
d = asyncio.run(main.grok_login_start())
check("the owner's own grok sign-in takes the place of the member's", isinstance(d, dict) and d.get("ok")
      and grok_cli._LOGIN.get("who") == "" and not alive(mproc), d)
p = lan_c.get("/plan-accounts/login-poll", params={"provider": "grok-cli", "account_id": maid}).json()
check("and the member is told why its sign-in stopped", p.get("ok") is False
      and ("owner" in p.get("error", "") or "Chủ máy" in p.get("error", "")), p)
reset_grok()

reset_grok()
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
maid = r.get("account_id")
mproc = grok_cli._LOGIN.get("proc")
c = owner_c.post("/plan-accounts/login-cancel", json={"provider": "grok-cli", "account_id": maid}).json()
check("the owner can stop a team member's sign-in", c.get("ok") is True and not alive(mproc)
      and maid not in main._PLAN_LOGIN, c)
c = owner_c.post("/plan-accounts/login-cancel", json={"provider": "grok-cli", "account_id": "acc_nothing001"}).json()
check("a cancel that stopped nothing says so", c.get("ok") is False, c)

reset_grok()
main._PLAN_LOGIN.clear()
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
maid = r.get("account_id")
mproc = grok_cli._LOGIN.get("proc")
if maid in main._PLAN_LOGIN:
    main._PLAN_LOGIN[maid]["ts"] = time.time() - 3 * 3600
attempt(getattr(main, "_plan_login_expire", lambda: None))
time.sleep(0.2)
check("an expired sign-in's process is stopped too", r.get("ok") and not alive(mproc)
      and maid not in main._PLAN_LOGIN, r)
reset_grok()


class Alive:
    def poll(self):
        return None

    def kill(self):
        pass


claude_cli._LOGIN.update(proc=Alive(), who="acc_old0000001", javis_who="acc_old0000001", claim=None,
                        born=time.time() - 3600)
check("an old `claude auth login` no longer blocks the card", main._claude_ui_busy("") is False)
claude_cli._LOGIN.update(proc=None, who="", born=0.0)

# ============================================================
# Finding 3: a card paused on a team member's locked account does not break the owner's paths.
# ============================================================
LOCKED = "acc_lanlocked01"
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    ai_accounts.put(cfg["model"], "openai-oauth", LOCKED, "lan")
    plan_accounts.add(cfg["model"], "openai-oauth", LOCKED, "")
    cfgmod.write_settings(cfg)
plan_ban.trip("openai-oauth", LOCKED, "account deactivated", tell=False)
ANSWER["fn"] = lambda q: q.get("holder") != "lan" or q.get("user_id") == "lan"
got = attempt(plan_accounts.current, model(), "openai-oauth")
check("the owner's path on a card paused on a member's account still gets an account", got == "main", got)
with ai_accounts.acting_as("lan"):
    pass
plan_ban.forget("openai-oauth", [LOCKED])
ANSWER["fn"] = lambda q: True

# ============================================================
# Finding 6: a lock met on a person's own ChatGPT account is recorded on that account.
# ============================================================
OWN = "acc_lanown00001"
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    plan_accounts.save(cfg["model"], "openai-oauth", [{"id": "main", "label": "", "enabled": True}],
                       removed=[LOCKED])
    ai_accounts.put(cfg["model"], "openai-oauth", OWN, "lan")
    plan_accounts.add(cfg["model"], "openai-oauth", OWN, "")
    cfgmod.write_settings(cfg)
getattr(ai_accounts, "flush", lambda: None)()
plan_accounts.signed_in = lambda provider, aid: True
ANSWER["fn"] = lambda q: q.get("holder") == "lan"
openai_oauth.valid_creds_for = lambda aid: {"access_token": "tok-" + aid, "account_id": "x"}
openai_oauth.valid_creds = lambda: {"access_token": "tok-main", "account_id": "x"}
noted = []
_note = plan_ban.note_error
plan_ban.note_error = lambda provider, text, account="main": noted.append(account) or False
with ai_accounts.acting_as("lan"):
    creds = ai_accounts.chatgpt_creds()

    async def one_error():
        async def events():
            yield {"type": "error", "content": "account_deactivated"}
        return [ev async for ev in bot_oauth_rotation._watch_main(events(), creds.get("access_token"))] \
            if "access_token" in bot_oauth_rotation._watch_main.__code__.co_varnames else \
            [ev async for ev in bot_oauth_rotation._watch_main(events())]
    asyncio.run(one_error())
plan_ban.note_error = _note
check("CANARY: the person's turn gets its own account's token", creds.get("access_token") == "tok-" + OWN, creds)
check("a lock met on it is recorded on that account, not account 1", noted == [OWN], noted)
for rel in ("server/image_vision.py", "server/stt.py"):
    src = (ROOT / rel).read_text(encoding="utf-8")
    check(f"{rel} records a lock on the account it asked", "chatgpt_account_of(" in src)
ANSWER["fn"] = lambda q: True

# ============================================================
# Finding 8: the owner's and an extra account's device codes never mix.
# ============================================================
_post = openai_oauth.httpx.post
seq = {"n": 0}


def fake_post(url, **kw):
    seq["n"] += 1
    me = seq["n"]
    if me == 1:   # the extra account's request: the owner's start runs while it waits
        openai_oauth.start_device()
    return SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                           json=lambda: {"device_auth_id": f"dev{me}", "user_code": f"CODE-{me}", "interval": 5})


openai_oauth.httpx.post = fake_post
openai_oauth._pending.clear()
attempt(openai_oauth.start_device_for, "acc_dev0000001")
openai_oauth.httpx.post = _post
check("the owner's device code is kept", openai_oauth._pending.get("user_code") == "CODE-2", openai_oauth._pending)
check("the extra account's is its own", (openai_oauth._pending_acc.get("acc_dev0000001") or {}).get("user_code")
      == "CODE-1", openai_oauth._pending_acc.get("acc_dev0000001"))

# ============================================================
# Finding 9: a removal whose save failed tells the plugin nothing; a member's channel voice uses its own keys.
# ============================================================
heard = []
ai_accounts.clear_hooks("fake")
ai_accounts.set_hooks("fake", lambda *a: None, lambda *a: heard.append(a))
_write = cfgmod.write_settings
cfgmod.write_settings = lambda cfg: (_ for _ in ()).throw(OSError("disk full"))
ok = ai_accounts.remove("openai-oauth", OWN)
cfgmod.write_settings = _write
getattr(ai_accounts, "flush", lambda: None)()
check("CANARY: the failed removal says so", ok is False)
check("the plugin never hears of a removal that was not saved", heard == [], heard)
check("the account is still there", any(a["id"] == OWN for a in plan_accounts.accounts(model(), "openai-oauth")))

with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    cfg["model"].update(groq_api_key="gsk_owner_groq", openai_api_key="sk-owner-openai",
                        gemini_api_key="gem-owner")
    cfgmod.write_settings(cfg)
seen = {}


async def fake_listen(data, name, keys, **kw):
    seen.update(keys)
    return {"ok": False}


_listen = stt.listen_any
stt.listen_any = fake_listen
ANSWER["fn"] = lambda q: q.get("action") == "add"
with ai_accounts.acting_as("lan"):
    asyncio.run(main._stt_nghe(b"OggS", "voice.oga"))
check("a team member's channel voice never gets the owner's keys",
      not any(seen.get(k) for k in ("groq", "openai", "gemini")), {k: seen.get(k) for k in ("groq", "openai", "gemini")})
seen.clear()
asyncio.run(main._stt_nghe(b"OggS", "voice.oga"))
check("CANARY: the owner's channel voice keeps them", seen.get("groq") == "gsk_owner_groq"
      and seen.get("openai") == "sk-owner-openai", seen)
stt.listen_any = _listen

for f in ("tests/python/test_ai_accounts_review2.py", "server/grok_cli.py", "server/claude_cli.py",
          "server/openai_oauth.py"):
    t = (ROOT / f).read_text(encoding="utf-8")
    check(f"no long dash in {f}", "\u2014" not in t and "\u2013" not in t)

reset_grok()
reset_claude_ui()
print()
if _fails:
    print(f"{len(_fails)} FAILED")
    sys.exit(1)
print("ALL OK")
