"""Automatic cleanup of chat worktrees (2026-12-15).

Why
---
Every chat that works on a GitHub repo gets a worktree of its own under `STATE_DIR/worktrees` (github_repos,
0.362.0): a full checkout of the repo, plus whatever the checks built in it (virtualenvs, node_modules, caches). Until
now a worktree only went away when its repo was detached from the chat, the chat was deleted, or the repo was removed
from the brain. Chats that are simply left alone keep theirs forever, so a small VPS fills up after a few weeks of
dev sessions (tens of GB is common) and then everything on the machine fails at once.

What it does
------------
Every few hours (every half hour while the disk is low) it looks at each chat worktree and removes the ones that are
safe to remove, then reports what it freed:

- **Idle:** the chat had no turn for `JAVIS_WORKTREE_IDLE_DAYS` days (default 3). When free space on the disk is
  below `JAVIS_WORKTREE_LOW_DISK_GB` (default 5), two hours of quiet are enough.
- **Not busy:** no turn running in the chat, and no GitHub job of the chat still in flight (a push owed, CI pending,
  an open PR, a conflict waiting for a fix). Those jobs work in the worktree outside any turn.
- **Nothing to lose:** no uncommitted or untracked file (ignored files such as build output do not count), and no
  commit GitHub does not have. Anything else is kept and listed in the report, never deleted.

The chat's branch `javis/<chat>` stays in the clone. The next turn in that chat rebuilds the worktree on the same
branch before the engine starts (`github_repos.revive_worktrees`), so a cleaned chat carries on where it stopped.

Folders under `worktrees/` that no chat points to any more (left over by a crash, an old version or a chat deleted
while its work was unsaved) are cleaned with the same rule: kept when they hold work, removed otherwise. A folder with
no `.git` at all is leftover junk and goes.

`JAVIS_WORKTREE_IDLE_DAYS=0` turns the automatic run off. Stdlib-only, no FastAPI, no main import: main hands in two
callables (when a chat was last active, whether a turn runs in it now), so tests drive it with plain functions.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import coding_store
import github_repos
from config import STATE_DIR

REPORT_PATH = STATE_DIR / "worktree_janitor.json"

DEFAULT_IDLE_DAYS = 3.0
DEFAULT_LOW_DISK_GB = 5.0
LOW_DISK_IDLE_SECONDS = 2 * 3600
# A folder younger than this is never touched, whatever the disk says: `git worktree add` writes the folder before the
# chat's binding points at it, and a run landing in between would read a worktree being born as an orphan.
MIN_AGE_SECONDS = 3600
INTERVAL_SECONDS = 6 * 3600
LOW_DISK_INTERVAL_SECONDS = 30 * 60

# integ values of a github_work row that mean the chat's job is settled: nothing outside a turn needs the worktree.
_SETTLED_INTEG = ("no_pr", "merged")

LastActive = Callable[[str], Optional[float]]
Busy = Callable[[str], bool]


def _env_float(name: str, default: float) -> float:
    try:
        v = float(str(os.environ.get(name, "")).strip() or default)
    except ValueError:
        return default
    return v if v >= 0 else default


def idle_days() -> float:
    return _env_float("JAVIS_WORKTREE_IDLE_DAYS", DEFAULT_IDLE_DAYS)


def enabled() -> bool:
    return idle_days() > 0


def low_disk_bytes() -> int:
    return int(_env_float("JAVIS_WORKTREE_LOW_DISK_GB", DEFAULT_LOW_DISK_GB) * 1e9)


def free_bytes(path: Optional[Path] = None) -> int:
    """Free bytes on the disk holding `path` (the worktrees folder by default). -1 when unreadable."""
    p = Path(path or coding_store.WORKTREE_DIR)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return int(shutil.disk_usage(str(p)).free)
    except OSError:
        return -1


def disk_low(free: Optional[int] = None) -> bool:
    free = free_bytes() if free is None else free
    return 0 <= free < low_disk_bytes()


def idle_limit(free: Optional[int] = None) -> float:
    """Seconds of quiet after which a chat's worktree may go. Shorter while the disk is low."""
    limit = idle_days() * 86400
    if disk_low(free):
        limit = min(limit, LOW_DISK_IDLE_SECONDS) if limit > 0 else LOW_DISK_IDLE_SECONDS
    return limit


def next_interval() -> int:
    return LOW_DISK_INTERVAL_SECONDS if disk_low() else INTERVAL_SECONDS


