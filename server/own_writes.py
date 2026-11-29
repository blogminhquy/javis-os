"""Files the server itself rewrites inside a brain, so a team step is not blamed for them (issue 1950).

A gated team step fingerprints the files of its folders that run or configure code (team_gate.protect_snapshot) and
stops for the owner when one changed. Javis rewrites some of those files on its own: the engine setup puts the hub entry
into `<brain>/.agents/mcp_config.json` (Antigravity) and `<brain>/.grok/config.toml` (Grok), and another member of the
same team can start that setup in the middle of the step. Those writes are not the step's.

Every such write goes through `server_write(path)`. It records the file's signature before and after, as a link
after -> before. `settled(path, before, now)` follows the links back from the current signature and answers whether
only server writes happened since `before`. A change by anyone else breaks the chain: the server's later rewrite links
back to that foreign signature, never to the snapshot, so the step is still stopped. The writers merge the existing
file (they keep entries they did not add), so this matters: an entry an agent slipped in survives the rewrite and must
still be reported.
"""
from __future__ import annotations

import contextlib
import os
import threading
from typing import Optional

MAX_PATHS = 500
MAX_LINKS = 32

_LOCK = threading.Lock()
_LINKS: dict = {}   # normalized path -> {after signature: before signature}


def _key(path) -> str:
    try:
        return os.path.normcase(os.path.realpath(str(path)))
    except Exception:  # noqa: BLE001
        return str(path)


def signature(path) -> Optional[tuple]:
    """(size, mtime_ns), the same shape team_gate.protect_snapshot keeps; None when the file is missing."""
    try:
        st = os.stat(str(path))
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


def record(path, before: Optional[tuple], after: Optional[tuple]) -> None:
    if before == after:
        return
    k = _key(path)
    with _LOCK:
        links = _LINKS.pop(k, None) or {}
        links[after] = before
        while len(links) > MAX_LINKS:
            links.pop(next(iter(links)))
        _LINKS[k] = links   # re-inserted last, so the oldest path is dropped first below
        while len(_LINKS) > MAX_PATHS:
            _LINKS.pop(next(iter(_LINKS)))


@contextlib.contextmanager
def server_write(path):
    """Wrap one write (or delete) of `path` by the server itself."""
    before = signature(path)
    try:
        yield
    finally:
        record(path, before, signature(path))


def settled(path, before: Optional[tuple], now: Optional[tuple]) -> bool:
    """True when `now` is reached from `before` through server writes only."""
    if now == before:
        return True
    with _LOCK:
        links = dict(_LINKS.get(_key(path)) or {})
    seen = set()
    cur = now
    while cur in links and cur not in seen:
        seen.add(cur)
        cur = links[cur]
        if cur == before:
            return True
    return False


def clear() -> None:
    """Tests only."""
    with _LOCK:
        _LINKS.clear()
