"""The owner looking at a person's chats, read-only, and that person being told (T9, Javis Business v4, 2026-12-20).

Chats and Sub Brains are the person's own: managers and Admins see usage and an action log, not content. Only the
owner may read an account's chats, and every look is on the record twice:

- the security log gets a `viewed_as` line on EVERY read (the account, which chat or the list, the address it came
  from), so the owner's own history shows each look;
- the account's own bell gets a notice in its language, "Chủ máy đã xem cuộc trò chuyện của bạn lúc HH:MM ngày D/M",
  at most one per account per hour (`NOTICE_EVERY_S`), so a long read of many chats does not bury its bell. The hour
  is kept in memory and also as the notice's dedup key (the clock hour), so a restart cannot send a second one inside
  the same clock hour.

Read-only: the routes in routes/view_as.py only list and read. Nothing here sends, edits, marks read or deletes, and
the principal stays the owner's (`identity.Principal.acting_as` is not needed for a direct read).
The owner already opens any brain, an account's own Sub Brain included (own_sub_brain.py: private to the account and
the owner), so browsing its files needs nothing new.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

import identity

NOTICE_EVERY_S = 3600
MESSAGE_KEYS = ("id", "role", "content", "ts")
_LOCK = threading.Lock()
_LAST_NOTICE: dict = {}


def target(user_id) -> Optional[dict]:
    """The account an owner may look at: an existing account that is not the owner, else None. Locked accounts count
    (the owner may still read what they wrote); a removed account is gone from the store and is None."""
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID:
        return None
    try:
        import accounts
        return accounts.get(uid)
    except Exception:  # noqa: BLE001
        return None


def messages(rows) -> list:
    """The messages of a chat as the viewer shows them: what the person wrote and Javis's answers, nothing else (no
    tool calls, reactions, pins, voice data), as the person's own page gets them."""
    return [{k: m.get(k) for k in MESSAGE_KEYS if k in m} for m in rows or [] if m.get("role") in ("user", "assistant")]


def _language(user_id: str) -> str:
    """The account's own language: its saved choice, else the language set when it was made, else the install's. Never
    the language of the request being served: that is the owner's browser, not the person who reads the notice."""
    try:
        import accounts
        import config
        import lang_registry
        import user_prefs
        return (lang_registry.chuan_hoa(user_prefs.get(user_id).get("ui_lang") or "")
                or lang_registry.chuan_hoa(accounts.default_language(user_id) or "")
                or lang_registry.chuan_hoa(config.read_settings().get("ui_lang") or "") or "vi")
    except Exception:  # noqa: BLE001
        return "vi"


def notice_text(user_id: str, when: Optional[float] = None) -> tuple:
    """(title, text) of the notice, in the account's language, with the time in the configured time zone."""
    import lang_registry
    import localefmt
    moment = localefmt.format_ts(when if when is not None else time.time(), "%H:%M %d/%m").split(" ")
    hour, day = (moment + ["", ""])[:2]
    lang = _language(user_id)
    title = lang_registry.chon_ban_dich(lang, {"vi": "Chủ máy đã xem cuộc trò chuyện của bạn",
                                               "en": "The owner viewed your chats"})
    text = lang_registry.chon_ban_dich(lang, {
        "vi": f"Chủ máy đã xem cuộc trò chuyện của bạn lúc {hour} ngày {day}.",
        "en": f"The owner viewed your chats at {hour} on {day}."})
    return title, text


def record(user_id: str, what: str, request=None) -> None:
    """One `viewed_as` line in the security log for one read. `what` is "list" or "chat:<session id>". Never raises."""
    try:
        import security_log
        ip, ua = security_log.request_meta(request) if request is not None else ("", "")
        security_log.record("viewed_as", ip=ip, ua=ua, user=user_id, detail=f"{identity.OWNER_ID} read {what}"[:300],
                            source="owner")
    except Exception as e:  # noqa: BLE001 - a log line never blocks the read, and the read never happens unlogged
        print(f"[view as] security log: {type(e).__name__}: {e}", file=__import__("sys").stderr)


def due(user_id: str, now: Optional[float] = None) -> bool:
    """True when the account has had no view notice within the last hour, and marks one as sent now."""
    now = time.time() if now is None else now
    with _LOCK:
        last = _LAST_NOTICE.get(user_id)
        if last is not None and now - last < NOTICE_EVERY_S:
            return False
        _LAST_NOTICE[user_id] = now
        if len(_LAST_NOTICE) > 2000:
            for old in sorted(_LAST_NOTICE, key=_LAST_NOTICE.get)[:1000]:
                _LAST_NOTICE.pop(old, None)
        return True


def notify(user_id: str, now: Optional[float] = None) -> Optional[dict]:
    """Put the view notice in the account's own bell unless one went out within the hour. The new bell item, or None
    when none was due (or the bell could not be written). Never raises."""
    now = time.time() if now is None else now
    if not due(user_id, now):
        return None
    try:
        import inbox
        title, text = notice_text(user_id, now)
        item = inbox.add(text, kind="system", title=title, summary=text, user_id=user_id, group="other",
                         level="important", source="view_as", dedup=f"viewed_as:{user_id}:{int(now // 3600)}")
        return None if item.get("duplicate") else item
    except Exception as e:  # noqa: BLE001
        print(f"[view as] bell: {type(e).__name__}: {e}", file=__import__("sys").stderr)
        return None


def forget() -> None:
    """Forget the hours of sent notices (tests)."""
    with _LOCK:
        _LAST_NOTICE.clear()
