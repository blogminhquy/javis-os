"""AI accounts for staff: the fixes of the security review of 2026-12-22 (ai_accounts.py, main.py sign-in routes).

Each block names the finding it pins. Every check here fails on the core before those fixes.

    python tests/python/test_ai_accounts_review.py
"""
import asyncio
import faulthandler
import json
import os
import stat
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

_STATE = Path(tempfile.mkdtemp(prefix="javis-ai-review-"))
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
import aux_engine         # noqa: E402
import claude_setup_token  # noqa: E402
import grok_cli           # noqa: E402
import image_gen          # noqa: E402
import image_vision       # noqa: E402
import model_routing      # noqa: E402
import openai_oauth       # noqa: E402
import plan_accounts      # noqa: E402
import plan_ban           # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []
faulthandler.dump_traceback_later(90, exit=True)


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def model():
    return cfgmod.read_settings().get("model") or {}


def attempt(fn, *a, **kw):
    """fn's result, or the exception it raised (a core without the fix may not take the new arguments)."""
    try:
        return fn(*a, **kw)
    except Exception as e:  # noqa: BLE001
        return e


ANSWER = {"fn": lambda q: True}


def provider(q):
    return ANSWER["fn"](q)


access.set_provider(provider, name="fake", kinds=("ai_account",))
ai_accounts.set_hooks("fake", lambda *a: None, lambda *a: None)
accounts.create("lan", "Lan")
accounts.set_password("lan", "matkhau-lan-1")
accounts.create("hung", "Hung")
accounts.set_password("hung", "matkhau-hung-1")


def login(name, pw):
    c = TestClient(main.app)
    r = c.post("/auth/login", data={"username": name, "password": pw})
    assert r.json().get("ok"), r.text[:200]
    return c


owner_c = login(OWNER_NAME, OWNER_PW)
lan_c = login("lan", "matkhau-lan-1")
hung_c = login("hung", "matkhau-hung-1")
check("setup: a plugin runs AI accounts for staff", ai_accounts.ready() is True)

# The owner's extra ChatGPT account, with its login in its folder.
OWNER_ACC = "acc_0123456789"
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    m = cfg.setdefault("model", {})
    ai_accounts.put(m, "openai-oauth", OWNER_ACC, "owner")
    plan_accounts.add(m, "openai-oauth", OWNER_ACC, "Chủ")
    cfgmod.write_settings(cfg)
auth_json = plan_accounts.home("openai-oauth", OWNER_ACC) / "auth.json"
auth_json.write_text('{"tokens": {"access_token": "owner-secret"}}', encoding="utf-8")

_real_grok_start = grok_cli.login_start
grok_cli.login_start = lambda cho_giay=30.0, home=None, who="", preempt=False, env=None: {"ok": True, "xong": False, "url": "u", "code": "c"}


def pending_of(uid):
    return [a for a, p in main._PLAN_LOGIN.items() if (p or {}).get("holder") == uid]


# ============================================================
# Finding 2 (high): a sign-in on one card with another card's account id removed that account's login.
# ============================================================
for who_c, label in ((owner_c, "the owner"), (lan_c, "a person")):
    for bad in (OWNER_ACC, OWNER_ACC + ".", OWNER_ACC + "/", "main"):
        r = who_c.post("/plan-accounts/login-start", json={"provider": "grok-cli", "account_id": bad})
        got = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        aid = got.get("account_id") or ""
        check(f"{label}: grok sign-in naming {bad!r} never gets that id", aid not in (OWNER_ACC, "main"), got)
        for cancel_id in {aid, bad} - {""}:
            who_c.post("/plan-accounts/login-cancel", json={"provider": "grok-cli", "account_id": cancel_id})
            who_c.post("/plan-accounts/login-cancel", json={"provider": "openai-oauth", "account_id": cancel_id})
        check(f"{label}: and cancelling it leaves the ChatGPT login alone ({bad!r})", auth_json.exists())
check("CANARY: the owner's ChatGPT login is still there",
      auth_json.exists() and auth_json.read_text(encoding="utf-8").find("owner-secret") > 0)
