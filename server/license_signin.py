"""Sign in to a paid Store pack with the purchase email and a 6-digit code (2026-12-22), or a gift code (2026-12-31).

The owner types the email they bought with; the Javis cloud mails a 6-digit code; the owner types it; the cloud answers
with a machine token for this install. The core only forwards and stores: it checks the shape of what the owner typed,
calls one fixed host, saves the token exactly where the JB key goes (`packs.tokens["api.javisos.com"]`, encrypted at
rest, see packs_fetch.save_cloud_code) and tells the page what happened in a short `kind`. It decides nothing about
licences or permissions; the paid pack does that with `ctx.cloud_code()`.

- Calls go from this server to `https://api.javisos.com/api/activate/<start|verify|move|handoff>` and nowhere else; the
  browser never talks to that host. No redirects are followed, 10 seconds at most.
- Every call carries this install's id (install_ping.install_id()); start carries the screen language, verify the app
  version.
- `gift` (optional in start and verify): the gift code the owner typed, in its one written form. The cloud checks it
  before it mails anything and redeems it once the email is proved. A success may then carry `gift`: "used", "had" (this
  email used that code before) or "kept" (the email already has a plan, the code was not used).
- The token never goes back to the browser, into a log or into an error. A success answers only
  `{ok, product, paid_until, seats}` (and `gift`).
- The cloud's answers become one `kind` each, which the dashboard turns into one plain sentence (i18n
  `store.signin.err.<kind>`): other_machine (with last_seen, moves_left, move_token), move_limit (next_move_at),
  wrong_code, code_expired, too_many_tries, no_plan, ended, locked, link_expired (a handoff the cloud refused),
  gift_wrong, gift_off, gift_expired, gift_full, gift_used, gift_rate (the gift code itself),
  network (no answer or an answer that is not the contract), throttled (the local limit below or the cloud's 429),
  failed (any other error), plus bad_email, bad_code, bad_gift and bad_token for input refused before any call.
- A local limit per install: START_LIMIT code mails per WINDOW, OTHER_LIMIT tries of verify, move and handoff together.
"""
from __future__ import annotations

import collections
import re
import sys
import time

import httpx

CLOUD_HOST = "api.javisos.com"
BASE_URL = "https://" + CLOUD_HOST + "/api/activate/"
ACTIONS = ("start", "verify", "move", "handoff")
TIMEOUT = 10.0

WINDOW = 15 * 60
START_LIMIT = 5
OTHER_LIMIT = 20

EMAIL_MAX = 254
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@"
    r"(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
_CODE_RE = re.compile(r"^[0-9]{6}$")
# A gift code, JAVIS-XXXX-XXXX-XXXX: 12 symbols that cannot be mixed up (no 0, O, 1, I, L, U), as the cloud makes them.
_GIFT_RE = re.compile(r"^[23456789ABCDEFGHJKMNPQRSTVWXYZ]{12}$")
GIFT_RESULTS = {"used", "had", "kept"}
_NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
TOKEN_RE = re.compile(r"^JM-[A-Za-z0-9_-]{43}$")
_PRODUCT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

# The cloud's error words the page knows a sentence for. Anything else reads "failed" ("link_expired" for a handoff).
CLOUD_KINDS = {"other_machine", "move_limit", "wrong_code", "code_expired", "too_many_tries", "no_plan", "ended",
               "locked", "gift_wrong", "gift_off", "gift_expired", "gift_full", "gift_used", "gift_rate"}

# Tests put an httpx.MockTransport here. None: the normal transport (proxy settings from the environment).
_TRANSPORT = None

_hits: dict = collections.defaultdict(collections.deque)


def normalize_email(raw) -> str:
    """The email in one form (trimmed, lower case), or "" when it does not look like one."""
    s = raw.strip().lower() if isinstance(raw, str) else ""
    return s if len(s) <= EMAIL_MAX and _EMAIL_RE.fullmatch(s) else ""


def normalize_code(raw) -> str:
    """Six ASCII digits (spaces dropped), or "". Only a string: the page always sends one."""
    s = re.sub(r"\s+", "", raw) if isinstance(raw, str) else ""
    return s if _CODE_RE.fullmatch(s) else ""


