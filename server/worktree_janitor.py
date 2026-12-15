"""Keep only the worktrees chats are working in (2026-12-15).

Why
---
Every chat that works on a GitHub repo gets a worktree of its own under `STATE_DIR/worktrees` (github_repos,
0.362.0): a full checkout of the repo, plus whatever the checks built in it (virtualenvs, node_modules, caches). Until
now a worktree only went away when its repo was detached from the chat, the chat was deleted, or the repo was removed
from the brain. Chats that are simply left alone kept theirs forever, so a small VPS filled up after a few weeks of
dev chats (tens of GB) and then everything on the machine failed at once.

The rule
--------
A worktree exists while its chat is working in it. It goes, driven by what happens rather than by a timer:

- **Another chat starts a turn** (`release_others`): every other chat quiet for more than `JAVIS_WORKTREE_KEEP_MINUTES`
  (default 30, so switching between two chats does not rebuild them each time) gives its worktree back.
- **The chat's PR is merged and settled, or the chat is archived** (`release_chat`): its worktree goes at once.
- **Once a day** (`sweep`) the same rule runs over every chat, for the last chat used when no other chat starts after
  it, and over folders no chat points to any more (left by a crash, an old version, or a chat deleted while its work
  was unsaved). A folder with no `.git` is leftover junk.

Whatever the trigger, a worktree is kept when removing it could lose or break something, and the report says why:
a turn runs in the chat (or in the team whose chat it is); a GitHub job of the chat is in flight (a push owed, CI
pending, an open PR, a conflict, the post-merge check), since those jobs work in the worktree outside any turn; an
uncommitted or untracked file (ignored build output does not count); a commit GitHub does not have.

The chat's branch stays in the clone, and the branch the worktree was on is remembered
(`github_repos.set_parked_branch`). The chat's next turn rebuilds the worktree on that branch before the engine starts
(`github_repos.revive_worktrees`), so it carries on where it stopped.

`JAVIS_WORKTREE_CLEANUP=0` turns all of it off. Stdlib-only, no FastAPI, no main import: main hands in two callables
through `configure` (when a chat was last active, whether a turn runs in it), so tests drive it with plain functions.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import coding_store
import github_repos
from config import STATE_DIR

REPORT_PATH = STATE_DIR / "worktree_janitor.json"

DEFAULT_KEEP_MINUTES = 30.0
# A folder no chat points to and younger than this is never touched: `git worktree add` writes the folder before the
# chat's binding points at it, and a sweep landing in between would read a worktree being born as an orphan.
ORPHAN_MIN_AGE_SECONDS = 3600
INTERVAL_SECONDS = 24 * 3600

# integ values of a github_work row that mean the chat's job is settled: nothing outside a turn needs the worktree.
_SETTLED_INTEG = ("no_pr", "merged")

LastActive = Callable[[str], Optional[float]]
Busy = Callable[[str], bool]

# Until main configures them: nobody active, and everyone busy, so nothing a chat points to is ever removed.
_deps: Dict[str, Any] = {"last_active": lambda sid: None, "busy": lambda sid: True}
# One run at a time: two runs would race on the same clone and count the same folder twice.
_run_lock = threading.Lock()


def configure(last_active: LastActive, busy: Busy) -> None:
    _deps["last_active"] = last_active
    _deps["busy"] = busy


def enabled() -> bool:
    return str(os.environ.get("JAVIS_WORKTREE_CLEANUP", "")).strip().lower() not in ("0", "false", "off", "no")


def keep_seconds() -> float:
    """Seconds a chat keeps its worktree after its last turn while another chat works."""
    try:
        v = float(str(os.environ.get("JAVIS_WORKTREE_KEEP_MINUTES", "")).strip() or DEFAULT_KEEP_MINUTES)
    except ValueError:
        v = DEFAULT_KEEP_MINUTES
    return max(0.0, v) * 60


def free_bytes(path: Optional[Path] = None) -> int:
    """Free bytes on the disk holding `path` (the worktrees folder by default). -1 when unreadable."""
    p = Path(path or coding_store.WORKTREE_DIR)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return int(shutil.disk_usage(str(p)).free)
    except OSError:
        return -1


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


def _inside(path: Path, root: Path) -> bool:
    try:
        return Path(root).resolve() in Path(path).resolve().parents
    except OSError:
        return False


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


def _kept(item: Dict[str, Any], reason: str, measure: bool = False) -> Dict[str, Any]:
    row = {"path": item["path"], "sid": item.get("sid", ""), "repo": item.get("repo", ""), "reason": reason}
    if measure:
        row["bytes"] = dir_size(item["path"])
    return row


def _release_bound(item: Dict[str, Any], now: float, keep: float, dry_run: bool) -> Tuple[Optional[dict], Optional[dict]]:
    """Try to remove one chat's GitHub worktree. Returns (removed row, None) or (None, kept row); (None, None) when
    there is nothing on disk to remove."""
    wt = Path(item["path"])
    if not wt.is_dir():
        return None, None    # already gone: the chat's next turn rebuilds it
    sid = item["sid"]
    folder = coding_store.thu_muc(item["folder_id"]) or {}
    item["repo"] = str(folder.get("repo") or "")
    if not _inside(wt, coding_store.WORKTREE_DIR):
        return None, _kept(item, "outside")    # a binding edited by hand: never delete outside the worktrees folder
    clone = Path(folder["duong_dan"]) if folder.get("duong_dan") else _clone_of(wt)
    if clone is None or not clone.is_dir():
        return None, _kept(item, "no_clone", measure=True)
    busy = _deps["busy"]
    if busy(sid):
        return None, _kept(item, "busy")
    why = _job_in_flight(sid, item["repo"])
    if why:
        return None, _kept(item, why)
    last = max(float(_deps["last_active"](sid) or 0), _mtime(wt))
    if now - last < keep:
        return None, _kept(item, "recent")
    kind, _n = github_repos._risk_of(str(wt))
    if kind:
        return None, _kept(item, kind, measure=True)
    if dry_run:
        return {"path": str(wt), "sid": sid, "repo": item["repo"], "bytes": dir_size(wt)}, None
    with github_repos._repo_lock(_lock_key(folder, clone)):
        if busy(sid):         # a turn may have started while the checks above ran
            return None, _kept(item, "busy")
        branch = coding_store.nhanh_hien_tai(str(wt))
        if item["repo"] and branch:
            github_repos.set_parked_branch(sid, item["repo"], branch)
        size = _remove(clone, wt)
        coding_store.dat_worktree_thu_muc(sid, item["folder_id"], "")
    return {"path": str(wt), "sid": sid, "repo": item["repo"], "bytes": size}, None


def _orphans(referenced: set, now: float, dry_run: bool) -> Tuple[List[dict], List[dict]]:
    """Folders under worktrees/ that no chat points to."""
    removed: List[dict] = []
    kept: List[dict] = []
    root = coding_store.WORKTREE_DIR
    for d in (sorted(root.iterdir()) if root.is_dir() else []):
        if not d.is_dir() or d.is_symlink() or _real(d) in referenced:
            continue
        item = {"path": str(d), "sid": "", "repo": ""}
        if now - _mtime(d) < ORPHAN_MIN_AGE_SECONDS:
            kept.append(_kept(item, "recent"))
            continue
        git_file = d / ".git"
        if not git_file.exists():
            # Not a worktree: what a failed `git worktree add` or a crash left behind (ensure_worktree deletes the
            # same thing before it adds one at that path).
            size = dir_size(d)
            if not dry_run:
                shutil.rmtree(d, ignore_errors=True)
            removed.append({**item, "bytes": size if dry_run or not d.exists() else 0})
            continue
        clone = _clone_of(d) if git_file.is_file() else None
        if clone is None:
            kept.append(_kept(item, "broken", measure=True))     # its repo is gone: these files may be the only copy
            continue
        kind, _n = github_repos._risk_of(str(d))
        if kind:
            kept.append(_kept(item, kind, measure=True))
            continue
        if dry_run:
            removed.append({**item, "bytes": dir_size(d)})
            continue
        with github_repos._repo_lock(_lock_key({}, clone)):
            size = _remove(clone, d)
        removed.append({**item, "bytes": size})
    return removed, kept


def _run(trigger: str, items: Iterable[Dict[str, Any]], *, now: Optional[float], keep: float, dry_run: bool,
         orphans: bool, blocking: bool) -> Dict[str, Any]:
    if not _run_lock.acquire(blocking=blocking):
        return {"trigger": trigger, "skipped": "another run is going on", "removed": [], "kept": [], "freed": 0}
    try:
        now = time.time() if now is None else now
        free_before = free_bytes()
        removed: List[dict] = []
        kept: List[dict] = []
        bound = _bound()
        for item in items if items is not None else bound:
            if item.get("kind") != "github":
                continue      # a Coding-page worktree is one the person opened by hand: theirs to remove
            r, k = _release_bound(dict(item), now, keep, dry_run)
            if r:
                removed.append(r)
            if k:
                kept.append(k)
        if orphans:
            r, k = _orphans({_real(b["path"]) for b in bound}, now, dry_run)
            removed += r
            kept += k
        report = {"trigger": trigger, "at": now, "dry_run": dry_run, "keep_seconds": keep,
                  "free_before": free_before, "free_after": free_before if dry_run else free_bytes(),
                  "freed": sum(int(r.get("bytes") or 0) for r in removed), "removed": removed, "kept": kept}
        if removed and not dry_run:
            save_report(report)
            print(f"[worktree cleanup] {trigger}: removed {len(removed)} worktree(s), freed {human(report['freed'])}",
                  file=sys.stderr)
        return report
    finally:
        _run_lock.release()


def sweep(*, now: Optional[float] = None, keep: Optional[float] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Every chat and every folder no chat points to (the daily run, and "clean now"). Returns the report."""
    return _run("sweep", None, now=now, keep=keep_seconds() if keep is None else max(0.0, keep), dry_run=dry_run,
                orphans=True, blocking=True)


