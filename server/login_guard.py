"""Wrong passwords typed on the sign-in form: who they are counted against, and what happens when they pour in.

main.py keeps the count of one visitor (`_LOGIN_FAILS`, a short lock after a few failures). Here:

- `visitor`: one visitor is one IPv4 address or one IPv6 /64, what a single home or server is handed.
- a rush: many visitors failing together (`RUSH_FAILS` within `WINDOW`). While it lasts, only a network the owner has
  signed in from before may try, and it is counted as one visitor. Nobody already signed in notices.
"""
import threading
import time
from collections import deque

import security_log

WINDOW = 900          # seconds a failure counts towards a rush
QUIET = 4 * WINDOW    # a rush that comes back sooner than this is the same one: the owner has been told
RUSH_FAILS = 150      # failures from every visitor together: one locked visitor alone makes about 24 in a window

_lock = threading.Lock()
_fails = deque()
_told_until = 0.0


def visitor(ip: str) -> str:
    """The key failures of this address are counted under."""
    if ":" in str(ip or "") and "." not in str(ip):
        return security_log.network_of(ip) or str(ip)
    return str(ip or "")


def _count(now: float) -> int:
    while _fails and _fails[0] < now - WINDOW:
        _fails.popleft()
    return len(_fails)


def note_failure() -> bool:
    """Count one wrong password. True once per rush, for the one alert about it."""
    global _told_until
    now = time.time()
    with _lock:
        _fails.append(now)
        if _count(now) < RUSH_FAILS:
            return False
        first = now >= _told_until
        _told_until = now + QUIET
        return first


def rush() -> bool:
    with _lock:
        return _count(time.time()) >= RUSH_FAILS


def key(ip: str) -> str:
    """Where this address is counted right now: itself, or its whole network during a rush."""
    return (security_log.network_of(ip) if rush() else "") or visitor(ip)


def held_back(ip: str) -> bool:
    """True when a rush is on and this address is not on a network the owner signed in from before."""
    return rush() and not security_log.known_network(ip)


def reset() -> None:
    global _told_until
    with _lock:
        _fails.clear()
        _told_until = 0.0
