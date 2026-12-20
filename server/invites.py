"""Invite links: how a person other than the owner sets their own first password (2026-12-20, Javis Business v4).

The owner's plugin (the Javis Business pack, through `ctx.create_invite`) makes an account with no password and asks
here for a link. The person opens it, chooses a password, and is signed in. Nobody else ever knows that password. The
same link, made with `reset=True`, is how a forgotten password is replaced: the old password and every session of the
account end the moment the link is made.

Rules this module holds:
- The raw token is shown once, in the link `create` returns, and never stored: the store keeps its SHA-256 only. The
  token is 32 random bytes, so the hash cannot be turned back into a link.
- One use. Redeeming deletes the link; so does a newer link for the same account (one live link per account).
- Expiry: 7 days by default (`DEFAULT_TTL`), never more than `MAX_TTL`. An expired link is deleted when it is met.
- Bound to the account's id AND its record's `created` time (`accounts.since`): an id that was removed and given out
  again is a different account, and an old link does not open it.
- A link only sets a password on an account that has none at that moment. An account given a password some other
  way meanwhile (a temporary one, an owner's reset) makes the link stale; it is refused and deleted.
- Every refusal looks the same to the person holding the link (`InviteError("invalid")`), so the form tells nothing
  about which accounts or links exist. The reason goes to the security log only (`InviteError.reason`).
- Tokens are compared in constant time against every stored hash, and failures are limited per address by the
  sign-in limiter (main.py) and here across all addresses (`blocked`, `note_failure`).
- The store (`.invites.json` in STATE_DIR) is private to the server user and refused to the engines by name
  (secret_guard.py). A store that cannot be read holds no valid link: redeeming fails closed, and the next write
  starts a new one (a link is cheap to make again; nothing else lives there).
"""
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
from collections import deque

import accounts
import config as cfgmod
import identity
from private_files import staged_bytes

URL_PREFIX = "/invite/"
DEFAULT_TTL = 7 * 86400
MAX_TTL = 30 * 86400
MIN_TTL = 600
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")   # secrets.token_urlsafe(32)

# Failed redeems from every address together. Past GLOBAL_MAX_FAILS within GLOBAL_WINDOW, every redeem is refused for
# GLOBAL_PAUSE: a guesser spread over many addresses gets no further than one, at the cost of a short pause for all.
GLOBAL_MAX_FAILS = 50
GLOBAL_WINDOW = 15 * 60
GLOBAL_PAUSE = 15 * 60

_lock = threading.RLock()
_fails: deque = deque()
_paused_until = 0.0


class InviteError(ValueError):
    """`code` is what the caller may show: invalid (any refused link, never more precise), weak_password, unknown
    (create: no such account), locked (create: the account is locked), has_password (create: the account already has a
    password; ask for `reset=True`), owner_has_no_password. `reason` and `user` are for the security log only."""

    def __init__(self, code: str, reason: str = "", user: str = ""):
        super().__init__(code)
        self.code = code
        self.reason = reason or code
        self.user = user


def path():
    return cfgmod.STATE_DIR / ".invites.json"


def _hash(token: str) -> str:
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def well_formed(token) -> bool:
    return isinstance(token, str) and bool(_TOKEN_RE.match(token))


def _load() -> list:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        print(f"[invites] cannot read {path().name}: {e}", file=sys.stderr)
        return []
    rows = data.get("invites") if isinstance(data, dict) else None
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        uid = identity.clean_user_id(row.get("user_id"))
        digest = str(row.get("hash") or "")
        if not uid or uid == identity.OWNER_ID or not re.fullmatch(r"[0-9a-f]{64}", digest):
            continue
        try:
            out.append({"id": str(row.get("id") or "")[:16], "user_id": uid, "hash": digest,
                        "since": float(row.get("since") or 0), "reset": bool(row.get("reset")),
                        "created": float(row.get("created") or 0), "expires": float(row.get("expires") or 0)})
        except (TypeError, ValueError):
            continue
    return out


def _write(rows: list) -> None:
    body = json.dumps({"invites": rows}, ensure_ascii=False, indent=1).encode("utf-8")
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with staged_bytes(target, body, sync=True) as tmp:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass    # a volume without POSIX permissions
        os.replace(tmp, target)


def _log(event: str, user: str = "", detail: str = "", source: str = "") -> None:
    try:
        import security_log
        security_log.record(event, user=user, detail=detail, source=source)
    except Exception as e:  # noqa: BLE001 - a log line never stops the link
        print(f"[invites] log {event}: {type(e).__name__}: {e}", file=sys.stderr)


def _drop_expired(rows: list, now: float) -> list:
    keep = []
    for row in rows:
        if row["expires"] <= now:
            _log("invite_expired", user=row["user_id"], detail=f"id={row['id']}")
        else:
            keep.append(row)
    return keep