def normalize_gift(raw) -> str:
    """A gift code in its one written form (case, spaces and dashes do not matter, nor a missing JAVIS), or ""."""
    s = re.sub(r"[\s\-_.]+", "", raw).upper() if isinstance(raw, str) and len(raw) <= 60 else ""
    if len(s) == 17 and s.startswith("JAVIS"):
        s = s[5:]
    return f"JAVIS-{s[:4]}-{s[4:8]}-{s[8:]}" if _GIFT_RE.fullmatch(s) else ""


def normalize_nonce(raw) -> str:
    """A move token or a handoff nonce: base64url, 16 to 128 characters, or ""."""
    s = raw.strip() if isinstance(raw, str) else ""
    return s if _NONCE_RE.fullmatch(s) else ""


def throttle(action: str, now: float | None = None) -> int:
    """0 when `action` may go out now (and counts it), else the seconds until it may."""
    now = time.time() if now is None else now
    bucket = "start" if action == "start" else "other"
    limit = START_LIMIT if bucket == "start" else OTHER_LIMIT
    q = _hits[bucket]
    while q and q[0] <= now - WINDOW:
        q.popleft()
    if len(q) >= limit:
        return max(1, int(q[0] + WINDOW - now) + 1)
    q.append(now)
    return 0


def reset_throttle() -> None:
    _hits.clear()


def _lang() -> str:
    try:
        import localefmt
        return "vi" if localefmt.ngon_ngu_giao_dien() == "vi" else "en"
    except Exception:  # noqa: BLE001
        return "en"


def _install_id() -> str:
    import install_ping
    return install_ping.install_id()


def _version() -> str:
    import install_ping
    return install_ping.app_version()


def _int(v, lo=0, hi=2 ** 40) -> int | None:
    if isinstance(v, bool) or not isinstance(v, int) or v < lo or v > hi:
        return None
    return v


async def _post(action: str, body: dict) -> tuple:
    """(HTTP status, JSON object or None). Status 0: no answer."""
    if action not in ACTIONS:
        raise ValueError(action)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, transport=_TRANSPORT) as client:
            r = await client.post(BASE_URL + action, json=body, headers={"Accept": "application/json"})
    except Exception as e:  # noqa: BLE001 - any transport failure reads "network"
        print(f"[license signin] {action}: {type(e).__name__}", file=sys.stderr)
        return 0, None
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        data = None
    return r.status_code, data if isinstance(data, dict) else None


def _fail(kind: str, **extra) -> dict:
    out = {"ok": False, "kind": kind}
    out.update(extra)
    return out


def _read_answer(action: str, status: int, data) -> dict:
    """The cloud's answer in the shape the page gets. Saves the token on success. Never puts the token in the result."""
    if status == 429:
        return _fail("throttled")
    if not data or status == 0 or status >= 500:
        return _fail("network")
    if data.get("ok") is True:
        if action == "start":
            return {"ok": True}
        token = data.get("token")
        product = data.get("product") if isinstance(data.get("product"), str) else ""
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token) or not _PRODUCT_RE.fullmatch(product):
            return _fail("network")
        import packs_fetch
        packs_fetch.save_cloud_code(token)
        out = {"ok": True, "product": product, "paid_until": _int(data.get("paid_until")) or 0,
               "seats": _int(data.get("seats"), 0, 100000) or 0}
        if data.get("gift") in GIFT_RESULTS:
            out["gift"] = data["gift"]
        return out
    err = data.get("error") if isinstance(data.get("error"), str) else ""
    if err == "other_machine" and action in ("verify", "handoff"):
        move_token = normalize_nonce(data.get("move_token"))
        if not move_token:
            return _fail("network")
        return _fail("other_machine", last_seen=_int(data.get("last_seen")) or 0,
                     moves_left=_int(data.get("moves_left"), 0, 1000) or 0, move_token=move_token)
    if err == "move_limit":
        return _fail("move_limit", next_move_at=_int(data.get("next_move_at")) or 0)
    if err in CLOUD_KINDS:
        return _fail(err)
    if action == "handoff":
        return _fail("link_expired")
    return _fail("failed")


async def call(action: str, fields: dict) -> dict:
    """One sign-in step. `fields` is already checked by the route. The local limit is checked here."""
    wait = throttle(action)
    if wait:
        return _fail("throttled", retry_after=wait)
    body = dict(fields)
    body["install_id"] = _install_id()
    if action == "start":
        body["lang"] = _lang()
    if action == "verify":
        body["version"] = _version()
    status, data = await _post(action, body)
    return _read_answer(action, status, data)
