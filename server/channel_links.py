"""Which private Telegram or Zalo chat belongs to which account (D6, 2026-12-16).

The owner's own bots answer the chats on the owner's list as the owner. An account other than the owner can link its
own private chat with one of those bots, and from then on what it writes there runs as that account: the same brains,
grants and model as its chat on the dashboard, nothing more. Linking needs both sides to agree:

1. the account, signed in on the dashboard, asks for a code (`issue_code`): six digits, good for ten minutes;
2. it sends that code to the owner's bot from its own private chat (`redeem`): the chat is linked to the account.

Only a private chat can be linked: a group would let everyone in it act as the account. A chat on the owner's list is
never linked (it already speaks as the owner), and that list always wins if the owner adds a linked chat later.

Whether an account may use a channel at all is the provider's answer (`access.channel_allowed`), asked again at every
message, so a switch turned off, a locked account or a removed provider stops the chat at once. This file only says
who a chat is, never what it may do.

Kept in `STATE_DIR/.channel-links.json` (0600). Codes live in memory only: a restart forgets them, which costs one
more tap at worst.
"""
import json
import os
import re
import secrets
import threading
import time

import config as cfgmod
import identity
from private_files import staged_bytes

CHANNELS = ("telegram", "zalo")
CODE_TTL = 10 * 60          # seconds a code stays good
CODE_LEN = 6
TRIES_MAX = 5               # wrong codes one chat may send per window before codes from it are ignored
TRIES_WINDOW = 10 * 60
LINKS_MAX = 2000            # a ceiling on the file, far above any real team

_CODE = re.compile(r"^\s*(\d{6})\s*$")
_lock = threading.Lock()
_codes = {}                 # code -> {"user_id", "expires"}
_tries = {}                 # "channel:chat" -> [timestamps of wrong codes]


class LinkError(ValueError):
    """A link that cannot be made or changed; `args[0]` is a short English reason."""


def path():
    return cfgmod.STATE_DIR / ".channel-links.json"


def _key(channel, chat_id) -> str:
    return f"{channel}:{chat_id}"


def _clean(channel, chat_id):
    channel = str(channel or "").strip().lower()
    chat_id = str(chat_id or "").strip()
    if channel not in CHANNELS or not chat_id or len(chat_id) > 80:
        raise LinkError("unknown channel or chat")
    return channel, chat_id


def _read(strict=False) -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        if strict:
            raise LinkError("the saved links cannot be read, nothing was changed") from e
        return {}
    if not isinstance(data, dict):
        if strict:
            raise LinkError("the saved links cannot be read, nothing was changed")
        return {}
    return data


def _write(data: dict) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
    with staged_bytes(target, body, sync=True) as tmp:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass    # a volume without POSIX permissions
        os.replace(tmp, target)


def _account(user_id) -> str:
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID:
        raise LinkError("not an account")
    return uid


def issue_code(user_id, channel) -> dict:
    """A fresh code for this account on one channel, {"code", "expires_in"}. An earlier code of the same account for
    the same channel stops working. The code only links a chat of that channel: the owner switches channels on one by
    one, so a code asked for Telegram must not link a Zalo chat."""
    uid = _account(user_id)
    channel = str(channel or "").strip().lower()
    if channel not in CHANNELS:
        raise LinkError("unknown channel")
    now = time.time()
    with _lock:
        for c in [c for c, v in _codes.items() if v["expires"] <= now or (v["user_id"], v["channel"]) == (uid, channel)]:
            _codes.pop(c, None)
        if len(_codes) >= 500:
            raise LinkError("too many codes waiting, try again in a few minutes")
        code = "".join(str(secrets.randbelow(10)) for _ in range(CODE_LEN))
        while code in _codes:
            code = "".join(str(secrets.randbelow(10)) for _ in range(CODE_LEN))
        _codes[code] = {"user_id": uid, "channel": channel, "expires": now + CODE_TTL}
    return {"code": code, "expires_in": CODE_TTL}


def looks_like_code(text) -> bool:
    return bool(_CODE.match(str(text or "")))


