"""Daily install count: how many machines run Javis (E5b, decided 2026-12-14).

What is sent, and nothing else (also in PRIVACY.md and docs/dev/install-count.md):

    {"id": "<32 random hex characters>", "version": "0.758.0", "paid": false}

- `id`: random, made with `secrets.token_hex` the first time it is needed. Not derived from the hardware, the user,
  the network or anything else on the machine. Kept in STATE_DIR/install_ping.json (mode 0600 where the system
  allows it), together with the last UTC day it was sent.
- `version`: the app version (the VERSION file).
- `paid`: whether a permission provider plugin is active (access.py has one registered), which is what tells a free
  install from a paid one.

When: at most once per UTC day, when the server starts and when Javis does real work: `poke("activity")` sits right
before each place that binds a turn (the web chat turn pokes from luot_dang_chay.bat_dau) (a chat turn on any channel, a Kanban task, a reminder, a loop, a team step, an
agent pulse, a webhook run or AI triage). Not in turn_context.bind itself: that file is pinned by the native profile evidence
(improvement_claude.PROFILE_SOURCES). It is not tied to the update check, which only runs when someone opens the
dashboard.

On by default. The owner turns it off with the switch at the bottom of the Settings page (settings key
`install_ping`). Off means nothing is sent at all, not even an "off" signal, and no file is written.

Sending runs on a daemon thread with a short timeout, so it never blocks a turn or the start, and it never raises.
The request goes through the machine's proxy settings (HTTPS_PROXY / NO_PROXY, as urllib reads them), carries no
cookie and no authorization header, follows no redirect, and its User-Agent is only the app name and version.

The counting server (task CL8, https://api.javisos.com/api/ping) stores no IP address and deletes everything older
than 12 months, keeping only daily totals with no ids. It accepts exactly the three fields above as JSON (at most 256
bytes), answers 204 and rate-limits per address, so the once-a-day rule stays on the client.

JAVIS_INSTALL_PING_URL overrides the address when it is SET, even to "": a self-hosted counter, a local server for
tests, or "" for no address at all (then nothing is sent and no file is written). The test runner sets it to "" for
every test file (tests/run.py, tests/python/_paths.py), so no test ever reaches the real server.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# The counting server (CL8), live since 2026-12-18. See docs/dev/install-count.md for what it keeps.
PING_URL = "https://api.javisos.com/api/ping"
ENV_URL = "JAVIS_INSTALL_PING_URL"   # set (even to "") = used instead of PING_URL

SETTING = "install_ping"          # settings.json key, default True (config._DEFAULT)
STATE_FILE = "install_ping.json"  # {"id": ..., "day": "YYYY-MM-DD"} in STATE_DIR
TIMEOUT_S = 5.0                   # one request, never longer
RETRY_AFTER_S = 3600              # a failed send is tried again on activity an hour later, not on every turn
MAX_FAILS_PER_DAY = 3             # after this many failed sends in one UTC day, wait for the next day
QUIET_S = 600                     # after a pass that sent nothing (off, already sent), wait before looking again
FIELDS = ("id", "version", "paid")

_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_ROOT = Path(__file__).resolve().parent.parent

_lock = threading.Lock()
_send_lock = threading.Lock()
_busy = False
_sent_day = ""         # the UTC day known to be sent, so a turn costs one string compare
_wait_until = 0.0      # no new pass before this time (a failure, or a pass that found nothing to do)
_last_thread = None    # the thread of the last pass (tests join it)
_fails = ("", 0)       # (UTC day, failed sends that day)


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def url() -> str:
    """The counting server's address: the environment override when it is set (even to ""), else PING_URL.
    "" when there is none, or it is not http(s)."""
    raw = os.environ[ENV_URL] if ENV_URL in os.environ else PING_URL
    raw = str(raw or "").strip()
    return raw if raw.lower().startswith(("https://", "http://")) else ""


def enabled(cfg=None) -> bool:
    """The owner's switch (Settings, bottom of the page). Missing key = on. Unreadable settings = off."""
    try:
        if cfg is None:
            import config
            cfg = config.read_settings()
        return cfg.get(SETTING, True) is not False
    except Exception:  # noqa: BLE001 - when in doubt, send nothing
        return False


