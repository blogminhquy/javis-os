"""A channel account handed to one person (2026-12-22, the core side of Javis Business 0.10.0).

The plugin that manages people may hand one channel account (a bot account on the Chatbot page, the inbox's id
"<channel>:<external_account_id>") to one account: that person answers its customers and edits its bot. The core
keeps no record of who holds what; it asks.

- `register(slug, fn)`: the plugin hands the core its read call `fn(channel_account) -> account id | ""`
  (`ctx.register_channel_holder`). One slot. It counts only while that plugin is the installed permission provider
  and declared the question kind "channel_account" (access.py): with no plugin, or another provider, `holder` is ""
  for every channel account and nothing below runs. Unloading the plugin empties the slot.
- `holder(channel_account)`: the account it is handed to, "" for nobody. Only an account that is open and still sees
  that channel account's chats (access.inbox_level) counts; anything unexpected is "".
- `notify(channel_account, text, chat, conversation)`: the core's bell notices about a channel's customers (an
  escalation, a message outside the bot's hours, a bot asking for a person: chatbot_runtime._notify_owner) also go to
  the holder's own bell, besides the owner's, in the holder's own words, opening that chat in the holder's own inbox.
  Never blocks the caller (a helper thread), never raises.
- `names()`: the channel accounts the core has, with names, for the plugin's catalog (`ctx.channel_accounts`).
- `bots_of(who)`: the bots an account may edit (access.channel_account_allowed on every channel account of the bot),
  and `MEMBER_FIELDS`, the only settings it may change (routes in main.py, /me/channel-bots)."""
from __future__ import annotations

import sys
import threading
import time
from typing import Callable, Optional

import access
import identity
import localefmt

_lock = threading.Lock()
_slot: tuple = (None, "")          # (fn, plugin slug)

# How often one channel account rings its holder at most (the owner's bell has its own gaps per chat).
NOTICE_GAP_S = 60.0
_last_notice: dict = {}


def register(slug, fn: Callable) -> None:
    global _slot
    if not callable(fn):
        raise TypeError("a channel holder must be callable")
    with _lock:
        _slot = (fn, str(slug or ""))


def unregister(slug) -> bool:
    global _slot
    with _lock:
        if _slot[1] != str(slug or ""):
            return False
        _slot = (None, "")
    return True


def active() -> bool:
    """Is a holder call registered by the plugin that is the permission provider and declared "channel_account"."""
    fn, slug = _slot
    if fn is None or not slug:
        return False
    try:
        return access.provider_name() == slug and "channel_account" in access.provider_kinds()
    except Exception:  # noqa: BLE001
        return False


def holder(channel_account) -> str:
    """The account a channel account is handed to now, "" for nobody (the owner's). Never raises."""
    cid = str(channel_account or "")
    fn, _slug = _slot
    if not cid or fn is None or not active():
        return ""
    try:
        uid = identity.clean_user_id(fn(cid))
    except Exception as e:  # noqa: BLE001
        print(f"[channel_holder] the plugin's holder call failed: {type(e).__name__}: {e}", file=sys.stderr)
        return ""
    if not uid or uid == identity.OWNER_ID or not access.account_open(uid):
        return ""
    return uid if access.inbox_level(uid, cid) else ""


# The bell link of a notice about one customer chat: the member's own inbox opens that chat (member-inbox.js).
LINK_PREFIX = "me-inbox:"


def _send(uid, cid, title, text, link="") -> None:
    try:
        import inbox
        inbox.add(text, kind="system", title=title, level="important", source="channel_holder", user_id=uid,
                  group=f"channel:{cid}", channel=link)
    except Exception as e:  # noqa: BLE001
        print(f"[channel_holder] bell: {type(e).__name__}: {e}", file=sys.stderr)


def notify(channel_account, text, chat="", conversation=0) -> bool:
    """Leave a notice about a customer chat in the holder's bell, at most once per NOTICE_GAP_S per (channel account,
    chat): two customers asking at once both reach the holder, one customer asking twice rings once. `conversation`
    (the inbox's id of that chat) makes the notice open it in the holder's own inbox. `text` must name no page the
    holder cannot open (chatbot_runtime._notify_holder writes its own). True when one is on its way. Asks and writes
    on a helper thread: never blocks, never raises."""
    cid = str(channel_account or "")
    if not cid or not str(text or "").strip() or not active():
        return False
    key = (cid, str(chat or ""))
    now = time.monotonic()
    with _lock:
        last = _last_notice.get(key)
        if last is not None and now - last < NOTICE_GAP_S:
            return False
        if len(_last_notice) > 2000:
            _last_notice.clear()
        _last_notice[key] = now
    try:
        conv = int(conversation or 0)
    except (TypeError, ValueError):
        conv = 0
    link = f"{LINK_PREFIX}{conv}" if conv > 0 else ""

    def run():
        uid = holder(cid)
        if not uid:
            return
        title = localefmt.chu("Kênh bạn phụ trách", "A channel you look after")
        _send(uid, cid, title, str(text)[:1000], link)

    threading.Thread(target=run, daemon=True, name="javis-channel-holder").start()
    return True


