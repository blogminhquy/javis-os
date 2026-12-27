"""An invite or reset link sent straight to the account's own linked chat (C11, 2026-12-20, Javis Business v4).

Whoever asks for a person's reset link (the owner, an Admin, a manager, through the Javis Business pack) could open it
first and take the account. Sent here instead, the link goes from the core to the person's own private chat with the
owner's Telegram or Zalo bot (channel_links.py), and neither the plugin nor the person who asked ever sees it.

Rules this module holds:
- Only the account's OWN linked chats, and only those that still speak for it: a private chat it linked with a code,
  not on the owner's list for that bot (the owner's list wins: such a chat is the owner's, `main._channel_member`),
  on a channel the provider still allows the account (`access.channel_allowed`), whose bot is switched on. Telegram
  first, then Zalo; the most recently linked chat of a channel first. The link goes to the first chat that takes it,
  never to several.
- The full link needs the core's public address (`routes.domain.public_base_url`: the domain set in Settings,
  DOMAIN_NAME, the address the login page found answering as this Javis, or the running Cloudflare tunnel, a quick one
  included: the link is used within days). There is no request here to read a host from, so with no public address
  nothing is made: `{"delivered": "", "reason": "no_public_address"}`.
- Not sent is never "here is the link instead": the answer is `{"delivered": "", "reason": ...}` (no_linked_chat,
  no_public_address, send_failed) and nothing is left behind (invites.create_sent: no token kept, the password of a
  reset untouched, the earlier link still working).
- The message goes through the Bot API directly, in plain text with no link preview (so the bot service does not
  fetch the address). It is not written into the linked chat's dashboard session, the owner's bell, the customer
  inbox or any log: the security log says which channel took it, never the link or the chat id.
- The message is in the account's own language (localefmt.job_languages).

`send_text` is the same sender for an account's background reports to its own linked chat (main._account_chat_send):
the owner's senders only reach the owner's allow-listed chats, which a linked chat never is.
"""
import sys

import access
import accounts
import channel_links
import config as cfgmod
import identity
import invites
import lang_registry
import localefmt

DELIVER_LINKED_CHAT = "linked_chat"
LABELS = {"telegram": "Telegram", "zalo": "Zalo"}
ORDER = ("telegram", "zalo")
SEND_TIMEOUT = 15.0
# One message: Telegram takes 4096 UTF-16 code units, Zalo about 2000 characters (counted as `_units` does).
REPORT_MAX = {"telegram": 3900, "zalo": 1900}
_SECTION = {"telegram": "telegram", "zalo": "zalo_bot"}


def _parse_ids(raw) -> set:
    from telegram_bot import parse_chat_ids
    return set(parse_chat_ids(raw))


def _bot(channel) -> dict:
    """The owner's bot settings for a channel when it is switched on with a token, else {}."""
    sect = cfgmod.read_settings().get(_SECTION.get(channel, "")) or {}
    return sect if (sect.get("enabled") and sect.get("token")) else {}


def _chats(user_id) -> list:
    """The account's own linked chats a link may go to, best first: [{"channel", "chat_id"}]. Never raises."""
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID:
        return []
    try:
        rows = channel_links.links(uid)
    except Exception as e:  # noqa: BLE001 - links that cannot be read are no chats
        print(f"[invite delivery] cannot read linked chats: {type(e).__name__}", file=sys.stderr)
        return []
    out = []
    for channel in ORDER:
        bot = _bot(channel)
        if not bot:
            continue
        owners = _parse_ids(bot.get("chat_id"))
        mine = [r for r in rows if r.get("channel") == channel and str(r.get("chat_id") or "")
                and str(r.get("chat_id")) not in owners]
        if not mine or not access.channel_allowed(uid, channel):
            continue
        for r in sorted(mine, key=_linked_at, reverse=True):
            out.append({"channel": channel, "chat_id": str(r["chat_id"])})
    return out