def dir_size(path: Any) -> int:
    """Bytes under `path`, symlinks not followed. Best effort: unreadable entries count as 0."""
    total = 0
    for root, dirs, files in os.walk(str(path), followlinks=False):
        for name in files + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def _mtime(path: Any) -> float:
    try:
        return os.stat(str(path)).st_mtime
    except OSError:
        return 0.0


def _real(path: Any) -> str:
    try:
        return str(Path(path).resolve())
    except OSError:
        return str(path)


def _job_in_flight(sid: str, full_name: str) -> str:
    """Why a GitHub job of this chat still needs its worktree outside any turn, or ""."""
    try:
        import github_store
        rows = github_store.store().for_session(sid)
    except Exception:  # noqa: BLE001 - an unreadable job store means "keep": refusing a delete is the safe mistake
        return "job_unknown"
    for r in rows:
        if full_name and str(r.get("full_name") or "").lower() != full_name.lower():
            continue
        if r.get("exec") in ("running", "stuck") or github_store.waits_on_ci(r) \
                or r.get("integ") not in _SETTLED_INTEG or r.get("post_merge") == "pending":
            return "job"
    return ""


def _clone_of(wt: Path) -> Optional[Path]:
    """The clone a worktree belongs to, read from its `.git` file (`gitdir: <clone>/.git/worktrees/<name>`)."""
    try:
        text = (wt / ".git").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not text.startswith("gitdir:"):
        return None
    gitdir = Path(text.split(":", 1)[1].strip())
    if not gitdir.is_absolute():
        gitdir = (wt / gitdir).resolve()
    if not gitdir.is_dir() or gitdir.parent.name != "worktrees" or gitdir.parent.parent.name != ".git":
        return None
    return gitdir.parent.parent.parent


def _inside(path: Path, root: Path) -> bool:
    try:
        return Path(root).resolve() in Path(path).resolve().parents
    except OSError:
        return False


def _lock_key(folder: Dict[str, Any], clone: Path) -> str:
    """The key `ensure_worktree` locks the clone with (the registry's own spelling of its path), so a cleanup and a
    chat rebuilding its worktree never run git in the same clone at once."""
    try:
        rec = github_repos._rec_for_folder("", folder) if folder else None
        if not rec:
            real = _real(clone)
            rec = next((r for r in github_repos.list_local() if _real(r.get("path") or "") == real), None)
    except Exception:  # noqa: BLE001
        rec = None
    return str((rec or {}).get("path") or clone)


def _bound() -> List[Dict[str, Any]]:
    """Every worktree a chat points to: GitHub ones (`worktrees` per folder) and Coding-page ones (`worktree`)."""
    out = []
    for sid, rb in coding_store.all_bindings().items():
        wts = rb.get("worktrees") if isinstance(rb.get("worktrees"), dict) else {}
        for tid, path in wts.items():
            if path:
                out.append({"sid": sid, "folder_id": str(tid), "path": str(path), "kind": "github"})
        legacy = str(rb.get("worktree") or "").strip()
        if legacy:
            out.append({"sid": sid, "folder_id": str(rb.get("thu_muc") or ""), "path": legacy, "kind": "coding"})
    return out


def _remove(clone: Path, wt: Path) -> int:
    size = dir_size(wt)
    github_repos._remove_worktree(str(clone), str(wt))
    return size if not wt.exists() else 0