def create(user_id, reset=False, ttl=None, source="") -> dict:
    """A one-time link for an account to set its own password: {"url_path": "/invite/<token>", "expires": epoch
    seconds, "reset": bool}. The token is in `url_path` only; it is never stored or logged.

    Without `reset`, the account must have no password yet. With `reset=True`, its password is taken away and its
    sessions end now (accounts.clear_password). Any earlier link of the account stops working. Raises InviteError:
    unknown, locked, has_password, owner_has_no_password, or accounts.AccountError from the store."""
    uid = identity.clean_user_id(user_id)
    if not cfgmod.auth_enabled():
        raise InviteError("owner_has_no_password", user=uid)
    rec = accounts.get(uid) if uid and uid != identity.OWNER_ID else None
    if not rec:
        raise InviteError("unknown", user=uid)
    if rec["status"] != accounts.ACTIVE:
        raise InviteError("locked", user=uid)
    if rec["has_password"] and not reset:
        raise InviteError("has_password", user=uid)
    try:
        life = int(DEFAULT_TTL if ttl is None else ttl)
    except (TypeError, ValueError):
        life = DEFAULT_TTL
    life = max(MIN_TTL, min(MAX_TTL, life))
    with _lock:
        if reset and rec["has_password"]:
            accounts.clear_password(uid)
        token = secrets.token_urlsafe(32)
        now = time.time()
        row = {"id": secrets.token_hex(6), "user_id": uid, "hash": _hash(token), "since": accounts.since(uid),
               "reset": bool(reset), "created": now, "expires": now + life}
        rows = [r for r in _drop_expired(_load(), now) if r["user_id"] != uid]
        rows.append(row)
        _write(rows)
    _log("invite_created", user=uid, detail=f"id={row['id']} reset={bool(reset)} days={round(life / 86400, 2)}",
         source=source)
    return {"url_path": URL_PREFIX + token, "expires": row["expires"], "reset": bool(reset)}


def revoke(user_id, why: str = "", source: str = "") -> int:
    """Delete every link of this account. Returns how many there were."""
    uid = identity.clean_user_id(user_id)
    if not uid:
        return 0
    with _lock:
        rows = _load()
        keep = [r for r in rows if r["user_id"] != uid]
        gone = len(rows) - len(keep)
        if gone:
            _write(keep)
    if gone:
        _log("invite_revoked", user=uid, detail=f"{gone} link(s)" + (f", {why}" if why else ""), source=source)
    return gone


def pending(user_id):
    """The account's live link, without its token: {"created", "expires", "reset"}, or None."""
    uid = identity.clean_user_id(user_id)
    now = time.time()
    for row in _load():
        if row["user_id"] == uid and row["expires"] > now:
            return {"created": row["created"], "expires": row["expires"], "reset": row["reset"]}
    return None


def blocked() -> bool:
    """True while redeems are paused for everyone after too many failures from all addresses together."""
    return time.time() < _paused_until


def note_failure() -> None:
    """Count one failed redeem against the limit shared by every address."""
    global _paused_until
    now = time.time()
    with _lock:
        _fails.append(now)
        while _fails and _fails[0] < now - GLOBAL_WINDOW:
            _fails.popleft()
        if len(_fails) >= GLOBAL_MAX_FAILS:
            _paused_until = now + GLOBAL_PAUSE
            _fails.clear()
            _log("invite_refused", detail=f"every link paused for {GLOBAL_PAUSE // 60} minutes after "
                                          f"{GLOBAL_MAX_FAILS} failures")


def reset_limits() -> None:
    """Forget the failures counted across addresses (tests)."""
    global _paused_until
    with _lock:
        _fails.clear()
        _paused_until = 0.0


def redeem(token, password) -> str:
    """Set the password the person chose through their link, and use the link up. Returns the account id.

    Raises InviteError("invalid") for every link that does not work (unknown, expired, used, made for an account that
    is gone, was made again, is locked or has a password now), and InviteError("weak_password") for a working link
    with a password too short: that one is not used up, so the person can try a better password."""
    token = str(token or "")
    digest = _hash(token) if well_formed(token) else "0" * 64
    with _lock:
        now = time.time()
        rows = _load()
        hit = None
        # Every stored hash is compared, in constant time, whether or not one matched already.
        for row in rows:
            if secrets.compare_digest(row["hash"], digest) and well_formed(token):
                hit = row
        if hit is None:
            raise InviteError("invalid", reason="unknown link")
        uid = hit["user_id"]
        if hit["expires"] <= now:
            _write([r for r in rows if r is not hit])
            _log("invite_expired", user=uid, detail=f"id={hit['id']} (opened after it ran out)")
            raise InviteError("invalid", reason="expired", user=uid)
        rec = accounts.get(uid)
        stale = ("account gone" if not rec
                 else "account made again" if abs(accounts.since(uid) - hit["since"]) > 1e-6
                 else "account has a password" if rec["has_password"] else "")
        if stale:
            _write([r for r in rows if r is not hit])
            raise InviteError("invalid", reason=stale, user=uid)
        if rec["status"] != accounts.ACTIVE:
            raise InviteError("invalid", reason="account locked", user=uid)
        if len(cfgmod.clean_password(password)) < accounts.MIN_PASSWORD:
            raise InviteError("weak_password", user=uid)
        accounts.set_password(uid, password)
        _write([r for r in _load() if r["user_id"] != uid])
    # The route logs `invite_redeemed` with the address it came from.
    return uid