if not auth_json.exists():      # a core without the fix removed it: put it back for the checks below
    auth_json.parent.mkdir(parents=True, exist_ok=True)
    auth_json.write_text('{"tokens": {"access_token": "owner-secret"}}', encoding="utf-8")

# A start that fails leaves no pending sign-in and no folder behind.
grok_cli.login_start = lambda cho_giay=30.0, home=None, who="", preempt=False, env=None: {"ok": False, "error": "no link"}
before = set(p.name for p in plan_accounts.root().iterdir())
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
check("a failed start says so", r.get("ok") is False, r)
check("a failed start leaves no pending sign-in", pending_of("lan") == [], pending_of("lan"))
check("nor a folder", set(p.name for p in plan_accounts.root().iterdir()) == before)
grok_cli.login_start = lambda cho_giay=30.0, home=None, who="", preempt=False, env=None: {"ok": True, "xong": False, "url": "u", "code": "c"}

# ============================================================
# Finding 8 (low): one live sign-in per person; old ones expire with their folder.
# ============================================================
main._PLAN_LOGIN.clear()
r1 = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"}).json()
openai_oauth.start_device_for = lambda key: {"verification_uri": "v", "user_code": "c"}
r2 = lan_c.post("/plan-accounts/login-start", json={"provider": "openai-oauth"})
check("a person's second sign-in while one is pending is refused", r2.status_code == 409, r2.text[:200])
check("the first one is still there", r1.get("account_id") in main._PLAN_LOGIN, r1)
folder1 = plan_accounts.root() / str(r1.get("account_id"))
check("its folder was made", folder1.exists())
main._PLAN_LOGIN[r1["account_id"]]["ts"] = time.time() - 3 * 3600
expire = getattr(main, "_plan_login_expire", None)
if callable(expire):
    expire()
check("an old sign-in expires", r1.get("account_id") not in main._PLAN_LOGIN)
check("and the folder it made goes with it", not folder1.exists())

# ============================================================
# Finding 1 (high): one machine-wide sign-in process must belong to the sign-in that started it.
# ============================================================
grok_cli.login_start = _real_grok_start


class FakeProc:
    def __init__(self):
        self.killed = False

    def poll(self):
        return 1 if self.killed else None

    def kill(self):
        self.killed = True


p = FakeProc()
grok_cli._LOGIN.update(proc=p, url="https://x.ai/device?secret", code="SECRET-CODE", bat_dau=time.time(),
                       who="acc_lanlanlan")
busy = attempt(getattr(grok_cli, "login_busy_for", lambda w="": False), "")
check("grok: another sign-in's `grok login` makes a new one wait", busy is True, busy)
attempt(grok_cli.logout_huy_tien_trinh, "acc_other")
check("grok: stopping another sign-in leaves this one running", p.killed is False)
d = main.grok_login_poll()
check("grok: the card's poll never shows another sign-in's link or code",
      "secret" not in json.dumps(d) and "SECRET-CODE" not in json.dumps(d), d)
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"})
check("grok: a person's start is refused while another runs, the running one kept",
      r.json().get("ok") is False and p.killed is False, r.text[:200])
main._PLAN_LOGIN.clear()
grok_cli._LOGIN.update(proc=None, url="", code="", bat_dau=0.0, who="")

FAKE = r'''#!/usr/bin/env python3
import os, sys, time
url = "https://claude.ai/oauth/authorize?" + os.environ.get("WHO", "x")
sys.stdout.write("Welcome\r\n" + url + "\r\n Paste code here if prompted > ")
sys.stdout.flush()
code = sys.stdin.readline().strip()
tok = "sk-ant-oat01-" + os.environ.get("WHO", "x") * 20 + "CCCC"
sys.stdout.write("\r\nYour OAuth token (valid for 1 year):\r\n\r\n" + tok + "\r\n\r\nStore this token securely.\r\n")
sys.stdout.flush(); time.sleep(5)
'''
fake = Path(tempfile.mkdtemp(prefix="fake-claude-")) / "claude"
fake.write_text(FAKE, encoding="utf-8")
fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
if not claude_setup_token.supported():
    print("skip the setup-token checks: no pseudo-terminal on this machine")
