"""Turn a blob-less install into a full clone, once (2026-12-21).

The desktop installers clone Javis with `git clone --filter=blob:none`: every commit, but file contents only for the
checked-out version. git then downloads older contents on its own, the moment a command needs them, and it does so
with a separate round trip to the release host for every commit it walks. `git log -p`, `git log --stat`, `git blame`
or `git log -S` over a history of three thousand commits is three thousand downloads. On 2026-12-21 four machines sent
7,328 `info/refs` and 6,543 `git-upload-pack` requests to git.javisos.com that way, one of them 3,089 in 72 minutes,
and the release host ran out of its daily request allowance.

So the server asks for the rest of the history in ONE download, a while after it starts, and then takes the filter
off the remote. After that no git command in the install folder needs the network for an old file, whoever runs it
(the owner, a coding agent, the updater's rollback).

- Nothing here runs for an install that is not a git checkout (Docker image) or is already a full clone: the check
  is one local `git config` read.
- A failed try (no network, a git older than 2.36 that lacks `--refetch`) leaves the clone exactly as it was and is
  tried again no sooner than a day later, at a later start.
- `remote.<name>.promisor` is removed only when git confirms that no object is missing any more. Until then git may
  still fetch a missing object, which is what keeps a half-finished clone working.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import subprocess
import time
from pathlib import Path
from typing import List, Optional

import winproc
from config import STATE_DIR

ROOT = Path(__file__).resolve().parent.parent
STATE = "full-clone.json"
RETRY = 24 * 3600                 # a failed try waits this long before the next one
START_DELAY = (120.0, 1200.0)     # seconds after the server starts, random so machines do not ask together
FETCH_TIMEOUT = 1800              # the whole history is about 100 MB
QUICK_TIMEOUT = 120


def _state_path() -> Path:
    return Path(STATE_DIR) / STATE


def _read_state() -> dict:
    try:
        d = json.loads(_state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write_state(d: dict) -> None:
    try:
        p = _state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass


def _git(root: Path, args: List[str], timeout: int = QUICK_TIMEOUT) -> Optional[subprocess.CompletedProcess]:
    """One git command in `root`. None when git is missing or the command ran out of time."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"      # a private remote must fail, never wait for a password nobody types
    try:
        return subprocess.run(["git", "-C", str(root)] + args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env, creationflags=winproc.no_window())
    except (OSError, subprocess.TimeoutExpired):
        return None


def filtered_remotes(root: Path = ROOT) -> List[str]:
    """Names of the remotes this checkout fetches from with a filter. Empty for a full clone or a folder without git."""
    if not (Path(root) / ".git").exists():
        return []
    r = _git(root, ["config", "--local", "--get-regexp", r"^remote\..*\.partialclonefilter$"])
    if r is None or r.returncode != 0:
        return []
    names = []
    for line in (r.stdout or "").splitlines():
        key = line.split(" ", 1)[0]
        name = key[len("remote."):-len(".partialclonefilter")]
        if name and not name.startswith("-") and name not in names:
            names.append(name)
    return names


def _nothing_missing(root: Path) -> bool:
    r = _git(root, ["rev-list", "--objects", "--all", "--missing=print"], timeout=600)
    if r is None or r.returncode != 0:
        return False
    return not any(line.startswith("?") for line in (r.stdout or "").splitlines())


def complete(root: Path = ROOT) -> dict:
    """Download what the filter left out and take the filter off. Returns {"done": [...], "failed": [...]}.

    One `git fetch --refetch --no-filter <remote>` per filtered remote: a single download of the whole history. Only
    after it succeeds is the filter removed, so a failure changes nothing. FETCH_HEAD is left alone: the updater
    merges from it and must never find this download's entry there.
    """
    done, failed = [], []
    for name in filtered_remotes(root):
        r = _git(root, ["fetch", "--refetch", "--no-filter", "--no-tags", "--no-write-fetch-head", "--quiet", name], timeout=FETCH_TIMEOUT)
        if r is None or r.returncode != 0:
            failed.append(name)
            continue
        _git(root, ["config", "--local", "--unset-all", f"remote.{name}.partialclonefilter"])
        done.append(name)
    if done and not failed and _nothing_missing(root):
        for name in done:
            _git(root, ["config", "--local", "--unset-all", f"remote.{name}.promisor"])
    return {"done": done, "failed": failed}


def run_once(root: Path = ROOT, now: Optional[float] = None) -> str:
    """"full" (nothing to do), "done", "failed", or "wait" (a failed try less than a day ago)."""
    now = time.time() if now is None else now
    if not filtered_remotes(root):
        return "full"
    tried = _read_state().get("tried_at") or 0
    try:
        tried = float(tried)
    except (TypeError, ValueError):
        tried = 0.0
    if tried and 0 <= now - tried < RETRY:
        return "wait"
    _write_state({"tried_at": now})       # written first: a server stopped mid-download does not retry at every start
    out = complete(root)
    if out["failed"] or not out["done"]:
        return "failed"
    return "done"


async def run_after_start() -> None:
    """Background task for the server's start: wait a random while, then do the one download off the event loop."""
    try:
        if not filtered_remotes(ROOT):
            return
        await asyncio.sleep(random.uniform(*START_DELAY))
        await asyncio.to_thread(run_once, ROOT)
    except asyncio.CancelledError:
        raise
    except Exception:
        pass
