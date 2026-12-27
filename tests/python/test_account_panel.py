"""The account part of the composer's usage sheet: which account runs, switching it, an API key's money (2026-12-18).

    python tests/run.py account_panel      (no network)

Contract:
1. Pure parts: "use this account" puts it first and switched on, the others keep their order; a key shows only its
   last four characters; Javis's spending sums one card's costs for today and this month; the providers' balance
   replies (OpenRouter key + credits, DeepSeek) read into one shape, and a missing reply gives nothing, not an error.
2. GET /plan-limits/account: a plan card lists its sign-ins with the running one marked; an API card lists its keys
   by tail only (never a key), with spending, the balance where the provider gives one, and its billing page.
3. POST /plan-limits/use: the chosen account runs next (first on its card, switched on, its rest lifted); an id the
   card does not hold, a signed-out or provider-locked sign-in, or a card without accounts is refused and nothing
   changes. Choosing another account of a card paused by a lock switches the locked accounts off.
4. GET /plan-limits/accounts gives every plan account's own meter (the rings of the Models page), without the accounts
   people on the team signed in.
5. All these routes are the owner's.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-acc-panel-"))
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
_HOME = _TMP / "home"
for d in (".codex", ".grok", ".claude"):
    (_HOME / d).mkdir(parents=True, exist_ok=True)
os.environ["HOME"] = str(_HOME)
os.environ["USERPROFILE"] = str(_HOME)
for v in ("CODEX_HOME", "GROK_HOME", "CLAUDE_CONFIG_DIR", "XAI_API_KEY", "JAVIS_REQUIRE_LOGIN"):
    os.environ.pop(v, None)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import account_panel as A  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. pure parts ----------------------------------------------------------------------------------------
items = [{"id": "main", "enabled": True}, {"id": "b", "enabled": False}, {"id": "c", "enabled": True}]
mv = A.move_first(items, "b")
check("use: the chosen account goes first", [a["id"] for a in mv] == ["b", "main", "c"])
check("use: it is switched on", mv[0]["enabled"] is True)
check("use: the caller's list is not changed", items[1]["enabled"] is False and items[0]["id"] == "main")
check("use: an id the card does not hold changes nothing", [a["id"] for a in A.move_first(items, "zz")] == ["main", "b", "c"])

check("a key shows its last four characters only", A.tail("sk-or-v1-abcdef123456789f2c") == "…9f2c")
check("a short or empty value shows nothing", A.tail("abc") == "" and A.tail("") == "" and A.tail(None) == "")

days = {"2026-12-18": {"openrouter|a": {"cost": 0.5}, "openrouter|b": {"cost": 0.25}, "deepseek|x": {"cost": 9}},
        "2026-12-01": {"openrouter|a": {"cost": 2.0}},
        "2026-11-30": {"openrouter|a": {"cost": 100.0}},
        "2026-12-02": {"openrouter|a": {"cost": None}, "openrouterx|a": {"cost": 50}}}
sp = A.spend(days, "openrouter", "2026-12-18")
check("spending today sums the card's models", sp["today"] == 0.75, sp)
check("this month leaves last month and other cards out (a card whose name starts the same too)", sp["month"] == 2.75, sp)
check("no usage: zero, not an error", A.spend({}, "openai", "2026-12-18") == {"today": 0.0, "month": 0.0})

orr = A.read_openrouter({"data": {"limit": 10, "limit_remaining": 2.4, "limit_reset": "monthly", "usage": 7.6}},
                        {"data": {"total_credits": 20, "total_usage": 7.6}})
check("OpenRouter: money left and added", orr.get("remaining") == 12.4 and orr.get("total") == 20.0, orr)
check("OpenRouter: the key's own limit and what it used", orr.get("limit") == 10.0 and orr.get("limit_used") == 7.6, orr)
o2 = A.read_openrouter({"data": {"limit": None, "is_free_tier": True}}, {})
check("OpenRouter: no limit on the key, no credits reply: only what is known", "limit" not in o2 and o2.get("free_tier") is True
      and "remaining" not in o2, o2)
check("OpenRouter: nothing known gives nothing", A.read_openrouter({}, {}) == {})
ds = A.read_deepseek({"is_available": True, "balance_infos": [
    {"currency": "CNY", "total_balance": "70.00"}, {"currency": "USD", "total_balance": "4.82"}]})
check("DeepSeek: US dollars first when the account holds both", ds == {"currency": "USD", "remaining": 4.82}, ds)
check("DeepSeek: an empty account says so", A.read_deepseek({"is_available": False, "balance_infos": [
    {"currency": "CNY", "total_balance": "0"}]}).get("empty") is True)
check("DeepSeek: an odd reply gives nothing", A.read_deepseek({}) == {} and A.read_deepseek({"balance_infos": [{}]}) == {})
check("a card with no balance API asks nobody", asyncio.run(A.balance("anthropic-api", "sk-ant-xxxxxxxx")) == {})
check("every API card with a key has its billing page",
      all(A.BALANCE_URL.get(p, "").startswith("https://") for p in
          ("openrouter", "anthropic-api", "openai", "gemini", "groq", "deepseek", "ollama")))

# ---- 2-4. the routes ------------------------------------------------------------------------------------
import access  # noqa: E402
import config as cfgmod  # noqa: E402
import model_routing as R  # noqa: E402
import plan_accounts as P  # noqa: E402
import usage_store  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

tbl = access.load_table()
check("both routes are the owner's", tbl.get("GET /plan-limits/account") == "owner" and tbl.get("POST /plan-limits/use") == "owner")

cfg = cfgmod.read_settings()
m = cfg.setdefault("model", {})
R.save_accounts(m, "openrouter", [{"id": "k1", "label": "Main", "enabled": True, "key": "sk-or-v1-0000000000009f2c"},
                                  {"id": "k2", "label": "", "enabled": False, "key": "sk-or-v1-111111111111a1b2"}],
                "openrouter_key")
P.add(m, "openai-oauth", "acc_b", "Plus phụ")
P.add(m, "openai-oauth", "acc_out", "")
fb = P.home("openai-oauth", "acc_b")
(fb / "auth.json").write_text(json.dumps({"tokens": {"access_token": "a", "refresh_token": "r"}}), encoding="utf-8")
cfgmod.write_settings(cfg)


async def _fake_balance(provider, key, now=None):
    return {"currency": "USD", "remaining": 12.4, "total": 20.0, "seen_tail": key[-4:]} if provider == "openrouter" else {}

A.balance = _fake_balance
usage_store.record("openrouter", "some/model", 1000, 500, cost=0.42)

c = TestClient(main.app, base_url="http://127.0.0.1:8080")

r = c.get("/plan-limits/account", params={"provider": "openrouter"}).json()
check("API card: answered", r.get("ok") and r.get("kind") == "api", r)
body = json.dumps(r)
check("API card: no key in the answer, tails only", "0000000000009f2c" not in body and "111111111111a1b2" not in body
      and [a["tail"] for a in r["accounts"]] == ["…9f2c", "…a1b2"], r.get("accounts"))
check("API card: the key that runs now is marked", [a["current"] for a in r["accounts"]] == [True, False])
check("API card: the balance is asked for the key that runs", r.get("balance", {}).get("seen_tail") == "9f2c", r.get("balance"))
check("API card: Javis's spending today", r.get("spend", {}).get("today") == 0.42, r.get("spend"))
check("API card: its billing page", r.get("balance_url") == A.BALANCE_URL["openrouter"])

u = c.post("/plan-limits/use", data={"provider": "openrouter", "account": "k2"}).json()
m2 = cfgmod.read_settings()["model"]
acc2 = R.accounts(m2, "openrouter", "openrouter_key")
check("switch key: answered", u.get("ok") is True, u)
check("switch key: it goes first and is switched on", acc2[0]["id"] == "k2" and acc2[0]["enabled"] is True)
check("switch key: the old single-key field follows (older callers read it)", m2.get("openrouter_key", "").endswith("a1b2"))
check("switch key: the other key keeps its key", acc2[1]["key"].endswith("9f2c"))
r = c.get("/plan-limits/account", params={"provider": "openrouter"}).json()
check("switch key: the panel now marks it", [a["id"] for a in r["accounts"] if a["current"]] == ["k2"])

bad = c.post("/plan-limits/use", data={"provider": "openrouter", "account": "nope"})
check("an id the card does not hold is refused", bad.status_code == 400)
check("and nothing changed", R.accounts(cfgmod.read_settings()["model"], "openrouter", "openrouter_key")[0]["id"] == "k2")

r = c.get("/plan-limits/account", params={"provider": "openai-oauth"}).json()
ids = [a["id"] for a in r.get("accounts", [])]
check("plan card: its sign-ins in the card's order", r.get("kind") == "plan" and ids == ["main", "acc_b", "acc_out"], r)
check("plan card: account 1 runs", r.get("current") == "main")
check("plan card: a sign-in that is not finished says so", {a["id"]: a for a in r["accounts"]}["acc_out"]["signed_in"] is False)

R.mark_rest("openai-oauth", "acc_b", seconds=600)
u = c.post("/plan-limits/use", data={"provider": "openai-oauth", "account": "acc_b"}).json()
m3 = cfgmod.read_settings()["model"]
check("switch sign-in: answered", u.get("ok") is True, u)
check("switch sign-in: it goes first", [a["id"] for a in P.accounts(m3, "openai-oauth")][0] == "acc_b")
check("switch sign-in: chosen on purpose, so its rest is lifted and it runs next",
      not R.resting_until("openai-oauth", "acc_b") and P.current(m3, "openai-oauth") == "acc_b")
# GET /plan-limits/accounts (2026-12-27): the ring of every account row on the Models page.
import plan_limits  # noqa: E402
import time as _time  # noqa: E402
_now = int(_time.time())
_day = P.home("openai-oauth", "acc_b") / "sessions" / "2026" / "12" / "27"
_day.mkdir(parents=True, exist_ok=True)
(_day / "rollout-b.jsonl").write_text(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
    "primary": {"used_percent": 62.0, "window_minutes": 300, "resets_at": _now + 9000},
    "secondary": {"used_percent": 9.0, "window_minutes": 10080, "resets_at": _now + 90000}}}}) + "\n", encoding="utf-8")
cfg = cfgmod.read_settings(); P.add(cfg["model"], "anthropic-cli", "acc_c", "Max 2"); cfgmod.write_settings(cfg)
plan_limits.ghi("claude", {"five_hour": {"pct": 12, "resets_at": _now + 9000}}, _now, acc="acc_c")
rr = c.get("/plan-limits/accounts").json()
got = rr.get("accounts") or {}
check("rings: each account carries its own numbers", rr.get("ok") and got["openai-oauth"].get("acc_b", {}).get("max") == 62
      and got["anthropic-cli"].get("acc_c", {}).get("max") == 12, rr)
check("rings: an account that has not run yet is absent", "main" not in got["openai-oauth"] and "main" not in got["anthropic-cli"], got)
check("rings: the thresholds come along", rr.get("nguong") == {"canh_bao": plan_limits.CANH_BAO, "sat": plan_limits.SAT})
import ai_accounts  # noqa: E402
_holder = ai_accounts.holder
ai_accounts.holder = lambda mm, pid, aid: "tam" if aid == "acc_b" else _holder(mm, pid, aid)
check("rings: an account a person on the team signed in is left out",
      "acc_b" not in c.get("/plan-limits/accounts").json()["accounts"]["openai-oauth"])
ai_accounts.holder = _holder
# A provider lock (plan_ban): the locked account cannot be chosen; choosing another one switches the locked one off
# (its lock goes with it, the card runs again) and never erases the lock while leaving that account on.
import plan_ban  # noqa: E402
fd2 = P.home("openai-oauth", "acc_d")
(fd2 / "auth.json").write_text(json.dumps({"tokens": {"access_token": "a", "refresh_token": "r"}}), encoding="utf-8")
cfg = cfgmod.read_settings()
P.add(cfg["model"], "openai-oauth", "acc_d", "")
cfgmod.write_settings(cfg)
plan_ban.trip("openai-oauth", "acc_b", "account suspended", tell=False)
check("a locked account cannot be chosen",
      c.post("/plan-limits/use", data={"provider": "openai-oauth", "account": "acc_b"}).status_code == 400
      and "acc_b" in plan_ban.locked("openai-oauth"))
u = c.post("/plan-limits/use", data={"provider": "openai-oauth", "account": "acc_d"}).json()
m4 = cfgmod.read_settings()["model"]
acc4 = {a["id"]: a for a in P.accounts(m4, "openai-oauth")}
check("choosing another account of a locked card works", u.get("ok") is True and P.current(m4, "openai-oauth") == "acc_d", u)
check("the locked account is switched off, so rotation never moves back onto it", acc4["acc_b"]["enabled"] is False)
check("its lock goes with it and the card runs again", not plan_ban.locked("openai-oauth") and not plan_ban.paused("openai-oauth"))

check("a signed-out sign-in cannot be chosen",
      c.post("/plan-limits/use", data={"provider": "openai-oauth", "account": "acc_out"}).status_code == 400)
check("a card without accounts is refused",
      c.post("/plan-limits/use", data={"provider": "ollama-local", "account": "x"}).status_code == 400)
check("an unknown card is refused", c.get("/plan-limits/account", params={"provider": "nope"}).status_code == 400)

print()
if _fails:
    print(f"ĐỎ {len(_fails)}: " + "; ".join(_fails))
    raise SystemExit(1)
print("Tất cả xanh.")
