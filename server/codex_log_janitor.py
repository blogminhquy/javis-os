"""Cleanup of old Codex session logs (2026-12-15).

Why
---
Codex CLI writes one `rollout-*.jsonl` file per session under `<CODEX_HOME>/sessions/YYYY/MM/DD/` (and
`archived_sessions/`), and never deletes any. A file holds every message, every command the model ran with its full
output, and the reasoning and token counts of every turn. Javis makes them grow fast: `codex exec` takes no system
prompt, so Javis puts its whole prompt at the head of every turn's message (claude_cli.CodexCLI._query_exec), and
every background job on Codex (loops, reminders, Kanban, teams, judges) is a session file of its own. A VPS reached
tens of GB this way, growing by hundreds of MB a day.

The rule
--------
Once a day, for the Codex folder of every ChatGPT account (account 1 and each extra one of plan_accounts):

- **Age:** a log not written for `JAVIS_CODEX_LOG_DAYS` days (default 7) goes. A chat that resumes its Codex session
  writes to the same file, so a chat in use keeps its log; a chat quiet for longer than that is re-seeded from Javis's
  own history on its next turn. Tool transcripts may only have existed in the original rollout.
- **Size:** the 1 GB budget tightens the old 3 GB ceiling. An explicit `JAVIS_CODEX_LOG_MAX_GB` wins.
- **Never:** a log written in the last hour (a session may be running), anything that is not a regular
  `rollout-*` file inside `sessions/` or `archived_sessions/` (config, logins, Codex's own databases), a symlink.

Main refreshes the token statistics (usage_index) right before each run, since they are read from these files; rows
already indexed stay when the file goes.

`JAVIS_CODEX_LOG_CLEANUP=0` turns it off; `JAVIS_CODEX_LOG_DAYS=0` or `JAVIS_CODEX_LOG_MAX_GB=0` turns one rule off.
Stdlib-only, no FastAPI, no main import.
"""
from __future__ import annotations

import json
import os
import sys
import stat
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from config import STATE_DIR

REPORT_PATH = STATE_DIR / "codex_log_janitor.json"

DEFAULT_DAYS = 7.0
DEFAULT_MAX_GB = 3.0
MIN_AGE_SECONDS = 3600
INTERVAL_SECONDS = 24 * 3600
LOG_DIRS = ("sessions", "archived_sessions")
LOG_PREFIX = "rollout-"


def enabled() -> bool:
    return str(os.environ.get("JAVIS_CODEX_LOG_CLEANUP", "")).strip().lower() not in ("0", "false", "off", "no")


def _env_float(name: str, default: float) -> float:
    try:
        v = float(str(os.environ.get(name, "")).strip() or default)
    except ValueError:
        return default
    return v if v >= 0 else default


def keep_days() -> float:
    return _env_float("JAVIS_CODEX_LOG_DAYS", DEFAULT_DAYS)


def max_bytes() -> int:
    return int(_env_float("JAVIS_CODEX_LOG_MAX_GB", DEFAULT_MAX_GB) * 1e9)


def codex_homes() -> List[Path]:
    """The Codex folder of every ChatGPT account on this machine: account 1, then each extra one."""
    homes: List[Path] = []
    try:
        import plan_accounts
        homes.append(Path(plan_accounts.default_home("openai-oauth")))
        root = plan_accounts.root()
        if root.is_dir():
            homes += sorted(p / "codex" for p in root.iterdir() if (p / "codex").is_dir())
    except Exception as e:  # noqa: BLE001 - fall back on the CLI's own default
        print(f"[codex logs] accounts: {type(e).__name__}: {e}", file=sys.stderr)
        env = (os.environ.get("CODEX_HOME") or "").strip()
        homes.append(Path(env).expanduser() if env else Path.home() / ".codex")
    out, seen = [], set()
    for h in homes:
        key = _real(h)
        if key not in seen:
            seen.add(key)
            out.append(h)
    return out


def _real(path: Any) -> str:
    try:
        return str(Path(path).resolve())
    except OSError:
        return str(path)