else:
    a = attempt(claude_setup_token.start, str(fake), {"WHO": "A"}, who="acc_aaaaaaaaaa")
    check("CANARY: setup-token starts for an extra account", isinstance(a, dict) and a.get("ok"), a)
    b = attempt(claude_setup_token.start, str(fake), {"WHO": "B"}, who="")
    check("claude: a second sign-in is refused while the first runs", isinstance(b, dict) and b.get("busy"), b)
    check("and the first one keeps running", claude_setup_token._S["proc"] is not None
          and claude_setup_token._S["proc"].poll() is None)
    sent = attempt(claude_setup_token.send_code, "x#y", who="")
    check("claude: another sign-in cannot type the code", isinstance(sent, dict) and not sent.get("ok"), sent)
    check("claude: another sign-in's poll sees nothing", attempt(claude_setup_token.poll, who="") == {"waiting": False})
    check("claude: another sign-in never takes the token", attempt(claude_setup_token.take_token, who="") == "")
    attempt(claude_setup_token.stop, "")
    check("claude: another sign-in cannot stop it", claude_setup_token._S["proc"] is not None
          and claude_setup_token._S["proc"].poll() is None)
    mine = attempt(claude_setup_token.send_code, "x#y", who="acc_aaaaaaaaaa")
    check("CANARY: its own sign-in gets its token", isinstance(mine, dict) and "AAAA" in str(mine.get("token")), mine)
    claude_setup_token.stop()

# ============================================================
# Finding 3 (medium): two finishes of one sign-in: the second writes nothing.
# ============================================================
aid = "acc_fin0000001"
entry = {"provider": "grok-cli", "label": "", "ts": time.time(), "holder": "lan", "choice": {}, "made": True}
main._PLAN_LOGIN[aid] = entry
one = attempt(main._plan_login_ok, "grok-cli", aid, entry)
two = attempt(main._plan_login_ok, "grok-cli", aid, entry)
check("the first finish adds the person's account", isinstance(one, dict) and one.get("ok"), one)
check("a second finish answers done and writes nothing",
      isinstance(two, dict) and two.get("ok") and ai_accounts.holder(model(), "grok-cli", aid) == "lan", two)

# ============================================================
# Finding 11: the owner's page and a person's account.
# ============================================================
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    for a in cfg["model"].setdefault("accounts", {}).get("grok-cli", []):
        if a["id"] == aid:
            a["label"] = "lan@example.com"
    cfgmod.write_settings(cfg)
rows = plan_accounts.view(model(), "grok-cli")
row = next((r for r in rows if r["id"] == aid), {})
check("the owner's Models row of a person's account shows no label (often an e-mail)",
      row.get("held") is True and "example.com" not in json.dumps(rows), row)
r = owner_c.post("/plan-accounts/login-start", json={"provider": "grok-cli", "account_id": aid})
check("the owner signing a person's account in again is told whose it is",
      r.status_code == 403 and ("nhóm" in r.text or "team" in r.text), r.text[:200])
saved = [dict(x, label="đổi") for x in plan_accounts.accounts(model(), "grok-cli")]
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    plan_accounts.save(cfg["model"], "grok-cli", saved)
    cfgmod.write_settings(cfg)
check("a save from the owner's page keeps the person's own label",
      any(a["id"] == aid and a["label"] == "lan@example.com" for a in plan_accounts.accounts(model(), "grok-cli")))
js = (ROOT / "dashboard" / "console-models.js").read_text(encoding="utf-8")
check("the page offers no rename, sign-in or removal on such a row", "a.main || a.held" in js and "!a.held" in js)

# ============================================================
# Finding 6 (medium): the removed hook runs after the save, outside the settings lock.
# ============================================================
seen = {}


