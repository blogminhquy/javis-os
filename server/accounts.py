"""The accounts of an install besides the owner's.

Javis has one account, the owner, kept in the `auth` block of settings.json with its password and its 2FA. This
module holds every OTHER account, in `accounts.json` next to the settings. An install with no such file has only
the owner, and nothing in it behaves differently.

What Javis itself knows about an account is small on purpose: an id (also the sign-in name), a display name, a
password hash, and whether it is active or locked. What the account may do is not here: a route asks `access.py`,
which asks the permission provider a plugin installed. With no provider every such account is refused everything.

Rules this module holds:
- The id is a `identity.clean_user_id`: lowercase ASCII, at most 40 characters. It never changes, because sessions,
  API tokens and the rows an account created carry it.
- "owner" and the owner's sign-in name are never ids here. Sign-in tries the owner first, so an owner who later
  takes a name an account has wins, and that account cannot sign in until it is renamed away.
- An account exists only while the owner has a password: with another account around, an install that lets anyone
  on the machine in as the owner would hand them every account's data.
- Locking or removing an account ends its sessions at once and its API tokens stop being accepted
  (`config.session_user`, `config.verify_api_token` ask `usable`). Its data stays.
- The file is private to the server user and holds no secret that can be read back, only password hashes.
"""
import json
import secrets
import sys
import threading
import time

import config as cfgmod
import identity
import kept
from private_files import write_private_text

ACTIVE, LOCKED = "active", "locked"
STATUSES = (ACTIVE, LOCKED)
MIN_PASSWORD = 8
_NAME_MAX = 60

_lock = threading.RLock()


class AccountError(ValueError):
    """`code` says what was refused; the caller words it for the screen. One of: bad_id, taken, unknown,
    owner_has_no_password, weak_password, bad_status."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def path():
    return cfgmod.STATE_DIR / "accounts.json"


def _read() -> dict:
    """{user id: record} from the file. Missing, unreadable or malformed gives {}: no account is invented, and an
    account whose record cannot be read cannot sign in."""
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        print(f"[accounts] cannot read {path().name}: {e}", file=sys.stderr)
        return {}
    out = {}
    for rec in (data.get("accounts") if isinstance(data, dict) else None) or []:
        if not isinstance(rec, dict):
            continue
        user_id = identity.clean_user_id(rec.get("id"))
        if not user_id or user_id == identity.OWNER_ID or user_id in out:
            continue
        out[user_id] = {
            "id": user_id,
            "name": str(rec.get("name") or "")[:_NAME_MAX],
            "status": rec.get("status") if rec.get("status") in STATUSES else LOCKED,
            "password_hash": str(rec.get("password_hash") or ""),
            "salt": str(rec.get("salt") or ""),
            "created": float(rec.get("created") or 0),
            "password_changed": float(rec.get("password_changed") or 0),
        }
    return out


_STORE = kept.Value(lambda: _read(), key=lambda: str(path()), name="accounts.json")


def _all() -> dict:
    return _STORE.get() or {}


def forget() -> None:
    """Read the file again on the next call (after a write, and for tests that swap the state folder)."""
    _STORE.drop()


def _write(records: dict) -> None:
    body = {"accounts": [records[k] for k in sorted(records)]}
    write_private_text(path(), json.dumps(body, ensure_ascii=False, indent=1))
    forget()


def _public(rec: dict) -> dict:
    return {"id": rec["id"], "name": rec["name"], "status": rec["status"], "created": rec["created"],
            "has_password": bool(rec["password_hash"])}


def listed() -> list:
    """Every account besides the owner's, without its password hash."""
    return [_public(r) for _, r in sorted(_all().items())]


def get(user_id):
    rec = _all().get(identity.clean_user_id(user_id))
    return _public(rec) if rec else None


def count() -> int:
    return len(_all())


def exist() -> bool:
    """True when the install has an account besides the owner's. Sign-in is then always required
    (`config.require_login`)."""
    return bool(_all())