def _logs(home: Path) -> List[Dict[str, Any]]:
    """Every Codex session log under `home`, oldest write first: {path, bytes, mtime}."""
    out = []
    for sub in LOG_DIRS:
        base = home / sub
        if not base.is_dir() or base.is_symlink():
            continue
        for root, dirs, files in os.walk(str(base), followlinks=False):
            for name in files:
                if not name.startswith(LOG_PREFIX):
                    continue
                p = os.path.join(root, name)
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                if not os.path.isfile(p) or os.path.islink(p):
                    continue
                out.append({"path": p, "bytes": int(st.st_size), "mtime": float(st.st_mtime),
                            "identity": (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)})
    out.sort(key=lambda r: r["mtime"])
    return out


def _prune_empty_dirs(home: Path) -> None:
    """Remove the day/month/year folders the deletions left empty (never `sessions/` itself)."""
    for sub in LOG_DIRS:
        base = home / sub
        if not base.is_dir() or base.is_symlink():
            continue
        for root, dirs, files in os.walk(str(base), topdown=False, followlinks=False):
            if Path(root) == base:
                continue
            try:
                os.rmdir(root)       # only succeeds when empty
            except OSError:
                pass


def plan(home: Path, *, now: float, days: float, cap: int) -> Dict[str, Any]:
    """What one folder would lose: the logs past the age, then the oldest until the rest fits under the cap."""
    logs = _logs(home)
    total = sum(r["bytes"] for r in logs)
    doomed: List[Dict[str, Any]] = []
    left = total
    for r in logs:
        age = now - r["mtime"]
        if age < MIN_AGE_SECONDS:
            break             # sorted by age: everything after is younger still
        old = days > 0 and age >= days * 86400
        over = cap > 0 and left > cap
        if not (old or over):
            break
        doomed.append({**r, "why": "age" if old else "size"})
        left -= r["bytes"]
    return {"home": str(home), "files": len(logs), "bytes": total, "doomed": doomed, "bytes_after": left}


def sweep(*, now: Optional[float] = None, dry_run: bool = False, homes: Optional[Iterable[Path]] = None,
          days: Optional[float] = None, cap: Optional[int] = None) -> Dict[str, Any]:
    """One run over every Codex folder. Returns (and saves, when it removed something) the report."""
    now = time.time() if now is None else now
    days = keep_days() if days is None else days
    import ai_storage
    cap = ai_storage.log_cap(max_bytes()) if cap is None else cap
    folders = []
    freed = removed = 0
    for home in (list(homes) if homes is not None else codex_homes()):
        p = plan(Path(home), now=now, days=days, cap=cap)
        gone = 0
        counts = {"age": 0, "size": 0}
        for r in p["doomed"]:
            if dry_run:
                gone += r["bytes"]
                counts[r["why"]] += 1
                continue
            try:
                st = os.lstat(r["path"])
                if (not stat.S_ISREG(st.st_mode)
                        or (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size) != r["identity"]):
                    continue
                os.remove(r["path"])
                gone += r["bytes"]
                removed += 1
                counts[r["why"]] += 1
            except OSError as e:
                print(f"[codex logs] {r['path']}: {e}", file=sys.stderr)
        if p["doomed"] and not dry_run:
            _prune_empty_dirs(Path(home))
        freed += gone
        folders.append({"home": p["home"], "files": p["files"], "bytes": p["bytes"],
                        "removed": sum(counts.values()), "freed": gone,
                        "by_age": counts["age"], "by_size": counts["size"]})
    report = {"at": now, "dry_run": dry_run, "keep_days": days, "max_bytes": cap, "freed": freed,
              "removed": removed if not dry_run else sum(f["removed"] for f in folders), "folders": folders}
    if removed and not dry_run:
        _save(report)
        print(f"[codex logs] removed {removed} session log(s), freed {human(freed)}", file=sys.stderr)
    return report


def usage() -> Dict[str, Any]:
    """Size of the Codex logs per account folder, and the settings in force."""
    folders = []
    for home in codex_homes():
        logs = _logs(home)
        folders.append({"home": str(home), "files": len(logs), "bytes": sum(r["bytes"] for r in logs)})
    import ai_storage
    return {"enabled": enabled(), "keep_days": keep_days(), "max_gb": ai_storage.log_cap(max_bytes()) / 1e9, "folders": folders}


def _save(report: Dict[str, Any]) -> None:
    try:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = REPORT_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(REPORT_PATH)
    except OSError as e:
        print(f"[codex logs] report not saved: {e}", file=sys.stderr)


def last_report() -> Dict[str, Any]:
    try:
        return json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def human(n: int) -> str:
    n = float(max(0, int(n or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