def names() -> list:
    """Every channel account the core has: [{"id": "<channel>:<external id>", "name", "channel"}], the token bot
    accounts, the personal Zalo accounts, then every account the inbox has chats of. A source that cannot be read is
    skipped."""
    out, seen = [], set()

    def add(channel, external, name):
        channel, external = str(channel or ""), str(external or "")
        if not channel or not external:
            return
        cid = f"{channel}:{external}"
        if cid in seen:
            return
        seen.add(cid)
        out.append({"id": cid, "name": str(name or external)[:120], "channel": channel})

    try:
        import channel_accounts
        for a in channel_accounts.list_accounts():
            add(a.get("channel"), a.get("id"), a.get("label"))
        for a in channel_accounts.tai_khoan_ao():
            add(a.get("channel"), a.get("id"), a.get("label"))
    except Exception as e:  # noqa: BLE001
        print(f"[channel_holder] bot accounts: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        import conversations
        for a in conversations.stats_accounts():
            channel, _, external = str(a.get("id") or "").partition(":")
            if channel and channel == str(a.get("channel") or ""):
                add(channel, external, a.get("name"))
    except Exception as e:  # noqa: BLE001
        print(f"[channel_holder] inbox accounts: {type(e).__name__}: {e}", file=sys.stderr)
    return out


# ---- the bots an account edits ----
# Only these settings: whether the bot answers, when, in which language, its hours, how long it waits after a person
# wrote, and which partner of the bot's own brain answers (asked as the agent question "use" on that brain). Never its
# tool level, audience, exceptions, accounts, token or brain: those stay the owner's.
MEMBER_FIELDS = ("enabled", "reply_when", "ngon_ngu", "gio_truc", "nhuong_tay_phut", "agent_slug")


def channel_ids_of(bot: dict) -> list:
    """The inbox ids of a bot's channel accounts ("<channel>:<account id>")."""
    out = []
    for a in (bot or {}).get("accounts") or []:
        if isinstance(a, dict) and a.get("id") and a.get("channel"):
            out.append(f"{a['channel']}:{a['id']}")
    return out


def may_edit(who, bot: dict, memo: Optional[dict] = None) -> bool:
    """May the account edit this bot: it has channel accounts and every one of them is handed to the account.
    `memo` (one request's answers, {channel account: bool}) asks each channel account once across many bots."""
    ids = channel_ids_of(bot)
    if not ids:
        return False
    for cid in ids:
        if memo is not None and cid in memo:
            ok = memo[cid]
        else:
            ok = access.channel_account_allowed(who, cid)
            if memo is not None:
                memo[cid] = ok
        if not ok:
            return False
    return True


def member_view(bot: dict) -> dict:
    keep = ("id", "name", "icon", "channel", "enabled") + MEMBER_FIELDS
    out = {k: bot.get(k) for k in keep if k in bot}
    out["accounts"] = [{"id": a.get("id"), "channel": a.get("channel"), "label": a.get("label") or ""}
                       for a in (bot.get("accounts") or []) if isinstance(a, dict)]
    agent = bot.get("agent") if isinstance(bot.get("agent"), dict) else {}
    out["agent_slug"] = str(bot.get("agent_slug") or agent.get("slug") or "")
    out["brain"] = str(agent.get("brain") or bot.get("brain") or "brain")
    return out


def bots_of(who) -> list:
    """The bots the account may edit, in the shape `member_view` gives. [] for the owner (it has the Chatbot page) and
    whenever nothing is handed."""
    uid = identity.clean_user_id(who)
    if not uid or uid == identity.OWNER_ID:
        return []
    if "channel_account" not in access.provider_kinds():
        return []
    try:
        import chatbot_store
        memo: dict = {}
        return [member_view(b) for b in chatbot_store.list_bots() if may_edit(uid, b, memo)]
    except Exception as e:  # noqa: BLE001
        print(f"[channel_holder] cannot list bots: {type(e).__name__}: {e}", file=sys.stderr)
        return []


def clean_patch(body) -> Optional[dict]:
    """The part of a member's bot patch it may send, None when it names anything else (refused whole, never dropped
    in silence)."""
    if not isinstance(body, dict) or not body:
        return None
    if any(k not in MEMBER_FIELDS for k in body):
        return None
    return dict(body)
