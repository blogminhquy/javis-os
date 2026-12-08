"""The newest published version of an npm package, for the "a new version is out" line on the Models page (2026-12-08).

Claude Code and Codex both decide the model list Javis shows: a CLI that is a few weeks old does not know the newest
models, and its card then says "0 model" or misses the newest one. The cards used to update blind (a daily run, or a
button press with no idea whether anything newer existed). Asking the npm registry for the `latest` tag lets the card
say "version X is out" and lets the Models page update right away when it opens, instead of waiting a day.

The answer is remembered for a few minutes, so opening the page again and again sends one request, not one each time.
A failed request (offline machine, a proxy) returns "" and the card simply shows no "new version" line.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request

REGISTRY = "https://registry.npmjs.org"
CACHE_S = 10 * 60
FAIL_CACHE_S = 2 * 60
TIMEOUT_S = 6
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")   # a plain release; the `latest` tag never points at a pre-release

_cache: dict = {}
_lock = threading.Lock()


def _fetch(package: str) -> str:
    url = f"{REGISTRY}/{urllib.parse.quote(package, safe='@')}/latest"
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "javis-os"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:   # noqa: S310 - fixed https host, package names are ours
        data = json.loads(r.read().decode("utf-8") or "{}")
    ver = str((data or {}).get("version") or "").strip()
    return ver if _VERSION_RE.match(ver) else ""


def latest(package: str, fresh: bool = False, now: float | None = None) -> str:
    """The `latest` version of `package` on npm, "" when it cannot be read. Never raises."""
    now = time.time() if now is None else now
    with _lock:
        hit = _cache.get(package)
        if hit and not fresh and now - hit["ts"] < (CACHE_S if hit["ver"] else FAIL_CACHE_S):
            return hit["ver"]
    try:
        ver = _fetch(package)
    except Exception:  # noqa: BLE001 - offline, a proxy, a reshaped answer: no "new version" line, nothing breaks
        ver = ""
    with _lock:
        _cache[package] = {"ver": ver, "ts": now}
    return ver


def forget(package: str) -> None:
    """Drop the remembered answer (after an update, the next look asks again)."""
    with _lock:
        _cache.pop(package, None)
