"""Every Claude run follows the account order of the Claude Code card, and the card says which claude.ai login runs.

    python tests/run.py claude_account_follows_order

Customer report of 2026-12-02 (Docker on a VPS, two Claude accounts, Pro and Max): account 1's claude.ai sign-in had
landed on the Pro account. Getting a new long-lived token only replaced the backup (the sign-in with claude.ai
connectors runs first), and the card did not say which account the sign-in was. The customer then added the Max
account, moved it first and switched account 1 off, yet:
  - the no-tool shortcut, titles, bots with tools, the wiki lint, workflow steps and voice calls still ran on account 1,
    because only the dashboard chat, Telegram and background work picked the account;
  - the usage ring kept the Pro account's 71% and its plan name, read from account 1 whatever ran.
Now the engine factory starts every engine on the account that should run, the voice call does the same, the meter
is kept per account, the ring names the account in use, and the card names the claude.ai login and can switch it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-claude-acc-order-")
os.environ.pop("CLAUDE_CODE_OAUTH_TOKEN", None)

import config as cfgmod  # noqa: E402
import plan_accounts  # noqa: E402
import plan_limits  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:300]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


P = "anthropic-cli"
TOK_MAX = "sk-ant-oat01-" + "M" * 60
TOK_1 = "sk-ant-oat01-" + "A" * 60


def settings(accounts):
    s = cfgmod.read_settings()
    m = s.setdefault("model", {})
    m["claude_auth"] = "token"
    m["claude_oauth_token"] = TOK_1
    m.setdefault("accounts", {})[P] = accounts
    cfgmod.write_settings(s)
    return m


folder = plan_accounts.home(P, "acc_max")
check("an extra account has its own folder", folder is not None and Path(folder).is_dir(), folder)
check("its long-lived token is kept there", plan_accounts.save_claude_token(folder, TOK_MAX))

# 1. Max first, account 1 switched off: the account that should run is the Max one.
m = settings([{"id": "acc_max", "label": "Claude Max", "enabled": True}, {"id": "main", "label": "", "enabled": False}])
check("the account in use is the Max one", plan_accounts.current(m, P) == "acc_max", plan_accounts.current(m, P))

# 2. Every engine starts on it (the factory), not only the chat turns that applied it themselves.
import claude_cli  # noqa: E402
try:
    eng = claude_cli.claude_engine(system_prompt="x", cwd=os.environ["JAVIS_STATE_DIR"], tag="lint")
    check("a new engine runs on the Max account's folder", getattr(eng, "claude_config_dir", None) == str(folder),
          getattr(eng, "claude_config_dir", None))
    check("with the Max account's own token, not account 1's", getattr(eng, "claude_account_token", "") == TOK_MAX)
except Exception as e:  # noqa: BLE001
    check("the engine factory builds an engine here", False, f"{type(e).__name__}: {e}")

# 3. A voice call builds its own options: same account.
env = plan_accounts.claude_env(m, {"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": TOK_1})
check("a direct run gets the Max folder", env.get("CLAUDE_CONFIG_DIR") == str(folder), env)
check("and the Max token in place of account 1's", env.get("CLAUDE_CODE_OAUTH_TOKEN") == TOK_MAX, env)
vb = (SERVER / "voice_brain.py").read_text(encoding="utf-8")
check("the voice call uses it", "plan_accounts.claude_env(" in vb)
m1 = settings([{"id": "main", "label": "", "enabled": True}, {"id": "acc_max", "label": "Claude Max", "enabled": True}])
base = {"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": TOK_1}
check("account 1 first: the environment is left as it was", plan_accounts.claude_env(m1, base) is base)

# 4. The usage meter is kept per account.
plan_limits.ghi("claude", {"five_hour": {"pct": 71, "resets_at": 4102444800}, "seven_day": {"pct": 22,
                                                                                            "resets_at": 4102444800}},
                acc="main")
check("account 1 runs: its meter shows", (plan_limits.doc().get("claude") or {}).get("max") == 71, plan_limits.doc())
settings([{"id": "acc_max", "label": "Claude Max", "enabled": True}, {"id": "main", "label": "", "enabled": False}])
check("the Max account runs: account 1's 71% is not shown for it", plan_limits.doc().get("claude") is None,
      plan_limits.doc().get("claude"))
plan_limits.ghi("claude", {"five_hour": {"pct": 4, "resets_at": 4102444800}}, acc="acc_max")
got = plan_limits.doc().get("claude") or {}
check("the Max account's first report starts afresh (no Pro week left over)", got.get("max") == 4
      and "seven_day" not in got, got)
_now_acc = plan_limits.claude_account_now
plan_limits.claude_account_now = lambda: "acc_hook"
plan_limits.ghi_claude({"status": "allowed", "rateLimitType": "five_hour", "utilization": 0.11, "resetsAt": 4102444800})
plan_limits.claude_account_now = _now_acc
check("the meter hook names the account in use", (plan_limits._doc_file().get("claude") or {}).get("acc") == "acc_hook")

# 5. The ring's plan name is the account in use.
import main  # noqa: E402
plan_accounts_label = main._claude_plan_name_now()
check("the ring names the Max account (its plan, else the name given to it)", plan_accounts_label == "Claude Max",
      plan_accounts_label)

# 6. The card: the claude.ai login is named, and can be switched.
# 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
js = (ROOT / "dashboard/console-models.js").read_text(encoding="utf-8")
check("token mode names the sign-in's e-mail and plan while it runs",
      'acctLine("anthropic-cli", d.auth_runs_on === "login" ? [d.email, d.plan] : [])' in js)
check("the token row says which claude.ai account is in use", 'models.conn_who' in js and "whoRow" in js)
check("a button switches the claude.ai account", "data-conn-switch" in js and 'startClaudeToken(el, box, "relogin")' in js
      and 'CLAUDE_FLOWS.relogin = { ...CLAUDE_FLOWS.login, s1: "models.conn_s1_switch" }' in js)
for lang in ("vi", "en"):
    d = json.loads((ROOT / f"dashboard/i18n/{lang}.json").read_text(encoding="utf-8"))
    check(f"its words exist in {lang}", all(d.get(k) for k in ("models.conn_who", "models.conn_switch",
                                                                 "models.conn_s1_switch")))

# 7. Connect Claude, step 2 (the backup token) failing after step 1 signed in (same customer, 23:12).
import claude_setup_token  # noqa: E402
check("setup-token gets 45 s to print its link on a busy machine", claude_setup_token.START_WAIT_S >= 45)
st_src = (SERVER / "claude_setup_token.py").read_text(encoding="utf-8")
check("nothing printed at all is told apart from a refused sign-in", "chưa in ra gì sau" in st_src
      and "printed nothing in" in st_src)
check("step 2 failing says step 1 is done, with a retry and Later that draws the card connected",
      't("models.tok_backup_fail", { err })' in js and "data-tok-retry" in js and "data-tok-done" in js
      and "if (m0 && F.later)" in js)
for lang in ("vi", "en"):
    d = json.loads((ROOT / f"dashboard/i18n/{lang}.json").read_text(encoding="utf-8"))
    check(f"the step-2 words exist in {lang}", "{err}" in (d.get("models.tok_backup_fail") or ""))

if fails:
    print(f"\nFAIL - test_claude_account_follows_order: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_claude_account_follows_order: all pass")
