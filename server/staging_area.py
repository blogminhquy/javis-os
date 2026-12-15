"""staging_area.py - each account has its own part of the chat upload area (2026-12-15, A2).

A file dropped, pasted or picked into the chat box lands in the staging folder (STATE_DIR/.staging) and the message
carries its absolute path; the engine then reads it from there. With one account that folder was the owner's alone.
With a second account it must not be shared: one person's upload must never be readable from another person's chat.

The layout:
  - the owner keeps the staging folder itself, exactly as before (files directly in it, nothing moves);
  - an account that is not the owner gets `accounts/<user id>/` inside it.
The owner's part is the staging folder WITHOUT `accounts/`, so the owner's chat does not read an account's uploads
either (the owner sees an account's content only through a supervision view, not by default).

The sweep (media_gc.sweep_staging) already walks subfolders, so the accounts' files age out on the same rule.

`who` is the account a request or a turn runs for: "" for the owner (identity.turn_account gives "" for the owner),
an account id otherwise. Anything that is not a valid account id gets no part at all.

Stdlib only, never raises.
"""
from __future__ import annotations

import re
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
        if not who:
            if (own / ACCOUNTS) == f or (own / ACCOUNTS) in f.parents:
                return False
        return True
    except (OSError, ValueError, RuntimeError):
        return False
