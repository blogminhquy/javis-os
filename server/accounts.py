"""The accounts of an install besides the owner's.

Javis has one account, the owner, kept in the `auth` block of settings.json with its password and its 2FA. This
module holds every OTHER account, in `.accounts.json` next to the settings. An install with no such file has only
the owner, and nothing in it behaves differently.

What Javis itself knows about an account is small on purpose: an id (also the sign-in name), a display name, a
password hash, whether it is active or locked, the name of its own profile picture in the avatar store
(`avatar`, 2026-12-20, set through profile_picture.py), and whether its password is a temporary one it must replace at
its first sign-in (`must_change_password`, 2026-12-20, Javis Business v4). What the account may do is not here: a route asks `access.py`,
which asks the permission provider a plugin installed. With no provider every such account is refused everything.

Rules this module holds:
- The id is a `identity.clean_user_id`: lowercase ASCII, at most 40 characters. It never changes, because sessions,
  API tokens and the rows an account created carry it.
- "owner" and the owner's sign-in name are never ids here. Sign-in tries the owner first, so an owner who later
  takes a name an account has wins, and that account cannot sign in until it is renamed away.
- An account exists only while the owner has a password: with another account around, an install that lets anyone
  on the machine in as the owner would hand them every account's data.
- Locking or removing an account ends its sessions at once and its API tokens stop being accepted
  (`config.session_user`, `config.verify_api_token` ask `usable`), and its running chat turns are stopped
  (`on_closed`). A lock keeps its data, its own Sub Brain included. A removal detaches or deletes everything keyed by
  its id (`_forget_everywhere`), because the id can be taken again; its own Sub Brain stays, private to the owner.
- The file is private to the server user and holds no secret that can be read back, only password hashes. It is
  still a credential file: `secret_guard` keeps engines away from it, and git and the Docker image leave it out.
- A file that is there but cannot be read is not "no accounts". Nobody in it can sign in, sign-in stays required,
  and nothing is written over it: the records still in it are the owner's to recover.
- A temporary password (`set_temporary_password`, or `set_password(..., must_change=True)`) is one somebody else
  chose, so somebody else knows it. While the flag is set the account's requests are held to setting its own password
  (main._auth_guard); `change_own_password` clears it. An invite link (invites.py) is the other way in: the account has
  no password until the person sets one through the link, and nobody else ever sees it.
- A test account (`create(..., test=True)`, 2026-12-31) is nobody: it has a name and whatever rights the permission
  provider gives it, and no way in. It never gets a password, a temporary one or an invite link, so it is only ever
  used through a view (account_view.py). The mark is set when it is made and cannot be taken off.
"""
import json
import os
import secrets
import sys
import threading
import time

import config as cfgmod
import identity
import kept
import user_prefs
from private_files import staged_bytes

ACTIVE, LOCKED = "active", "locked"
STATUSES = (ACTIVE, LOCKED)
MIN_PASSWORD = 8
_NAME_MAX = 60
# Ids are sign-in names and can be taken again after a removal. What a removed account leaves behind (its chats, jobs,
# links) moves to an id with this prefix and a random tail, which `create` never accepts, so a later account with
# the same name inherits nothing and those rows never read as the owner's either (2026-12-17).
REMOVED_PREFIX = "removed-"
# The ids that hold the test chats of a view (account_view.lane_of, 2026-12-31): never an account either.
VIEW_PREFIX = "viewing-"

_lock = threading.RLock()
# Called with the account id after it is locked or removed (`on_closed`): main.py stops that account's running turns.
_CLOSED_LISTENERS: list = []