def on_removed(provider, account, added_at=None):
    got = []

    def probe():
        took = cfgmod._SETTINGS_LOCK.acquire(timeout=0.5)
        got.append(took)
        if took:
            cfgmod._SETTINGS_LOCK.release()
    t = threading.Thread(target=probe)
    t.start()
    t.join()
    seen[(provider, account)] = {"free": bool(got and got[0]),
                                 "saved": not any(a["id"] == account for a in plan_accounts.accounts(model(), provider))}


ai_accounts.clear_hooks("fake")
ai_accounts.set_hooks("fake", lambda *a: None, on_removed)
check("CANARY: a person's account is removed", ai_accounts.remove("grok-cli", aid) is True)
got = seen.get(("grok-cli", aid)) or {}
check("the plugin hears of it with the settings lock free", got.get("free") is True, got)
check("and once the removal is saved", got.get("saved") is True, got)
ai_accounts.clear_hooks("fake")
ai_accounts.set_hooks("fake", lambda *a: None, lambda *a: None)

# ============================================================
# Finding 9 (low): a save that read settings before a sign-in was stamped keeps that stamp.
# ============================================================
merge = getattr(ai_accounts, "merge", None)
before = {"groq|acc_a": {"holder": "owner", "added_at": 1.0}}
disk = {ai_accounts.HOLDERS: {"groq|acc_a": {"holder": "owner", "added_at": 1.0},
                              "grok-cli|acc_new": {"holder": "lan", "added_at": 9.0}}}
mine = {ai_accounts.HOLDERS: {"groq|acc_a": {"holder": "owner", "added_at": 1.0}}}
if callable(merge):
    merge(mine, before, disk)
check("a stamp made while a page was saving is kept",
      mine[ai_accounts.HOLDERS].get("grok-cli|acc_new") == {"holder": "lan", "added_at": 9.0}, mine)
mine2 = {ai_accounts.HOLDERS: {}}
if callable(merge):
    merge(mine2, before, disk)
check("what the save itself removed stays removed", "groq|acc_a" not in mine2[ai_accounts.HOLDERS], mine2)
src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
check("settings_set merges the table under the settings lock",
      "ai_accounts.merge(cfg.setdefault(\"model\", {}), held_before" in src)

# ============================================================
# Finding 4 (medium) and 12 (low): direct calls never fall back to the owner's account 1 or key for a person.
# ============================================================
ANSWER["fn"] = lambda q: q.get("action") == "add"          # nobody may use anything that is not theirs
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    plan_accounts.save(cfg["model"], "openai-oauth", [{"id": "main", "label": "", "enabled": True}],
                       removed=[OWNER_ACC])
    cfg["model"]["groq_api_key"] = "gsk_owner_key_123456"
    cfgmod.write_settings(cfg)
getattr(ai_accounts, "flush", ai_accounts.flush_added)()
openai_oauth.valid_creds = lambda: {"access_token": "owner-token", "account_id": "x"}
with ai_accounts.acting_as("lan"):
    order = image_gen._image_account_order()
    check("image making: a person with no ChatGPT account gets none, not account 1", order == [], order)
    out = asyncio.run(image_vision.describe_images([str(auth_json)], "x"))
    check("image reading: a person with no ChatGPT account is refused as such", out.get("ok") is False
          and out.get("error") == ai_accounts.refusal(), out)
    check("ChatGPT HTTP calls: no credentials for that person",
          getattr(ai_accounts, "chatgpt_creds", lambda: {"x": 1})() == {})
    k = aux_engine.api_key_for("groq")
    check("background work in a person's turn never gets the owner's key", k == "", k)
check("CANARY: the owner's image making uses account 1", image_gen._image_account_order() == ["main"])
check("CANARY: the owner's background work keeps its key", aux_engine.api_key_for("groq") == "gsk_owner_key_123456")

# ============================================================
# Finding 5 (medium): a paused card never sends a person to account 1.
# ============================================================
LOCKED = "acc_locked0001"
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    ai_accounts.put(cfg["model"], "openai-oauth", LOCKED, "owner")
    plan_accounts.add(cfg["model"], "openai-oauth", LOCKED, "")
    cfgmod.write_settings(cfg)
