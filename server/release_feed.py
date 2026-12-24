"""The one place Javis asks git.javisos.com about new releases (2026-12-21).

Why
---
Before this module every dashboard call reached the network: `/version` downloaded VERSION each time it was asked (a
page left on the update progress screen asked every 1.5 seconds), and when VERSION showed nothing new it downloaded
the whole CHANGELOG.md again once a minute; `/notifications` downloaded ANNOUNCEMENTS.json every two minutes. Nothing
was kept on disk, so every restart started from zero. On 2026-12-21 the Cloudflare Worker behind git.javisos.com ran
out of its 100,000 requests a day: VERSION 24,094, ANNOUNCEMENTS.json 17,900 and CHANGELOG.md 14,371 requests in 14
hours, two machines alone asking for VERSION 13,700 times.

The rule (owner, 2026-12-21)
----------------------------
  - Only VERSION is asked on a schedule: once every six hours plus a random part, so machines do not ask together,
    and once more when Javis starts.
  - CHANGELOG.md, its translations and ANNOUNCEMENTS.json are downloaded only when VERSION names a release whose
    files this machine does not hold yet. A machine already on that release reads the files of its own install.
  - Every request carries If-None-Match with the ETag of the copy on disk, and what comes back is kept on disk
    (`STATE_DIR/release-feed/`), so a restart costs one small conditional request.
  - Nothing else in Javis may fetch these files. Routes read `latest()`, `text()` and `stamp()`, which never touch
    the network. The "Check again" button on the Update page may ask early (see below).

A news item added to ANNOUNCEMENTS.json therefore reaches a machine with the next release, not within minutes.

The "Check again" button (owner, 2026-12-22)
--------------------------------------------
A press asks NOW. Until this date a press within ten minutes of any earlier check (the start-up one, the schedule's,
another press) asked nothing and showed the old answer, so a release published in between could not be seen by
pressing the button meant to look for it. The ten minutes protected the Worker's daily requests; since 2026-12-22 the
release files are answered as static files from Cloudflare's cache, and a press is one small conditional request.

  - `MANUAL_GAP` is now three seconds: only so that a double click, or the same press from two open tabs, is one
    request. The schedule is untouched.
  - `MANUAL_MAX` presses per `MANUAL_WINDOW` is the ceiling: no person reaches it, and a page that one day asks with
    `refresh=1` in a loop (the 2026-12-21 fault was such a loop) stops there, not at one request every three seconds.
  - A manual check adds `?t=<seconds>` to what it asks. Cloudflare keeps a copy of each file at its edge for a while
    after a release (measured 2026-12-22: `cf-cache-status: HIT` on VERSION, no Cache-Control), and that copy would
    answer a press with the release before. A query it has not seen goes to the stored file itself. Scheduled checks
    send no query and keep using the edge copy.
  - That edge copy must not undo a press. When a check without a query is answered with a VERSION OLDER than the one
    kept, it asks once more past the edge before believing it: a copy from before the release is dropped, a release
    that really was withdrawn is still followed.

JAVIS_RELEASE_FEED_URL replaces the address when it is SET, even to "": a stand-in server on 127.0.0.1 in a test, or
"" for "never ask" (tests/python/_paths.py and tests/run.py set it to "" for every test).
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
from pathlib import Path
from typing import Callable, Iterable, Optional

from config import STATE_DIR

BASE = "https://git.javisos.com/javis-os/raw"
ENV_URL = "JAVIS_RELEASE_FEED_URL"   # set (even to "") = used instead of BASE
INTERVAL = 6 * 3600                  # seconds between two scheduled checks
JITTER = 45 * 60                     # a random 0..JITTER is added to every wait
RETRY = 30 * 60                      # after a failed check
MANUAL_GAP = 3                       # the "Check again" button: two presses this close together are one request
MANUAL_MAX = 20                      # and at most this many presses reach the network ...
MANUAL_WINDOW = 10 * 60              # ... in this many seconds
BOOT_GAP = 10 * 60                   # a server that restarts in a loop does not ask on every start
BOOT_DELAY = (5.0, 60.0)             # seconds after start, random, before the start-up check
TIMEOUT = 15
MAX_BYTES = 16 * 1024 * 1024         # CHANGELOG.md is about 1 MB; anything far beyond that is not ours
VERSION_RE = re.compile(r"\d+(?:\.\d+){1,3}")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}")

_STATE: Optional[dict] = None
_BUSY = {"on": False}


def base_url() -> str:
    env = os.environ.get(ENV_URL)
    return (BASE if env is None else env).strip().rstrip("/")


def folder() -> Path:
    return Path(STATE_DIR) / "release-feed"


def _state_path() -> Path:
    return folder() / "state.json"


def _load() -> dict:
    global _STATE
    if _STATE is None:
        try:
            d = json.loads(_state_path().read_text(encoding="utf-8"))
            _STATE = d if isinstance(d, dict) else {}
        except Exception:  # noqa: BLE001 - no file yet, or a damaged one: start empty
            _STATE = {}
        if not isinstance(_STATE.get("files"), dict):
            _STATE["files"] = {}
        if _STATE.get("base") != base_url():
            # Another address (a self-hosted mirror, a test server): its ETags and files are not this one's.
            _STATE = {"base": base_url(), "files": {}}
    return _STATE


def _write(path: Path, data: bytes) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return True
    except OSError as e:
        print(f"[release feed] cannot write {path.name}: {e}", file=sys.stderr)
        return False


def _save() -> None:
    _write(_state_path(), json.dumps(_load(), ensure_ascii=False).encode("utf-8"))


def forget() -> None:
    """Drop the copy held in memory (tests, and a state folder that moved)."""
    global _STATE
    _STATE = None
    _BUSY["on"] = False


def latest() -> str:
    """The release VERSION named at the last successful check, "" when none was ever read. No network."""
    v = str(_load().get("version") or "")
    return v if VERSION_RE.fullmatch(v) else ""


def error() -> str:
    """Why the last check failed, "" when it went through (or none ran yet)."""
    return str(_load().get("error") or "")


def checked_at() -> float:
    try:
        return float(_load().get("checked_at") or 0)
    except (TypeError, ValueError):
        return 0.0


def _file(name: str) -> Optional[Path]:
    return folder() / name if NAME_RE.fullmatch(name or "") and name != "state.json" else None


def stamp(name: str):
    """(mtime, size) of the kept copy of a release file, None when there is none. For parse caches. No network."""
    p = _file(name)
    try:
        st = p.stat() if p else None
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size) if st else None


def text(name: str) -> Optional[str]:
    """The kept copy of a release file, None when it was never downloaded. No network."""
    p = _file(name)
    try:
        return p.read_text(encoding="utf-8") if p else None
    except (OSError, UnicodeDecodeError):
        return None


def _wait(base: float) -> float:
    return base + random.uniform(0, JITTER if base >= INTERVAL else base / 3)


def due(reason: str, now: Optional[float] = None) -> bool:
    """May a check for `reason` ("timer", "boot" or "manual") reach the network now?"""
    if not base_url() or _BUSY["on"]:
        return False
    now = time.time() if now is None else now
    st = _load()
    last = checked_at()
    if last > now:            # the clock went back: do not wait for a time that is far away now
        last = 0.0
    if reason == "manual":
        return now - last >= MANUAL_GAP and len(_presses(st, now)) < MANUAL_MAX
    if reason == "boot":
        return now - last >= BOOT_GAP
    try:
        next_at = float(st.get("next_at") or 0)
    except (TypeError, ValueError):
        next_at = 0.0
    return now >= next_at or next_at - now > INTERVAL + JITTER


def _presses(st: dict, now: float) -> list:
    """The times of the manual checks still inside `MANUAL_WINDOW`."""
    got = st.get("manual_at")
    return [t for t in (got if isinstance(got, list) else [])
            if isinstance(t, (int, float)) and 0 <= now - t < MANUAL_WINDOW]


def _number(body: bytes) -> str:
    seen = body.decode("utf-8", "replace").strip()
    if not VERSION_RE.fullmatch(seen):
        raise ValueError("VERSION is not a version number")
    return seen


def _older(a: str, b: str) -> bool:
    return [int(x) for x in a.split(".")] < [int(x) for x in b.split(".")]


async def _get(client, name: str, etag: str, fresh: str = ""):
    """(status, body bytes, etag). 304 means the kept copy is still right. `fresh`: a value the edge cache has not
    seen, sent as a query so the stored file answers and not a copy kept from before a release."""
    headers = {"User-Agent": "Javis-OS release check"}
    if etag:
        headers["If-None-Match"] = etag
    r = await client.get(f"{base_url()}/{name}" + (f"?t={fresh}" if fresh else ""), headers=headers)
    body = r.content if r.status_code == 200 else b""
    if len(body) > MAX_BYTES:
        raise ValueError(f"{name} is {len(body)} bytes")
    return r.status_code, body, str(r.headers.get("etag") or "")


async def check(reason: str, installed: str = "", names: Iterable[str] = ()) -> bool:
    """Ask for VERSION when `reason` allows it now, and download the release files only when VERSION names a release
    whose files are not here. True when the check ran and everything it needed came back. Never raises."""
    now = time.time()
    if not due(reason, now):
        return False
    _BUSY["on"] = True
    st = _load()
    ok = False
    fresh = str(int(now)) if reason == "manual" else ""
    if fresh:
        st["manual_at"] = _presses(st, now) + [now]
    try:
        import httpx
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
            have = latest()
            code, body, etag = await _get(client, "VERSION", str(st.get("version_etag") or "") if have else "", fresh)
            seen = _number(body) if code == 200 else ""
            if seen and have and not fresh and _older(seen, have):
                # An edge copy from before the release kept here, or a release that was withdrawn: the stored file says.
                fresh = str(int(now))
                code, body, etag = await _get(client, "VERSION", str(st.get("version_etag") or ""), fresh)
                seen = _number(body) if code == 200 else ""
            if code == 200:
                st["version"], st["version_etag"] = seen, etag
            elif code != 304 or not have:
                raise ValueError(f"VERSION: HTTP {code}")
            ok = True
            st["error"] = ""
            want = latest()
            if st.get("files_for") != want:
                if want == (installed or "").strip():
                    st["files_for"] = want      # the install itself holds this release's files
                elif await _download(client, st, names, fresh):
                    st["files_for"] = want
                else:
                    ok = False                  # VERSION is known; the files are tried again after RETRY
                    st["error"] = st.get("error") or "release files not downloaded"
    except Exception as e:  # noqa: BLE001 - a release check must never break the server
        st["error"] = f"{type(e).__name__}: {e}"[:200]
        ok = False
    finally:
        st["base"] = base_url()
        st["checked_at"] = now
        if ok:
            st["ok_at"] = now
        st["next_at"] = now + _wait(INTERVAL if ok else RETRY)
        _save()
        _BUSY["on"] = False
    return ok


async def _download(client, st: dict, names: Iterable[str], fresh: str = "") -> bool:
    """Every release file, each with its own ETag. A file the release does not have (404) is not a failure."""
    good = True
    for name in names:
        p = _file(name)
        if p is None:
            continue
        ent = st["files"].get(name) if isinstance(st["files"].get(name), dict) else {}
        try:
            code, body, etag = await _get(client, name, str(ent.get("etag") or "") if p.is_file() else "", fresh)
        except Exception as e:  # noqa: BLE001
            st["error"] = f"{name}: {type(e).__name__}"[:200]
            good = False
            continue
        if code == 200:
            if _write(p, body):
                st["files"][name] = {"etag": etag}
            else:
                good = False
        elif code not in (304, 404):
            st["error"] = f"{name}: HTTP {code}"
            good = False
    return good


async def run_forever(installed: Callable[[], str], names: Callable[[], Iterable[str]]) -> None:
    """The background task main.py starts once: the start-up check, then one check per INTERVAL plus the random part.
    Returns at once when there is no address to ask."""
    import asyncio
    if not base_url():
        return
    await asyncio.sleep(random.uniform(*BOOT_DELAY))
    await check("boot", installed(), names())
    while True:
        try:
            left = float(_load().get("next_at") or 0) - time.time()
        except (TypeError, ValueError):
            left = RETRY
        await asyncio.sleep(min(max(left, 60.0), INTERVAL + JITTER))
        await check("timer", installed(), names())