class AccountError(ValueError):
    """`code` says what was refused; the caller words it for the screen. One of: bad_id, taken, unknown,
    owner_has_no_password, weak_password, test_account (a test account never gets a way to sign in), bad_status, bad_avatar, unreadable (the store file is there but cannot be read, so
    nothing is written over it), wrong_password (change_own_password: the current password is not right),
    same_password (the new password is the temporary one again)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def path():
    return cfgmod.STATE_DIR / ".accounts.json"


def _looks_like_store(p) -> bool:
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and isinstance(data.get("accounts"), list)


def _adopt_first_name() -> bool:
    """0.731.4 and 0.731.5 kept the store as `accounts.json`, a name too common to guard by name (the Zalo CLI has
    a file called that). Move such a file to the guarded name once. With both files there (a downgrade and an
    upgrade back), the newer one is the store and the other is removed, so no copy of the hashes stays behind
    under the unguarded name. False when a store-shaped old file is still there afterwards: the store is then
    read as unreadable, closed, rather than as empty."""
    old = cfgmod.STATE_DIR / "accounts.json"
    try:
        if not old.is_file() or not _looks_like_store(old):
            return True
        if path().exists() and path().stat().st_mtime >= old.stat().st_mtime:
            old.unlink()
        else:
            os.replace(old, path())
        return True
    except OSError as e:
        print(f"[accounts] cannot move {old.name} to {path().name}: {e}", file=sys.stderr)
        return not old.is_file()


def _load() -> tuple:
    """(records, readable). records is {user id: record}. A missing file is ({}, True): the install has only the
    owner. A file that is there but unreadable or malformed is ({}, False): no account is invented and none of them
    can sign in, but the install is not treated as having none (`exist`, and every write)."""
    if not _adopt_first_name():
        return {}, False
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, True
    except (OSError, ValueError) as e:
        print(f"[accounts] cannot read {path().name}: {e}", file=sys.stderr)
        return {}, False
    if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
        print(f"[accounts] {path().name} is not an account store", file=sys.stderr)
        return {}, False
    out = {}
    for rec in data["accounts"]:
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
            "default_language": "en" if rec.get("default_language") == "en" else "",
            "password_changed": float(rec.get("password_changed") or 0),
            # Only a name of the form the avatar store gives (profile_picture.py); anything else in the file reads as
            # no picture, and the file is checked again before it is served.
            "avatar": _avatar_name(rec.get("avatar")),
            # A temporary password somebody else chose (2026-12-20). Only meaningful with a password; anything but
            # exactly true reads as not set.
            "must_change_password": rec.get("must_change_password") is True and bool(rec.get("password_hash")),
        }
        if rec.get("test") is True:
            # Nobody signs in as a test account, whatever else the file says about it.
            out[user_id].update(test=True, password_hash="", salt="", must_change_password=False)
    return out, True


def _avatar_name(value) -> str:
    import avatar_upload
    return value if isinstance(value, str) and avatar_upload.well_formed(value) else ""


_STORE = kept.Value(lambda: _load(), key=lambda: str(path()), name=".accounts.json")


def _all() -> dict:
    return (_STORE.get() or ({}, True))[0]


def _readable() -> bool:
    return bool((_STORE.get() or ({}, True))[1])


def _read_to_change() -> dict:
    """The records straight from the file, for a write that builds on them. Refused when the file cannot be read:
    writing then would replace whatever is still in it with one record."""
    records, readable = _load()
    if not readable:
        raise AccountError("unreadable")
    return dict(records)


def forget() -> None:
    """Read the file again on the next call (after a write, and for tests that swap the state folder)."""
    _STORE.drop()


def _write(records: dict) -> None:
    """Staged next to the file and moved over it, so a full disk or a stop in the middle leaves the old file whole."""
    body = {"accounts": [records[k] for k in sorted(records)]}
    target = path()
    with staged_bytes(target, json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8"), sync=True) as tmp:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass    # a volume without POSIX permissions
        os.replace(tmp, target)
    forget()


def _public(rec: dict) -> dict:
    return {"id": rec["id"], "name": rec["name"], "status": rec["status"], "created": rec["created"],
            "has_password": bool(rec["password_hash"]), "avatar": rec.get("avatar") or "",
            "must_change_password": bool(rec.get("must_change_password")), **({"test": True} if rec.get("test") else {})}


def listed() -> list:
    """Every account besides the owner's, without its password hash."""
    return [_public(r) for _, r in sorted(_all().items())]