plan_ban.trip("openai-oauth", LOCKED, "account deactivated", tell=False)
ANSWER["fn"] = lambda q: q.get("account") != LOCKED       # account 1 may be used, the locked one not
with ai_accounts.acting_as("lan"):
    got = attempt(plan_accounts.current, model(), "openai-oauth")
check("paused card: a person who may not run the locked account is refused, not sent to account 1",
      isinstance(got, ai_accounts.NoAccount), got)
check("with the pause's own words", str(got) == plan_ban.refusal("openai-oauth"), str(got))
plan_ban.forget("openai-oauth", [LOCKED])

# ============================================================
# Finding 7 (low): no folder for an extra account, or an error while choosing, is no account for a person.
# ============================================================
_home = plan_accounts.home
plan_accounts.home = lambda provider, account_id, create=True: None
with ai_accounts.acting_as("lan"):
    got = attempt(plan_accounts.use, SimpleNamespace(), "grok-cli", "acc_nofolder01")
check("a person's engine is never pointed at account 1 when its account has no folder",
      isinstance(got, ai_accounts.NoAccount), got)
plan_accounts.home = _home
_apply = plan_accounts.apply
plan_accounts.apply = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom"))
with ai_accounts.acting_as("lan"):
    got = attempt(main._plan_account_apply, SimpleNamespace(), "grok-cli", {})
check("an error while choosing a person's account refuses, never account 1", isinstance(got, ai_accounts.NoAccount),
      got)
check("CANARY: the owner's turn still falls back to account 1",
      attempt(main._plan_account_apply, SimpleNamespace(), "grok-cli", {}) == "main")
plan_accounts.apply = _apply

# ============================================================
# Issue #2763: another model's look at a person's picture runs on an account that person may use, never on account 1.
# ============================================================
_doc = main._claude_sub_doc
main._claude_sub_doc = lambda cli, prompt, m: cli
LOOK = [{"role": "system", "content": "Describe."}, {"role": "user", "content": "x"}]
ANSWER["fn"] = lambda q: False
with ai_accounts.acting_as("lan"):
    got = attempt(main._claude_sub_stream, "sonnet", LOOK)
check("a person who may use no Claude account gets no look on the owner's", isinstance(got, ai_accounts.NoAccount), got)
ANSWER["fn"] = lambda q: True
with ai_accounts.acting_as("lan"):
    got = attempt(main._claude_sub_stream, "sonnet", LOOK)
check("one who may use it gets it", not isinstance(got, Exception), got)
ANSWER["fn"] = lambda q: False
got = attempt(main._claude_sub_stream, "sonnet", LOOK)
check("CANARY: the server's own work still runs on account 1", not isinstance(got, Exception), got)
main._claude_sub_doc = _doc

# ============================================================
# Finding 13: no Javis Business version number in the core's words.
# ============================================================
# Its release note left changelog.d with the release, as every note does: it is read where it is now, the 0.795.0 entry.
def _entry(name, version):
    txt = (ROOT / name).read_text(encoding="utf-8")
    hit = re.search(r"^## [^\n]*(?<![\d.])" + re.escape(version) + r"(?![\d.])[^\n]*\n(.*?)(?=^## |\Z)", txt, re.M | re.S)
    return hit.group(1) if hit else ""


for rel, txt in (("dashboard/ai-share-slot.js", (ROOT / "dashboard/ai-share-slot.js").read_text(encoding="utf-8")),
                 ("CHANGELOG.md 0.795.0", _entry("CHANGELOG.md", "0.795.0")),
                 ("CHANGELOG.en.md 0.795.0", _entry("CHANGELOG.en.md", "0.795.0"))):
    check(f"{rel} is there", bool(txt.strip()))
    check(f"{rel} names no Javis Business version", "0.10" not in txt and "0.9." not in txt)

for f in ("server/ai_accounts.py", "server/claude_setup_token.py", "tests/python/test_ai_accounts_review.py"):
    t = (ROOT / f).read_text(encoding="utf-8")
    check(f"no long dash in {f}", "\u2014" not in t and "\u2013" not in t)

print()
if _fails:
    print(f"{len(_fails)} FAILED")
    sys.exit(1)
print("ALL OK")
