"""The Antigravity model list comes from the account an `agy` run uses now, not always from account 1 (#2193).

    python tests/run.py antigravity_model_list_account      (no network, no real `agy`)

Report: with several Antigravity accounts, account 1 was offered 4 models and the account placed first (the one chat
turns ran on) 20. The picker ran `agy models` under the server's own HOME (account 1), so it showed the 4, and the
10-minute cache kept them whatever account was moved to the top. /voice/options asked the same way.

This rebuilds that scene with a fake `agy`: `agy models` answers with one list per HOME.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-agy-list-"))
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
_FAKE_HOME = _TMP / "home"
_FAKE_HOME.mkdir(parents=True, exist_ok=True)
os.environ["HOME"] = str(_FAKE_HOME)
os.environ["USERPROFILE"] = str(_FAKE_HOME)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import antigravity_cli  # noqa: E402
import config as cfgmod  # noqa: E402
import plan_accounts as P  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


AGY = "antigravity-cli"
# Extra Antigravity accounts are Linux only (file login); the account logic itself is the same everywhere.
P.available = lambda provider: provider in P.KIND

MAIN_LIST = ["gemini-4-hydrogen-low", "gemini-4-hydrogen-high"]
EXTRA_LIST = ["gemini-4-neon-high", "gemini-4-carbon", "claude-opus-5-5", "claude-sonnet-5-5"]

# ---- the scene: account 1 (the machine's login) and one extra account, signed in ----
cfg = cfgmod.read_settings()
P.add(cfg["model"], AGY, "acc_two", "Two")
cfgmod.write_settings(cfg)
TWO_HOME = P.home(AGY, "acc_two")
(TWO_HOME / ".gemini" / "antigravity-cli").mkdir(parents=True, exist_ok=True)
(TWO_HOME / ".gemini" / "antigravity-cli" / "antigravity-oauth-token").write_text("tok", encoding="utf-8")

# `agy`, faked: `--help` without --output-format (plain `agy models`), and one model list per HOME.
asked = []


def fake_run(argv, **kw):
    if argv[1:] == ["--help"]:
        return subprocess.CompletedProcess(argv, 0, "Usage: agy [flags]\n  --model\n", "")
    env = kw.get("env")
    asked.append(env)
    home = (env if env is not None else os.environ).get("HOME")
    ids = EXTRA_LIST if home == str(TWO_HOME) else MAIN_LIST
    return subprocess.CompletedProcess(argv, 0, "Fetching available models...\n" + "\n".join(
        i + "\t" + i.title() for i in ids) + "\n", "")


antigravity_cli.find_antigravity_cli = lambda: "agy-fake"
antigravity_cli.subprocess.run = fake_run


def set_accounts(order=("main", "acc_two"), main_on=True, two_on=True):
    c = cfgmod.read_settings()
    on = {"main": main_on, "acc_two": two_on}
    P.save(c["model"], AGY, [{"id": a, "label": "", "enabled": on[a]} for a in order])
    cfgmod.write_settings(c)
    return c["model"]


class _Engine:
    agy_home = None


# ---- 1. list_models with an account's variables runs agy under that HOME ----
asked.clear()
got = antigravity_cli.list_models({"HOME": str(TWO_HOME), P.AGY_FILE_STORAGE: "true"})
check("list_models(env) asks agy under the account's HOME", got == EXTRA_LIST, got)
check("...with the server's own variables kept and file storage on",
      asked and asked[-1].get("PATH") == os.environ.get("PATH") and asked[-1].get(P.AGY_FILE_STORAGE) == "true")
asked.clear()
check("list_models() still runs with the server's own environment", antigravity_cli.list_models() == MAIN_LIST
      and asked == [None], asked)

import main  # noqa: E402

# ---- 2. the reported scene: the extra account placed first; the picker shows its models ----
main._PROV_MODELS_CACHE.clear()
m = set_accounts(order=("acc_two", "main"))
asked.clear()
r1 = asyncio.run(main.provider_models_index(AGY))
check("extra account first: the picker shows its models, not account 1's", r1.get("models") == EXTRA_LIST, r1)
check("...asked under that account's HOME with file storage",
      [(e or {}).get("HOME") for e in asked] == [str(TWO_HOME)] and asked[0].get(P.AGY_FILE_STORAGE) == "true", asked)
e = _Engine()
P.apply(e, AGY, m)
check("...the same account a chat turn runs on", e.agy_home == str(TWO_HOME), e.agy_home)

# ---- 3. switching accounts misses the 10-minute cache ----
set_accounts(order=("main", "acc_two"))
asked.clear()
r2 = asyncio.run(main.provider_models_index(AGY))
check("account 1 moved first: the cache does not repeat the extra account's list",
      r2.get("models") == MAIN_LIST and not r2.get("cached"), r2)
check("...and account 1 is asked exactly as before (the server's own environment)", asked == [None], asked)
r3 = asyncio.run(main.provider_models_index(AGY))
check("...account 1's list is kept for account 1", r3.get("models") == MAIN_LIST and r3.get("cached"), r3)
set_accounts(order=("acc_two", "main"))
r4 = asyncio.run(main.provider_models_index(AGY))
check("moving the extra account back first asks it again", r4.get("models") == EXTRA_LIST and not r4.get("cached"), r4)

# ---- 4. the extra account switched off: back to account 1 ----
main._PROV_MODELS_CACHE.clear()
set_accounts(order=("acc_two", "main"), two_on=False)
asked.clear()
r5 = asyncio.run(main.provider_models_index(AGY))
check("extra account switched off: account 1's list, asked as before", r5.get("models") == MAIN_LIST
      and asked == [None], (r5, asked))

# ---- 5. no extra account at all: exactly as before ----
c = cfgmod.read_settings()
P.save(c["model"], AGY, [{"id": "main", "label": "", "enabled": True}])
cfgmod.write_settings(c)
main._PROV_MODELS_CACHE.clear()
asked.clear()
r6 = asyncio.run(main.provider_models_index(AGY))
check("only account 1: its list, with the server's own environment", r6.get("models") == MAIN_LIST
      and asked == [None], (r6, asked))

# ---- 6. voice: the model lists and the voice agy follow the same account ----
import voice_brain  # noqa: E402

c = cfgmod.read_settings()
P.add(c["model"], AGY, "acc_two", "Two")
cfgmod.write_settings(c)
m = set_accounts(order=("acc_two", "main"))
got = [x["id"] for x in main._voice_brain_models("antigravity", cfgmod.read_settings())]
check("voice model list: the extra account's models", got == EXTRA_LIST, got)
from fastapi.testclient import TestClient  # noqa: E402

d = TestClient(main.app, base_url="http://127.0.0.1").get("/voice/options").json()
agy_item = next((b for b in d.get("brain_providers") or [] if b.get("id") == "antigravity"), {})
check("/voice/options lists the extra account's models",
      [x["id"] for x in agy_item.get("models") or []] == EXTRA_LIST, agy_item)
venv = voice_brain._agy_account_env()
check("the voice agy runs on that account too", (venv or {}).get("HOME") == str(TWO_HOME)
      and venv.get(P.AGY_FILE_STORAGE) == "true", venv)
set_accounts(order=("main", "acc_two"))
check("account 1 first: the voice agy keeps the server's own environment", voice_brain._agy_account_env() is None)
got = [x["id"] for x in main._voice_brain_models("antigravity", cfgmod.read_settings())]
check("...and the voice list is account 1's", got == MAIN_LIST, got)

print()
if _fails:
    print(f"{len(_fails)} FAIL: " + ", ".join(_fails))
    sys.exit(1)
print("All Antigravity model list account tests passed.")