def get(user_id):
    rec = _all().get(identity.clean_user_id(user_id))
    return _public(rec) if rec else None


def default_language(user_id):
    """Unmarked accounts keep their existing browser fallback on upgrade."""
    return _all().get(identity.clean_user_id(user_id), {}).get("default_language", "")


def count() -> int:
    return len(_all())


def readable() -> bool:
    """False when the store file is there but cannot be read (nothing about its accounts is known then)."""
    return _readable()


def exist() -> bool:
    """True when the install has an account besides the owner's. Sign-in is then always required
    (`config.require_login`). A store that is there but cannot be read counts as having one."""
    return bool(_all()) or not _readable()


def must_change_password(user_id) -> bool:
    """True while this account signs in with a temporary password somebody else chose: until it sets its own, its
    requests are held to doing that (main._auth_guard). Never true for the owner."""
    rec = _all().get(identity.clean_user_id(user_id))
    return bool(rec and rec.get("must_change_password"))


def is_test(user_id) -> bool:
    """Is this a test account: nobody's, with no way to sign in (see the module)."""
    return bool((_all().get(identity.clean_user_id(user_id)) or {}).get("test"))


def since(user_id) -> float:
    """When this account record was made (`created`), 0 when there is none. An invite link is bound to it, so a link
    made for an id that was removed and given out again does not open the new account (invites.py)."""
    rec = _all().get(identity.clean_user_id(user_id))
    return float(rec["created"]) if rec else 0.0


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


def create(user_id, name="", password="", must_change=False, test=False) -> dict:
    """Add an account. With no password it exists but cannot sign in until `set_password` (or an invite link,
    invites.py). `must_change`: the password given is a temporary one, to be replaced at the first sign-in. `test`: a
    test account, which nobody ever signs in as; it takes no password."""
    if test and str(password or ""):
        raise AccountError("test_account")
    with _lock:
        clean = identity.clean_user_id(user_id)
        if (not clean or clean == identity.OWNER_ID or clean != str(user_id or "").strip().lower()
                or clean.startswith((REMOVED_PREFIX, VIEW_PREFIX))):
            raise AccountError("bad_id")
        if not cfgmod.auth_enabled():
            raise AccountError("owner_has_no_password")
        records = _read_to_change()
        if clean in records or clean == _owner_name():
            raise AccountError("taken")
        rec = {"id": clean, "name": str(name or "").strip()[:_NAME_MAX] or clean, "status": ACTIVE,
               "password_hash": "", "salt": "", "created": time.time(), "password_changed": 0.0,
               "default_language": "en", "avatar": ""}
        if str(password or ""):
            rec["password_hash"], rec["salt"] = cfgmod.hash_password(_checked_password(password))
            rec["password_changed"] = rec["created"]
            rec["must_change_password"] = bool(must_change)
        if test:
            rec["test"] = True
        records[clean] = rec
        _write(records)
    # Leftovers of an account of the same name removed before 0.756 (or by hand): the new one starts with nothing.
    # Outside the lock, after the record is written. This also closes any own Sub Brain key still naming this id
    # (own_sub_brain.release_account, a step of _forget_everywhere), say one a restored backup brought back: it stays
    # private to the owner and the new account never owns it.
    _forget_everywhere(clean)
    return _public(rec)


def _change(user_id, edit) -> dict:
    with _lock:
        records = _read_to_change()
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


def set_avatar(user_id, name) -> dict:
    """Set the account's own profile picture to `name`, a picture already in the people folder of the avatar store
    (avatar_upload.person_save), or clear it with "" / None. A name that folder does not hold is refused
    (AccountError "bad_avatar")."""
    import avatar_upload
    name = str(name or "")
    if name and not avatar_upload.person_ok(name):
        raise AccountError("bad_avatar")
    return _change(user_id, lambda rec: rec.update(avatar=name))


