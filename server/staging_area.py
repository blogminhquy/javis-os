"""staging_area.py - each account has its own part of the chat upload area (2026-12-15, A2).

A file dropped, pasted or picked into the chat box lands in the staging folder (STATE_DIR/.staging) and the message
carries its absolute path; the engine then reads it from there. With one account that folder was the owner's alone.
With a second account it must not be shared: one person's upload must never be readable from another person's chat.

The layout:
  - the owner keeps the staging folder itself, exactly as before (files directly in it, nothing moves);
  - an account that is not the owner gets `accounts/<user id>/` inside it.
The owner's part is the staging folder WITHOUT `accounts/`, so the hub's file tools in the owner's chat do not read an
account's uploads either. That is the hub's boundary only: the owner runs the machine, and an engine of the owner with
its own shell or file reading (Claude Code, Codex, Grok Build, javis_terminal at Full access) can still open them.

The sweep (media_gc.sweep_staging) already walks subfolders, so the accounts' files age out on the same rule.

`who` is the account a request or a turn runs for: "" for the owner (identity.turn_account gives "" for the owner),
an account id otherwise. Anything that is not a valid account id gets no part at all.

Stdlib only, never raises.
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Optional

ACCOUNTS = "accounts"
# The shape of an account id (identity._USER_ID_RE). Checked again here: the id becomes a folder name.
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def area(staging, who: str = "") -> Optional[Path]:
    """The part of the staging folder `who` uploads into and reads from, not resolved. The owner (""): the staging
    folder. An account: `accounts/<id>`. None for anything else."""
    who = str(who or "")
    if not who:
        return Path(staging)
    if not _ID_RE.match(who):
        return None
    return Path(staging) / ACCOUNTS / who


def holds(staging, who: str, path) -> bool:
    """Is `path` a regular file inside the part of the staging folder that belongs to `who`. Resolved, so a link or a
    ".." that leaves the part is refused. The owner's part never includes `accounts/`."""
    try:
        own = area(staging, who)
        if own is None:
            return False
        own = own.resolve()
        f = Path(str(path)).resolve()
        if not (own in f.parents and f.is_file()):
            return False
        # casefold: on a case-insensitive disk (macOS, Windows) `Accounts/lan/x` is the same file as `accounts/lan/x`.
        if not who and f.relative_to(own).parts[0].casefold() == ACCOUNTS:
            return False
        return True
    except (OSError, ValueError, RuntimeError):
        return False


# ---- how much an account may upload (2026-12-15) ----
# The owner's uploads have no cap, as before. An account that is not the owner writes into the server's disk through
# /upload, so it is capped: one file, and everything in its part (the sweep frees it after a few days).
ACCOUNT_FILE_MAX = 25 * 1024 * 1024
ACCOUNT_TOTAL_MAX = 200 * 1024 * 1024


def used(staging, who: str) -> int:
    """Bytes in `who`'s part of the staging folder (an account's only; the owner's part holds every other upload)."""
    own = area(staging, who) if who else None
    if own is None:
        return 0
    total = 0
    stack = [str(own)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def size_refusal(content_length, used_bytes: int = 0) -> str:
    """Why an account's upload of this declared size is refused, "" when it may go ahead. A request with no
    Content-Length is refused: a browser always sends one, and without it the size is unknown until the disk fills."""
    try:
        size = int(str(content_length or "").strip())
    except ValueError:
        size = -1
    if size < 0:
        return "length_required"
    if size > ACCOUNT_FILE_MAX:
        return "file_too_large"
    if used_bytes + size > ACCOUNT_TOTAL_MAX:
        return "quota_full"
    return ""


# Uploads of an account still in flight: their declared size counts against its total until the response is sent,
# so many uploads sent at once cannot each see the same free room (round 2 of the A2 review).
_reserved: dict = {}
_reserved_lock = threading.Lock()


def reserved(who: str) -> int:
    with _reserved_lock:
        return _reserved.get(str(who or ""), 0)


def try_reserve(who: str, size: int, used_bytes: int) -> str:
    """Check `size` against what `who` has on disk plus what is in flight, and hold it when it fits. "" when held
    (call `release` with the same size once the upload is over), else the refusal (`size_refusal`)."""
    with _reserved_lock:
        why = size_refusal(size, used_bytes + _reserved.get(who, 0))
        if not why:
            _reserved[who] = _reserved.get(who, 0) + int(size)
        return why


def release(who: str, size: int) -> None:
    with _reserved_lock:
        left = _reserved.get(who, 0) - int(size)
        if left > 0:
            _reserved[who] = left
        else:
            _reserved.pop(who, None)