def _linked_at(row) -> float:
    """When a chat was linked, 0 for a value that is not a finite number (a hand-edited store)."""
    try:
        t = float(row.get("linked_at") or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return t if t == t and abs(t) != float("inf") else 0.0


def linked_chats(user_id) -> list:
    """The channels an invite for this account would be sent to, best first: [{"channel", "label"}]. One row per
    channel, without chat ids or names."""
    seen, out = set(), []
    for c in _chats(user_id):
        if c["channel"] not in seen:
            seen.add(c["channel"])
            out.append({"channel": c["channel"], "label": LABELS.get(c["channel"], c["channel"])})
    return out


def public_base() -> str:
    try:
        from routes import domain
        return str(domain.public_base_url(temporary=True) or "").rstrip("/")
    except Exception as e:  # noqa: BLE001 - unknown address: nothing is sent
        print(f"[invite delivery] no public address: {type(e).__name__}", file=sys.stderr)
        return ""


def _language(user_id) -> str:
    """The account's own interface language, "" when it cannot be told (lang_registry then picks the default)."""
    if not user_id:
        return ""
    try:
        return (localefmt.job_languages(user_id) or {}).get("interface") or ""
    except Exception:  # noqa: BLE001
        return ""


def _units(text: str, channel: str) -> int:
    """Length as the channel counts it: Telegram counts UTF-16 code units, Zalo characters."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2 if channel == "telegram" else len(text)


def _cut(text: str, limit: int, channel: str) -> str:
    """The longest start of `text` within `limit` units of the channel. Cut between code points, so a character
    outside the basic plane (an emoji, two UTF-16 units) is never split."""
    if channel != "telegram":
        return text[:max(0, limit)]
    used = 0
    for i, ch in enumerate(text):
        used += 2 if ord(ch) > 0xFFFF else 1
        if used > limit:
            return text[:i]
    return text


def message(user_id, link: str, life: int, reset: bool) -> str:
    """The text sent with the link, in the account's own language."""
    lang = _language(user_id)
    days = max(1, round(int(life) / 86400))
    if reset:
        vi = (f"Mật khẩu Javis của bạn vừa được đặt lại. Mở link này để đặt mật khẩu mới (dùng một lần, hết hạn sau "
              f"{days} ngày):")
        en = (f"Your Javis password was just reset. Open this link to set a new one (works once, expires in {days} "
              f"days):")
    else:
        vi = f"Mở link này để đặt mật khẩu Javis của bạn (dùng một lần, hết hạn sau {days} ngày):"
        en = f"Open this link to set your Javis password (works once, expires in {days} days):"
    tail = lang_registry.chon_ban_dich(lang, {
        "vi": "Đừng gửi link này cho ai. Nếu bạn không nhờ đặt lại mật khẩu, báo chủ máy ngay.",
        "en": "Do not share this link. If you did not ask for this, tell the owner at once."})
    return lang_registry.chon_ban_dich(lang, {"vi": vi, "en": en}) + "\n" + link + "\n\n" + tail


def _send(channel, chat_id, text) -> tuple:
    """Send one plain-text message through the owner's bot to one chat. (ok, short error). The error never carries
    the text or the bot token. Tests replace this function."""
    import httpx
    bot = _bot(channel)
    if not bot:
        return False, "bot off"
    if channel == "telegram":
        url = f"https://api.telegram.org/bot{bot['token']}/sendMessage"
        body = {"chat_id": chat_id, "text": text, "link_preview_options": {"is_disabled": True},
                "disable_web_page_preview": True}
    elif channel == "zalo":
        url = f"https://bot-api.zaloplatforms.com/bot{bot['token']}/sendMessage"
        body = {"chat_id": chat_id, "text": text}
    else:
        return False, "unknown channel"
    try:
        with httpx.Client(timeout=SEND_TIMEOUT) as client:
            r = client.post(url, json=body)
        d = r.json() if r.content else {}
    except Exception as e:  # noqa: BLE001 - its text may carry the request URL, so only the type
        return False, type(e).__name__
    if isinstance(d, dict) and d.get("ok"):
        return True, ""
    return False, f"HTTP {getattr(r, 'status_code', '?')}"


def send_text(channel, chat_id, text, user_id="") -> tuple:
    """A background report of an account to its own linked chat (C11 fix of C7, 2026-12-20): the text as plain text,
    cut to what one message of that channel holds (the full text stays in the account's bell). The caller has checked
    that the chat is the account's own; this checks the bot. The note on a cut text is in `user_id`'s own language.
    (ok, short error), never raises. Blocking: call it from a worker thread (main._account_chat_send)."""
    try:
        import channel_context
        body = channel_context.strip_control_blocks(str(text or "")).strip()
    except Exception:  # noqa: BLE001
        body = str(text or "").strip()
    if not body:
        return False, "empty message"
    if not _bot(channel):
        return False, "bot off"
    cap = REPORT_MAX.get(channel, 1900)
    if _units(body, channel) > cap:
        more = lang_registry.chon_ban_dich(_language(user_id), {
            "vi": "... (còn nữa, xem đầy đủ trong chuông của Javis)",
            "en": "... (more, read the full text in the Javis bell)"})
        body = _cut(body, cap - _units(more, channel) - 2, channel).rstrip() + "\n\n" + more
    try:
        return _send(channel, chat_id, body)
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__


def _log(event: str, user: str, detail: str, source: str) -> None:
    try:
        import security_log
        security_log.record(event, user=user, detail=detail, source=source)
    except Exception as e:  # noqa: BLE001 - a log line never changes the answer
        print(f"[invite delivery] log {event}: {type(e).__name__}", file=sys.stderr)


def deliver(user_id, reset=False, source="") -> dict:
    """Make an invite (or with `reset`, a reset) link and send it to the account's own linked chat.

    Sent: {"delivered": "telegram" | "zalo", "expires", "reset"}, never the link. Not sent: {"delivered": "",
    "reason": "no_linked_chat" | "no_public_address" | "send_failed"}, and nothing changed. Raises invites.InviteError
    for the account itself, as `invites.create` does (unknown, locked, has_password, owner_has_no_password)."""
    uid = invites.check(user_id, reset)
    chats = _chats(uid)
    if not chats:
        return {"delivered": "", "reason": "no_linked_chat"}
    base = public_base()
    if not base:
        return {"delivered": "", "reason": "no_public_address"}
    took = {"channel": ""}

    def send(url_path, life) -> bool:
        text = message(uid, base + url_path, life, bool(reset))
        for c in chats:
            ok, err = _send(c["channel"], c["chat_id"], text)
            if ok:
                took["channel"] = c["channel"]
                return True
            print(f"[invite delivery] {c['channel']} did not take the link for {uid}: {err}", file=sys.stderr)
        return False

    made = invites.create_sent(uid, send, reset=bool(reset), source=source)
    if not made:
        _log("invite_not_delivered", uid, f"reset={bool(reset)}, no linked chat took it", source)
        return {"delivered": "", "reason": "send_failed"}
    _log("invite_delivered", uid, f"reset={bool(reset)} to {took['channel']}", source)
    return {"delivered": took["channel"], "expires": made["expires"], "reset": made["reset"]}


def notify_account(user_id, title, text, level="info", source="") -> dict:
    """A notice in one account's own bell (inbox.add with its user_id). Raises ValueError for the owner, an unknown
    account, an unknown level or an empty text. Returns the bell item."""
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID or not accounts.get(uid):
        raise ValueError("unknown account")
    import notify_policy
    if level not in notify_policy.LEVELS:
        raise ValueError(f"level must be one of {', '.join(notify_policy.LEVELS)}")
    body = str(text or "").strip()
    if not body:
        raise ValueError("empty notice")
    import inbox
    return inbox.add(body, kind="system", title=str(title or "").strip(), source=str(source or ""), level=level,
                     user_id=uid)