def set_password(user_id, password, must_change=False) -> dict:
    """A new password ends the account's sessions: whoever knew the old one is out. `must_change`: it is a temporary
    password somebody else chose, which the account must replace at its next sign-in; without it the flag is cleared."""
    password = _checked_password(password)

    def edit(rec):
        if rec.get("test"):
            raise AccountError("test_account")
        rec["password_hash"], rec["salt"] = cfgmod.hash_password(password)
        rec["password_changed"] = time.time()
        rec["must_change_password"] = bool(must_change)

    out = _change(user_id, edit)
    cfgmod.drop_user_sessions(out["id"])
    return out


def set_temporary_password(user_id, password) -> dict:
    """A one-time password somebody else chose (2026-12-20). The account signs in with it once and is then held to
    setting its own (`change_own_password`); its sessions end now."""
    return set_password(user_id, password, must_change=True)


def _password_matches(rec, password) -> bool:
    """The stored password check of `sign_in`: always two runs, exact and cleaned, whatever the outcome."""
    known = bool(rec and rec["password_hash"] and cfgmod.clean_password(password))
    salt, stored = (rec["salt"], rec["password_hash"]) if known else (_DECOY_SALT, "")
    ok = False
    for cand in (str(password or "x"), cfgmod.clean_password(password) or "x"):
        h, _ = cfgmod.hash_password(cand, salt)
        ok = (known and secrets.compare_digest(h, stored)) or ok
    return known and ok


def change_own_password(user_id, current, password) -> dict:
    """The account sets its own password (2026-12-20): `current` must be its password now (the temporary one, for a
    first sign-in), `password` passes the same length rule as every password, and a temporary password may not be
    kept as one's own. Clears `must_change_password` and ends EVERY session of the account: the caller gives the device
    that asked a fresh one. AccountError: unknown, wrong_password, weak_password, same_password."""
    new = _checked_password(password)
    with _lock:
        rec = _all().get(identity.clean_user_id(user_id))
        if not rec or not _password_matches(rec, current):
            raise AccountError("wrong_password" if rec else "unknown")
        if rec.get("must_change_password") and new == cfgmod.clean_password(current):
            raise AccountError("same_password")

        def edit(r):
            r["password_hash"], r["salt"] = cfgmod.hash_password(new)
            r["password_changed"] = time.time()
            r["must_change_password"] = False

        out = _change(rec["id"], edit)
    cfgmod.drop_user_sessions(out["id"])
    return out


def clear_password(user_id) -> dict:
    """Take the account's password away (a reset by invite link, invites.py): it cannot sign in until the person sets
    a new one through the link. Its sessions end now."""
    def edit(rec):
        rec["password_hash"], rec["salt"] = "", ""
        rec["password_changed"] = time.time()
        rec["must_change_password"] = False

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
        _closed(out["id"])
    return out


def on_closed(fn) -> None:
    """Call `fn(user_id)` whenever an account is locked or removed, from whatever thread did it. Never twice."""
    if fn not in _CLOSED_LISTENERS:
        _CLOSED_LISTENERS.append(fn)


def _closed(user_id) -> None:
    for fn in list(_CLOSED_LISTENERS):
        try:
            fn(user_id)
        except Exception as e:  # noqa: BLE001 - a listener never undoes the lock
            print(f"[accounts] closed listener for {user_id}: {type(e).__name__}: {e}", file=sys.stderr)