def app_version() -> str:
    try:
        return (_ROOT / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except Exception:  # noqa: BLE001
        return "0.0.0"


def paid() -> bool:
    """A permission provider plugin is active. Never raises."""
    try:
        import access
        return bool(access.provider_active())
    except Exception:  # noqa: BLE001
        return False


def _state_path() -> Path:
    import config
    return Path(config.STATE_DIR) / STATE_FILE


def _load_state() -> dict:
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 - missing or broken: start over
        return {}


def _save_state(state: dict) -> None:
    """Write the state file atomically, readable by this user only."""
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"id": state.get("id", ""), "day": state.get("day", "")}, fh)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def install_id(state: dict | None = None) -> str:
    """The random id of this install, made and saved the first time it is needed."""
    st = _load_state() if state is None else state
    iid = str(st.get("id") or "")
    if not _ID_RE.match(iid):
        iid = secrets.token_hex(16)
        st["id"] = iid
        _save_state(st)
    return iid


def payload(iid: str) -> dict:
    """Exactly the documented fields (FIELDS)."""
    return {"id": iid, "version": app_version(), "paid": paid()}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D401 - urllib hook
        return None


def _post(target: str, body: bytes) -> int:
    """POST the JSON body; the HTTP status. The default opener reads the proxy from the environment and keeps no
    cookies; redirects are refused."""
    req = urllib.request.Request(target, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "User-Agent": f"JavisOS/{app_version()}",
    })
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(req, timeout=TIMEOUT_S) as r:  # noqa: S310 - fixed URL from the constant or the env override
        return int(getattr(r, "status", 0) or r.getcode() or 0)


def send_now(reason: str = "") -> bool:
    """One pass, on the calling thread: send today's count if it is due. True when sent. Never raises."""
    global _sent_day, _wait_until
    with _send_lock:
        try:
            target = url()
            if not target:
                return False
            if not enabled():
                _wait_until = time.time() + QUIET_S
                return False
            today = _today()
            state = _load_state()
            if state.get("day") == today:
                _sent_day = today
                return False
            iid = install_id(state)
            status = _post(target, json.dumps(payload(iid)).encode("utf-8"))
            if 200 <= status < 300:
                state["day"] = today
                _save_state(state)
                _sent_day = today
                return True
            _after_failure(status)
            return False
        except Exception as e:  # noqa: BLE001 - a count is never worth an error
            _after_failure(getattr(e, "code", 0) if isinstance(e, urllib.error.HTTPError) else 0)
            print(f"[install count] not sent ({reason or 'activity'}): {type(e).__name__}", file=sys.stderr)
            return False


def _seconds_to_next_day() -> float:
    now = time.time()
    return 86400 - (now % 86400) + 1


def _after_failure(status: int) -> None:
    """A send failed. Try again an hour later; but when the server refused the message (4xx) or the day already
    saw MAX_FAILS_PER_DAY failures, wait for the next UTC day instead of retrying all day."""
    global _wait_until, _fails
    today = _today()
    day, n = _fails
    n = n + 1 if day == today else 1
    _fails = (today, n)
    if 400 <= int(status or 0) < 500 or n >= MAX_FAILS_PER_DAY:
        _wait_until = time.time() + max(_seconds_to_next_day(), RETRY_AFTER_S)
    else:
        _wait_until = time.time() + RETRY_AFTER_S


def _run(reason: str) -> None:
    global _busy
    try:
        send_now(reason)
    finally:
        with _lock:
            _busy = False


def poke(reason: str = "") -> bool:
    """Real activity happened (the server started, a turn began): send today's count in the background if it is due.

    Costs a string compare once today's count is sent, so it is safe on every turn. True when a pass was started.
    Never raises, never blocks."""
    global _busy, _last_thread
    try:
        if _sent_day == _today() or time.time() < _wait_until or not url():
            return False
        with _lock:
            if _busy:
                return False
            _busy = True
        t = threading.Thread(target=_run, args=(reason,), name="javis-install-count", daemon=True)
        _last_thread = t
        t.start()
        return True
    except Exception:  # noqa: BLE001
        with _lock:
            _busy = False
        return False


def forget() -> None:
    """Drop what this process remembers (the switch changed, or a test starts over). The state file stays."""
    global _sent_day, _wait_until, _fails
    _sent_day, _wait_until, _fails = "", 0.0, ("", 0)
