"""Who is told that a person's chats or screen were looked at, and the owner's read-only list of a person's chats (T9,
Javis Business v4, 2026-12-20).

Two ways to look: the owner's page /view-as (routes/view_as.py), which lists and reads one person's chats, and since
2026-12-31 a view of the person's whole screen (account_view.py), by the owner or by an account the permission provider
lets. Every look is on the record twice:

- the security log gets a `viewed_as` line on EVERY read (who looked, the account, which chat, the list or the screen, the
  address it came from), so the owner's own history shows each look;
- the account's own bell gets a notice in its language that names who looked, "Chủ máy đã xem cuộc trò chuyện của bạn lúc
  HH:MM ngày D/M", at most one per account and viewer per hour (`NOTICE_EVERY_S`), so a long read of many chats does not
  bury its bell. The hour is kept in memory and also as the notice's dedup key (the clock hour), so a restart cannot send
  a second one inside the same clock hour. A test account (accounts.is_test) is nobody and gets none.

The page is read-only: its routes only list and read. Nothing here sends, edits, marks read or deletes, and the principal
of the page stays the owner's.
The owner already opens any brain, an account's own Sub Brain included (own_sub_brain.py: private to the account and
the owner), so browsing its files needs nothing new.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

import account_view
import identity
import member_chat

NOTICE_EVERY_S = 3600
_LOCK = threading.Lock()
_LAST_NOTICE: dict = {}


def target(user_id) -> Optional[dict]:
    """The account an owner may look at: an existing account that is not the owner, else None. Locked accounts count
    (the owner may still read what they wrote). A removed account is gone from the store, but the chats it left stay under
    an id of their own (accounts.REMOVED_PREFIX), which the owner may open too: nobody else can, and no name was kept."""
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID:
        return None
    try:
        import accounts
        import localefmt
        if uid.startswith(accounts.REMOVED_PREFIX):
            return {"id": uid, "name": localefmt.chu("Tài khoản đã xoá", "Removed account"), "status": "removed"}
        return accounts.get(uid)
    except Exception:  # noqa: BLE001
        return None


def messages(rows) -> list:
    """The messages of a chat as the viewer shows them: exactly what the person's own page shows
    (member_chat.visible_messages: their words and Javis's answers, no tool calls, reactions, pins, voice data)."""
    return member_chat.visible_messages(rows)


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


def notice_text(user_id: str, when: Optional[float] = None, by: str = identity.OWNER_ID, screen: bool = False) -> tuple:
    """(title, text) of the notice, in the account's language, with the time in the configured time zone. `by`: who
    looked. `screen`: at the account's whole screen, not only its chats."""
    import accounts
    import lang_registry
    import localefmt
    moment = localefmt.format_ts(when if when is not None else time.time(), "%H:%M %d/%m").split(" ")
    hour, day = (moment + ["", ""])[:2]
    lang = _language(user_id)
    name = "" if by == identity.OWNER_ID else str((accounts.get(by) or {}).get("name") or by)
    vi, en = name or "Chủ máy", name or "The owner"
    if screen:
        title = lang_registry.chon_ban_dich(lang, {"vi": f"{vi} đã mở màn hình Javis của bạn",
                                                   "en": f"{en} opened your Javis screen"})
        text = lang_registry.chon_ban_dich(lang, {
            "vi": f"{vi} đã mở màn hình Javis của bạn lúc {hour} ngày {day}, gồm cả cuộc trò chuyện. Việc riêng tư của "
                  "bạn không hiện ra, và không có gì bị thay đổi.",
            "en": f"{en} opened your Javis screen at {hour} on {day}, your chats included. Your private tasks were not "
                  "shown, and nothing was changed."})
        return title, text
    title = lang_registry.chon_ban_dich(lang, {"vi": f"{vi} đã xem cuộc trò chuyện của bạn",
                                               "en": f"{en} viewed your chats"})
    text = lang_registry.chon_ban_dich(lang, {
        "vi": f"{vi} đã xem cuộc trò chuyện của bạn lúc {hour} ngày {day}.",
        "en": f"{en} viewed your chats at {hour} on {day}."})
    return title, text


def record(user_id: str, what: str, request=None, by: str = identity.OWNER_ID) -> None:
    """One `viewed_as` line in the security log for one read. `what` is "list", "search", "chat:<session id>", or "screen" and
    "screen closed (<why>)" of a view; `by` who looked. Never raises."""
    try:
        import security_log
        ip, ua = security_log.request_meta(request) if request is not None else ("", "")
        security_log.record("viewed_as", ip=ip, ua=ua, user=user_id, detail=f"{by} read {what}"[:300],
                            source="owner" if by == identity.OWNER_ID else "account")
    except Exception as e:  # noqa: BLE001 - a log that cannot be written is reported on stderr; the read still goes on
        print(f"[view as] security log: {type(e).__name__}: {e}", file=__import__("sys").stderr)


def _ended(view, began) -> None:
    """account_view.on_change: every end is in the log, also one nobody pressed a button for (signed out, expired)."""
    if not began:
        record(view.user_id, f"screen closed ({view.ended})", by=view.viewer)


account_view.on_change(_ended)


def _notice_key(user_id, by, screen) -> str:
    return user_id + ("" if by == identity.OWNER_ID else " " + by) + (" screen" if screen else "")


def due(user_id: str, now: Optional[float] = None, by: str = identity.OWNER_ID, screen: bool = False) -> bool:
    """True when the account has had no notice about this viewer within the last hour. Only asks; `notify` marks the hour
    once the notice is really in the bell."""
    now = time.time() if now is None else now
    with _LOCK:
        last = _LAST_NOTICE.get(_notice_key(user_id, by, screen))
        return last is None or now - last >= NOTICE_EVERY_S


def _mark(key: str, now: float) -> None:
    _LAST_NOTICE[key] = now
    if len(_LAST_NOTICE) > 2000:
        for old in sorted(_LAST_NOTICE, key=_LAST_NOTICE.get)[:1000]:
            _LAST_NOTICE.pop(old, None)


def notify(user_id: str, now: Optional[float] = None, by: str = identity.OWNER_ID, screen: bool = False) -> Optional[dict]:
    """Put the view notice in the account's own bell unless one went out within the hour. The new bell item, or None
    when none was due or the bell could not be written. The hour is marked only after the notice is stored, so a bell
    that fails is tried again at the next read instead of staying silent for an hour. Never raises."""
    now, key = time.time() if now is None else now, _notice_key(user_id, by, screen)
    with _LOCK:   # held across the write: two reads at once cannot both send
        last = _LAST_NOTICE.get(key)
        if last is not None and now - last < NOTICE_EVERY_S:
            return None
        try:
            import accounts
            import inbox
            if not accounts.get(user_id) or accounts.is_test(user_id):
                return None                 # a removed account, or a test account: nobody to tell
            title, text = notice_text(user_id, now, by, screen)
            item = inbox.add(text, kind="system", title=title, summary=text, user_id=user_id, group="other",
                             level="important", source="view_as", dedup=f"viewed_as:{key.replace(' ', ':')}:{int(now // 3600)}")
        except Exception as e:  # noqa: BLE001
            print(f"[view as] bell: {type(e).__name__}: {e}", file=__import__("sys").stderr)
            return None
        _mark(key, now)
        return None if item.get("duplicate") else item


def forget() -> None:
    """Forget the hours of sent notices (tests)."""
    with _LOCK:
        _LAST_NOTICE.clear()