def usable(user_id) -> bool:
    """May this account act right now. The owner always; another account only while it exists and is active."""
    user_id = identity.clean_user_id(user_id)
    if user_id == identity.OWNER_ID:
        return True
    rec = _all().get(user_id)
    return bool(rec) and rec["status"] == ACTIVE


def _owner_name() -> str:
    return str((cfgmod.read_settings().get("auth") or {}).get("username") or "").strip().casefold()


def _checked_password(password) -> str:
    password = cfgmod.clean_password(password)
    if len(password) < MIN_PASSWORD:
        raise AccountError("weak_password")
    return password


def create(user_id, name="", password="") -> dict:
    """Add an account. With no password it exists but cannot sign in until `set_password`."""
    with _lock:
        clean = identity.clean_user_id(user_id)
        if not clean or clean == identity.OWNER_ID or clean != str(user_id or "").strip().lower():
            raise AccountError("bad_id")
        if not cfgmod.auth_enabled():
            raise AccountError("owner_has_no_password")
        records = dict(_read())
        if clean in records or clean == _owner_name():
            raise AccountError("taken")
        rec = {"id": clean, "name": str(name or "").strip()[:_NAME_MAX] or clean, "status": ACTIVE,
               "password_hash": "", "salt": "", "created": time.time(), "password_changed": 0.0}
        if str(password or ""):
            rec["password_hash"], rec["salt"] = cfgmod.hash_password(_checked_password(password))
            rec["password_changed"] = rec["created"]
        records[clean] = rec
        _write(records)
        return _public(rec)


def _change(user_id, edit) -> dict:
    with _lock:
        records = dict(_read())
        rec = records.get(identity.clean_user_id(user_id))
        if not rec:
            raise AccountError("unknown")
        rec = dict(rec)
        edit(rec)
        records[rec["id"]] = rec
        _write(records)
        return _public(rec)


def rename(user_id, name) -> dict:
    return _change(user_id, lambda rec: rec.update(name=str(name or "").strip()[:_NAME_MAX] or rec["id"]))


def set_password(user_id, password) -> dict:
    """A new password ends the account's sessions: whoever knew the old one is out."""
    password = _checked_password(password)

    def edit(rec):
        rec["password_hash"], rec["salt"] = cfgmod.hash_password(password)
        rec["password_changed"] = time.time()

    out = _change(user_id, edit)
    cfgmod.drop_user_sessions(out["id"])
    return out


def set_status(user_id, status) -> dict:
    """Lock or reopen an account. Locking ends its sessions at once; its API tokens are refused while it is locked
    and work again when it is reopened."""
    if status not in STATUSES:
        raise AccountError("bad_status")
    out = _change(user_id, lambda rec: rec.update(status=status))
    if status == LOCKED:
        cfgmod.drop_user_sessions(out["id"])
    return out


def remove(user_id) -> bool:
    """Take the account away, with its sessions and API tokens. The rows it created stay, still carrying its id."""
    with _lock:
        records = dict(_read())
        clean = identity.clean_user_id(user_id)
        if clean not in records:
            return False
        del records[clean]
        _write(records)
    cfgmod.drop_user_sessions(clean)
    cfgmod.revoke_user_tokens(clean)
    return True


# Hashed against when the name matches no account, so an unknown name costs the same time as a wrong password and
# the sign-in form does not tell which names exist.
_DECOY_SALT = secrets.token_hex(16)


def sign_in(name, password) -> str:
    """The id of the active account this name and password open, else "". Names are not secrets: case and
    surrounding spaces are ignored, as for the owner."""
    typed = str(name or "").strip().casefold()
    rec = _all().get(identity.clean_user_id(typed)) if typed else None
    if not rec or not rec["password_hash"] or not cfgmod.clean_password(password):
        cfgmod.hash_password(str(password or "x"), _DECOY_SALT)
        return ""
    ok = False
    for cand in dict.fromkeys((str(password), cfgmod.clean_password(password))):
        h, _ = cfgmod.hash_password(cand, rec["salt"])
        ok = secrets.compare_digest(h, rec["password_hash"]) or ok
    return rec["id"] if ok and rec["status"] == ACTIVE else ""