def release_others(active_sid: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    """A turn starts in `active_sid`: every other chat quiet for longer than the keep time gives its worktree back.
    Never waits: when another run is going on, this one is skipped (that run does the same work)."""
    items = [b for b in _bound() if b["sid"] != str(active_sid or "")]
    return _run("turn", items, now=now, keep=keep_seconds(), dry_run=False, orphans=False, blocking=False)


def release_chat(sid: str, *, trigger: str = "chat") -> Dict[str, Any]:
    """The chat's work is settled (PR merged and checked, or the chat archived): its worktree goes now, under the same
    safety rules (a turn or a job in flight, unsaved or unpushed work keeps it)."""
    items = [b for b in _bound() if b["sid"] == str(sid or "")]
    return _run(trigger, items, now=None, keep=0.0, dry_run=False, orphans=False, blocking=True)


def _in_background(fn: Callable, *args, **kw) -> None:
    """Run a release off the caller's path (a turn, a route, the GitHub watcher): removing a few GB takes seconds."""
    if not enabled():
        return

    def _go():
        try:
            fn(*args, **kw)
        except Exception as e:  # noqa: BLE001 - a cleanup must never surface in a turn
            print(f"[worktree cleanup] {getattr(fn, '__name__', 'run')}: {type(e).__name__}: {e}", file=sys.stderr)
    threading.Thread(target=_go, name="worktree-cleanup", daemon=True).start()


def release_others_soon(active_sid: str) -> None:
    _in_background(release_others, active_sid)


def release_chat_soon(sid: str, trigger: str = "chat") -> None:
    _in_background(release_chat, sid, trigger=trigger)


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
    return {"dir": str(root), "bytes": dir_size(root) if root.is_dir() else 0,
            "count": sum(1 for d in root.iterdir() if d.is_dir()) if root.is_dir() else 0,
            "free": free_bytes(), "enabled": enabled(), "keep_minutes": keep_seconds() / 60}


def human(n: int) -> str:
    n = float(max(0, int(n or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
