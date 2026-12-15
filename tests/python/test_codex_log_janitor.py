"""Cleanup of old Codex session logs (codex_log_janitor, 2026-12-15).

    python tests/run.py codex_log_janitor

Covered: logs past 7 days go, recent ones stay; over the 3 GB cap the oldest go first; a log written in the last hour
is never touched; only `rollout-*` files inside sessions/ and archived_sessions/ are touched (config, logins,
databases, symlinks never); empty day folders are pruned; every ChatGPT account folder is covered; dry run; settings.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
import time
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-cxl-")
os.environ["JAVIS_STATE_DIR"] = _STATE
_HOME = tempfile.mkdtemp(prefix="home-")
os.environ["HOME"] = _HOME
os.environ["USERPROFILE"] = _HOME
for _k in ("CODEX_HOME", "JAVIS_CODEX_LOG_CLEANUP", "JAVIS_CODEX_LOG_DAYS", "JAVIS_CODEX_LOG_MAX_GB"):
    os.environ.pop(_k, None)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import codex_log_janitor as cl  # noqa: E402
import plan_accounts  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


NOW = time.time()
DAY = 86400


def log(home, rel, size, age_days, name=None):
    p = Path(home) / rel / (name or f"rollout-{rel.replace('/', '-')}-{size}-{age_days}.jsonl")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    t = NOW - age_days * DAY
    os.utime(p, (t, t))
    return p


main_home = Path(_HOME) / ".codex"
check("account 1 is ~/.codex", [str(h) for h in cl.codex_homes()] == [str(main_home)])

# ---- Age ----
old = log(main_home, "sessions/2026/12/01", 100, 14)
edge = log(main_home, "sessions/2026/12/08", 100, 7.1)
fresh = log(main_home, "sessions/2026/12/14", 100, 1)
archived = log(main_home, "archived_sessions", 100, 30)
config = main_home / "config.toml"
config.write_text("model = 'x'\n", encoding="utf-8")
auth = main_home / "auth.json"
auth.write_text("{}", encoding="utf-8")
os.utime(config, (NOW - 90 * DAY,) * 2)
os.utime(auth, (NOW - 90 * DAY,) * 2)
other = log(main_home, "sessions/2026/12/01", 100, 40, name="notes.jsonl")
db = main_home / "state_5.sqlite"
db.write_bytes(b"db")
os.utime(db, (NOW - 90 * DAY,) * 2)
target = log(Path(_HOME) / "elsewhere", "keep", 100, 60, name="rollout-precious.jsonl")
link = main_home / "sessions" / "2026" / "12" / "01" / "rollout-link.jsonl"
try:
    link.symlink_to(target)
except OSError:          # Windows without the symlink privilege: the check below is skipped
    link = None

dry = cl.sweep(now=NOW, dry_run=True)
check("a dry run counts what would go", dry["removed"] == 3 and old.exists())
rep = cl.sweep(now=NOW)
check("a log not written for 14 days goes", not old.exists())
check("one just past 7 days goes", not edge.exists())
check("archived sessions follow the same rule", not archived.exists())
check("a log from yesterday stays", fresh.exists())
check("config, login and Codex's database are never touched", config.exists() and auth.exists() and db.exists())
check("a file that is not a rollout log is never touched", other.exists())
if link is not None:
    check("a symlink and what it points to are never touched", link.is_symlink() and target.exists())
check("the report counts files and bytes", rep["removed"] == 3 and rep["freed"] == 300)
check("emptied day folders are pruned", not (main_home / "sessions" / "2026" / "12" / "08").exists())
check("sessions/ itself stays", (main_home / "sessions").is_dir())
check("the report is saved", cl.last_report().get("removed") == 3)

# ---- Size cap: oldest first, never a log written in the last hour ----
home2 = Path(tempfile.mkdtemp(prefix="codex2-"))
a = log(home2, "sessions/a", 400, 5)
b = log(home2, "sessions/b", 400, 4)
c = log(home2, "sessions/c", 400, 3)
live = log(home2, "sessions/d", 400, 0.01)        # written 15 minutes ago
rep = cl.sweep(now=NOW, homes=[home2], days=7, cap=900)
check("over the cap the oldest go until the rest fits", not a.exists() and not b.exists() and c.exists())
check("the folder report says why", rep["folders"][0]["by_size"] == 2 and rep["folders"][0]["by_age"] == 0)
rep = cl.sweep(now=NOW, homes=[home2], days=7, cap=100)
check("a log written in the last hour is never deleted, even over the cap", live.exists() and not c.exists())
check("cap 0 means no cap", cl.plan(home2, now=NOW, days=0, cap=0)["doomed"] == [])

# ---- Every ChatGPT account ----
extra = plan_accounts.root() / "acc2" / "codex"
x_old = log(extra, "sessions/2026/11/01", 50, 20)
check("extra accounts are covered", str(extra) in [str(h) for h in cl.codex_homes()])
cl.sweep(now=NOW)
check("their old logs go too", not x_old.exists())
os.environ["CODEX_HOME"] = str(home2)
check("CODEX_HOME moves account 1", str(home2) == str(cl.codex_homes()[0]))
os.environ.pop("CODEX_HOME", None)

# ---- Settings ----
check("defaults: 7 days, 3 GB", cl.keep_days() == 7 and cl.max_bytes() == 3_000_000_000)
os.environ["JAVIS_CODEX_LOG_DAYS"] = "nonsense"
os.environ["JAVIS_CODEX_LOG_MAX_GB"] = "-2"
check("bad values fall back to the defaults", cl.keep_days() == 7 and cl.max_bytes() == 3_000_000_000)
os.environ["JAVIS_CODEX_LOG_DAYS"] = "14"
os.environ["JAVIS_CODEX_LOG_MAX_GB"] = "0.5"
check("both can be changed", cl.keep_days() == 14 and cl.max_bytes() == 500_000_000)
for k in ("JAVIS_CODEX_LOG_DAYS", "JAVIS_CODEX_LOG_MAX_GB"):
    os.environ.pop(k, None)
check("on by default", cl.enabled())
os.environ["JAVIS_CODEX_LOG_CLEANUP"] = "0"
check("JAVIS_CODEX_LOG_CLEANUP=0 turns it off", not cl.enabled())
os.environ.pop("JAVIS_CODEX_LOG_CLEANUP", None)
check("the daily run", cl.INTERVAL_SECONDS == 86400)
u = cl.usage()
check("usage lists each account folder with its size", len(u["folders"]) == 2 and u["folders"][0]["bytes"] == 100)

print()
if _fails:
    print(f"FAIL {len(_fails)} test: " + ", ".join(_fails))
    sys.exit(1)
print("TẤT CẢ PASS")