def _forget_everywhere(clean, since=0.0) -> None:
    """Everything else keyed by a removed account's id (2026-12-17). Ids are sign-in names and can be reused, so
    without this a new account with the same name would inherit the old one's teams, chats, jobs, links, bell, uploads
    and the record of its engine grants. Its team rows turn "removed"; its chats, jobs and links move to a
    `REMOVED_PREFIX` id (history kept, owned by nobody); its bell items, uploads, task lists and grant record are deleted; its own
    Sub Brains are closed: they stay, private to the owner, until the owner hands them out
    (own_sub_brain.release_account, 2026-12-20). Each step stands alone: one store
    that fails never stops the others."""
    gone = REMOVED_PREFIX + secrets.token_hex(6)
    state = cfgmod.STATE_DIR

    def team_rows():
        import team_store
        path = state / "team.sqlite3"
        if path.is_file():
            team_store.TeamStore(path).remove_person_everywhere(clean)

    def chats():
        import sessions
        sessions.get_store().detach_user(clean, gone)

    def test_chats():
        # What was tried out in a view of this account, or by it (account_view.py): nobody can open those again.
        import account_view
        import sessions
        account_view.drop_lanes(clean, since, sessions.get_store())

    def jobs():
        import task_store
        path = state / "kanban.sqlite3"
        if path.is_file():
            st = task_store.TaskStore(path)
            try:
                st.detach_user(clean, gone)
            finally:
                st.close()

    def links():
        import share_store
        share_store.detach_user(clean, gone)

    def bell():
        import inbox
        inbox.forget_user(clean)

    def uploads():
        import shutil
        import staging_area
        own = staging_area.area(state / ".staging", clean)
        if own is not None and own.is_dir():
            shutil.rmtree(own, ignore_errors=True)

    def grants():
        import engine_grants
        engine_grants.forget(clean)

    def sub_brains():
        # Its own Sub Brains stay on disk, private to the owner until the owner hands them out (2026-12-20,
        # own_sub_brain.py).
        import own_sub_brain
        own_sub_brain.release_account(clean)

    def invite_links():
        # Links made for the id before (2026-12-20). They are bound to the old record's `created` too, so this only
        # tidies the store.
        import invites
        invites.revoke(clean, why="account removed")

    def own_tasks():
        import member_tasks
        member_tasks.forget(clean, state)

    for step in (team_rows, chats, test_chats, jobs, links, bell, uploads, grants, sub_brains, invite_links, own_tasks):
        try:
            step()
        except Exception as e:  # noqa: BLE001 - the account is gone either way
            print(f"[accounts] {step.__name__} of {clean}: {type(e).__name__}: {e}", file=sys.stderr)


def remove(user_id) -> bool:
    """Take the account away, with its sessions and API tokens, and everything else keyed by its id
    (`_forget_everywhere`): a later account given the same id starts with nothing of this one's."""
    with _lock:
        records = _read_to_change()
        clean = identity.clean_user_id(user_id)
        if clean not in records:
            return False
        picture, made = records[clean].get("avatar") or "", records[clean].get("created") or 0.0
        del records[clean]
        _write(records)
    cfgmod.drop_user_sessions(clean)
    cfgmod.revoke_user_tokens(clean)
    try:
        user_prefs.forget(clean)   # a later account given the same id starts with no choices
    except Exception as e:  # noqa: BLE001 - the account is gone either way
        print(f"[accounts] prefs of {clean}: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        import channel_links
        channel_links.forget_account(clean)   # D6: its linked Telegram and Zalo chats stop speaking for anyone
    except Exception as e:  # noqa: BLE001
        print(f"[accounts] channel links of {clean}: {type(e).__name__}: {e}", file=sys.stderr)
    _closed(clean)
    _forget_everywhere(clean, made)
    if picture:
        try:
            import profile_picture
            profile_picture.drop_if_unused(picture)   # its own profile picture, unless someone else uses the same one
        except Exception as e:  # noqa: BLE001
            print(f"[accounts] picture of {clean}: {type(e).__name__}: {e}", file=sys.stderr)
    return True


# Hashed against when the name matches no account, so an unknown name costs the same time as a wrong password and
# the sign-in form does not tell which names exist.
_DECOY_SALT = secrets.token_hex(16)


def sign_in(name, password) -> str:
    """The id of the active account this name and password open, else "". Names are not secrets: case and
    surrounding spaces are ignored, as for the owner. Whether that account must replace a temporary password first is
    `must_change_password` (the sign-in route reports it)."""
    typed = str(name or "").strip().casefold()
    rec = _all().get(identity.clean_user_id(typed)) if typed else None
    # Always two runs, the password as typed and as cleaned, whether or not the name is an account: the time the
    # form takes must not say which names exist.
    ok = _password_matches(rec, password)
    return rec["id"] if ok and rec["status"] == ACTIVE else ""