def sweep(last_active: LastActive, busy: Busy, *, now: Optional[float] = None, idle_seconds: Optional[float] = None,
          dry_run: bool = False) -> Dict[str, Any]:
    """One cleanup run. Returns (and saves) the report: what was removed, what was kept and why, bytes freed.

    `idle_seconds` overrides the idle rule (a person pressing "clean now" may ask for 0); the safety rules (busy, job
    in flight, unsaved or unpushed work) always hold. `dry_run` reports what would go without touching anything.
    """
    now = time.time() if now is None else now
    free_before = free_bytes()
    limit = idle_limit(free_before) if idle_seconds is None else max(0.0, float(idle_seconds))
    removed: List[Dict[str, Any]] = []
    kept: List[Dict[str, Any]] = []

    def keep(item: Dict[str, Any], reason: str, measure: bool = False) -> None:
        row = {"path": item["path"], "sid": item.get("sid", ""), "repo": item.get("repo", ""), "reason": reason}
        if measure:
            row["bytes"] = dir_size(item["path"])
        kept.append(row)

    bound = _bound()
    referenced = {_real(b["path"]) for b in bound}

    # ---- 1. Worktrees of GitHub chats ----
    for item in bound:
        if item["kind"] != "github":
            continue          # a Coding-page worktree is one the person opened by hand: theirs to remove
        wt = Path(item["path"])
        if not wt.is_dir():
            continue          # already gone: the chat's next turn rebuilds it
        sid = item["sid"]
        folder = coding_store.thu_muc(item["folder_id"]) or {}
        item["repo"] = str(folder.get("repo") or "")
        if not _inside(wt, coding_store.WORKTREE_DIR):
            keep(item, "outside")     # a binding edited by hand: never delete outside the worktrees folder
            continue
        clone = Path(folder["duong_dan"]) if folder.get("duong_dan") else _clone_of(wt)
        if clone is None or not clone.is_dir():
            keep(item, "no_clone", measure=True)
            continue
        lock_key = _lock_key(folder, clone)
        if busy(sid):
            keep(item, "busy")
            continue
        why = _job_in_flight(sid, item["repo"])
        if why:
            keep(item, why)
            continue
        last = max(float(last_active(sid) or 0), _mtime(wt))
        if now - last < limit:
            keep(item, "recent")
            continue
        kind, n = github_repos._risk_of(str(wt))
        if kind:
            keep(item, kind, measure=True)
            continue
        if dry_run:
            removed.append({**{k: item[k] for k in ("path", "sid", "repo")}, "bytes": dir_size(wt)})
            continue
        with github_repos._repo_lock(lock_key):
            if busy(sid):         # a turn may have started while the checks above ran
                keep(item, "busy")
                continue
            size = _remove(clone, wt)
            coding_store.dat_worktree_thu_muc(sid, item["folder_id"], "")
        removed.append({"path": str(wt), "sid": sid, "repo": item["repo"], "bytes": size})

    # ---- 2. Folders no chat points to ----
    root = coding_store.WORKTREE_DIR
    children = sorted(root.iterdir()) if root.is_dir() else []
    for d in children:
        if not d.is_dir() or d.is_symlink() or _real(d) in referenced:
            continue
        item = {"path": str(d), "sid": "", "repo": ""}
        if now - _mtime(d) < max(limit, MIN_AGE_SECONDS):
            keep(item, "recent")
            continue
        git_file = d / ".git"
        if not git_file.exists():
            # Not a worktree: what a failed `git worktree add` or a crash left behind (ensure_worktree deletes the
            # same thing before it adds one at that path).
            if dry_run:
                removed.append({**item, "bytes": dir_size(d)})
                continue
            size = dir_size(d)
            shutil.rmtree(d, ignore_errors=True)
            removed.append({**item, "bytes": size if not d.exists() else 0})
            continue
        clone = _clone_of(d) if git_file.is_file() else None
        if clone is None:
            keep(item, "broken", measure=True)      # its repo is gone: these files may be the only copy
            continue
        kind, n = github_repos._risk_of(str(d))
        if kind:
            keep(item, kind, measure=True)
            continue
        if dry_run:
            removed.append({**item, "bytes": dir_size(d)})
            continue
        with github_repos._repo_lock(_lock_key({}, clone)):
            size = _remove(clone, d)
        removed.append({**item, "bytes": size})

    report = {
        "at": now, "dry_run": dry_run, "idle_seconds": limit,
        "free_before": free_before, "free_after": free_bytes() if not dry_run else free_before,
        "freed": sum(int(r.get("bytes") or 0) for r in removed),
        "removed": removed, "kept": kept,
    }
    if not dry_run:
        save_report(report)
        if removed:
            print(f"[worktree cleanup] removed {len(removed)} worktree(s), freed {human(report['freed'])}; "
                  f"kept {len(kept)}", file=sys.stderr)
    return report


def save_report(report: Dict[str, Any]) -> None:
    try:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = REPORT_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(REPORT_PATH)
    except OSError as e:
        print(f"[worktree cleanup] report not saved: {e}", file=sys.stderr)


def last_report() -> Dict[str, Any]:
    try:
        return json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def usage() -> Dict[str, Any]:
    """How much the worktrees take now, and the settings in force (for the status route)."""
    root = coding_store.WORKTREE_DIR
    free = free_bytes()
    return {"dir": str(root), "bytes": dir_size(root) if root.is_dir() else 0,
            "count": sum(1 for d in root.iterdir() if d.is_dir()) if root.is_dir() else 0,
            "free": free, "disk_low": disk_low(free), "enabled": enabled(), "idle_days": idle_days(),
            "low_disk_gb": low_disk_bytes() / 1e9, "idle_seconds_now": idle_limit(free)}


def human(n: int) -> str:
    n = float(max(0, int(n or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