def redeem(channel, chat_id, text, name="", private=True):
    """The account a code sent from this chat links it to, or None (not a code, wrong, expired, too many tries, a
    group chat, a code asked for another channel). A good code is used up and the chat is linked, replacing any earlier link of the same chat."""
    m = _CODE.match(str(text or ""))
    if not m:
        return None
    channel, chat_id = _clean(channel, chat_id)
    k = _key(channel, chat_id)
    now = time.time()
    with _lock:
        recent = [t for t in _tries.get(k, []) if now - t < TRIES_WINDOW]
        if len(recent) >= TRIES_MAX:
            _tries[k] = recent
            return None
        hit = _codes.get(m.group(1))
        if not private or not hit or hit["expires"] <= now or hit["channel"] != channel:
            recent.append(now)
            _tries[k] = recent
            if len(_tries) > 2000:
                _tries.pop(next(iter(_tries)), None)
            return None
        data = _read(strict=True)
        links = data.setdefault("links", {})
        if k not in links and len(links) >= LINKS_MAX:
            raise LinkError("too many linked chats")
        links[k] = {"user_id": hit["user_id"], "channel": channel, "chat_id": chat_id,
                    "name": str(name or "")[:80], "linked_at": int(now), "session_id": ""}
        _write(data)
        # Used up only once the link is written: a store that cannot be read or written leaves the code to try again.
        _codes.pop(m.group(1), None)
        _tries.pop(k, None)
        return hit["user_id"]


def owner_of(channel, chat_id) -> str:
    """The account a chat is linked to, "" when none."""
    try:
        channel, chat_id = _clean(channel, chat_id)
    except LinkError:
        return ""
    row = (_read().get("links") or {}).get(_key(channel, chat_id)) or {}
    return identity.clean_user_id(row.get("user_id")) if isinstance(row, dict) else ""


def session_of(channel, chat_id) -> str:
    try:
        channel, chat_id = _clean(channel, chat_id)
    except LinkError:
        return ""
    row = (_read().get("links") or {}).get(_key(channel, chat_id)) or {}
    return str(row.get("session_id") or "") if isinstance(row, dict) else ""


def set_session(channel, chat_id, user_id, session_id) -> None:
    """Remember the dashboard chat this channel chat writes into (the link of this account only)."""
    channel, chat_id = _clean(channel, chat_id)
    with _lock:
        data = _read(strict=True)
        row = (data.get("links") or {}).get(_key(channel, chat_id))
        if isinstance(row, dict) and row.get("user_id") == user_id:
            row["session_id"] = str(session_id or "")[:64]
            _write(data)


def links(user_id=None) -> list:
    """Every link, or those of one account: [{"channel", "chat_id", "name", "linked_at", "user_id"}]."""
    rows = [dict(v) for v in (_read().get("links") or {}).values() if isinstance(v, dict)]
    if user_id is not None:
        rows = [r for r in rows if r.get("user_id") == user_id]
    for r in rows:
        r.pop("session_id", None)
    return sorted(rows, key=lambda r: (r.get("user_id") or "", r.get("channel") or "", r.get("chat_id") or ""))


def unlink(channel, chat_id, user_id=None) -> bool:
    """Remove a link; with `user_id`, only that account's own. True when one was removed."""
    channel, chat_id = _clean(channel, chat_id)
    with _lock:
        data = _read(strict=True)
        rows = data.get("links") or {}
        row = rows.get(_key(channel, chat_id))
        if not isinstance(row, dict) or (user_id is not None and row.get("user_id") != user_id):
            return False
        rows.pop(_key(channel, chat_id), None)
        _write(data)
        return True


def forget_account(user_id) -> int:
    """Drop every link and code of an account (it was removed). Returns how many links went."""
    uid = identity.clean_user_id(user_id)
    with _lock:
        for c in [c for c, v in _codes.items() if v["user_id"] == uid]:
            _codes.pop(c, None)
        data = _read(strict=True)
        rows = data.get("links") or {}
        gone = [k for k, v in rows.items() if isinstance(v, dict) and v.get("user_id") == uid]
        for k in gone:
            rows.pop(k, None)
        if gone:
            _write(data)
        return len(gone)
