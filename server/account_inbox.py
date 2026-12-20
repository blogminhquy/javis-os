"""The customer inbox of an account that is not the owner (Javis Business v4, part "customer inbox", C6).

The inbox store (conversations.py) holds the chats of every channel bot account (a Telegram bot, a Zalo nick, a
Facebook Page...). The owner sees and answers all of them. Another account sees the chats of a channel account only
when its permission provider says so, per channel account, through `access.inbox_level(who, channel_account_id)`:
"reply" (read and answer), "view" (read only) or "" (not there for it at all). A provider that did not declare the
"inbox" kind answers "" for everyone, so an older user-management plugin changes nothing: accounts see no customer.

This module is the one place both ways in ask:
- the member routes `/me/customer-inbox...` (routes/account_inbox.py), for the dashboard;
- the `inbox_find` and `inbox_reply` tools in an account's chat turn (system/plugins/inbox-reply), which the hub and
  `plugins_host._make_call` open for accounts only for these two tools of that bundled plugin (`TOOLS`).

Only reading and replying. Taking a chat over from its bot, blocking, leaving a group or deleting on the platform
(conversation_actions.py) stay the owner's: no route or tool here does any of it, and a reply sent by an account
never changes who handles the chat.

Every answer is asked again at each call: a level taken back, or an account locked, holds at the next request.
Never raises: anything unexpected is "nothing"."""
from __future__ import annotations

import sys

import access
import identity

# The plugin tools an account's chat turn may call, all from the bundled plugin below. Everything else a plugin
# registers stays out of an account's turn (mcp_hub, plugins_host).
TOOLS = frozenset({"inbox_find", "inbox_reply"})
PLUGIN_SLUG = "inbox-reply"
PLUGIN_SOURCE = "bundled"

VIEW, REPLY = access.INBOX_LEVELS          # "view", "reply"
SEEN = (VIEW, REPLY)

# `via` stored on a message an account typed on its inbox page; the stats count it as a hand reply, like the owner's.
VIA_MEMBER = "member"
# Metadata key naming the account that sent a message (an inbox reply or a tool reply in its turn).
BY_USER = "by_user"


def is_tool_of_plugin(name, slug, source) -> bool:
    """Is `name` one of the inbox tools, registered by the bundled inbox-reply plugin (not a look-alike name from a
    user's plugin)."""
    return str(name or "") in TOOLS and str(slug or "") == PLUGIN_SLUG and str(source or "") == PLUGIN_SOURCE


def _channel_accounts() -> list:
    """Every channel account the inbox store knows: [{id, channel, name}]."""
    import conversations
    return conversations.stats_accounts()


def levels(who) -> dict:
    """{channel_account_id: "view" | "reply"} for every channel account `who` may see. The owner: every account at
    "reply". Another account: only what its provider granted; {} when the provider did not declare "inbox", the
    account is closed, or nobody can say (D12). Only channel accounts that hold a conversation are asked about, and
    the account checks are made once (access.inbox_levels). Asks the provider, so callers on the event loop run it in
    a thread. Callers that need one conversation use `conversation_level`, one question."""
    try:
        principal = who if isinstance(who, identity.Principal) else identity.user(who)
        if not principal.known:
            return {}
        if not principal.is_owner and "inbox" not in access.provider_kinds():
            return {}       # the same answer inbox_level gives, without asking anything
        import conversations
        return {k: v for k, v in access.inbox_levels(principal, conversations.account_ids_with_chats()).items()
                if v in SEEN}
    except Exception as e:  # noqa: BLE001
        print(f"[account_inbox] cannot list inbox levels, answering none: {type(e).__name__}: {e}", file=sys.stderr)
        return {}


def accounts(who, granted=None) -> list:
    """The channel accounts `who` may see, each with its level: [{id, channel, name, level}], by name. `granted`:
    the answer of `levels(who)` when the caller already holds it (one scan per request)."""
    granted = levels(who) if granted is None else granted
    if not granted:
        return []
    try:
        return [{"id": a["id"], "channel": a.get("channel") or "", "name": a.get("name") or a["id"],
                 "level": granted[a["id"]]} for a in _channel_accounts() if a.get("id") in granted]
    except Exception as e:  # noqa: BLE001
        print(f"[account_inbox] cannot list channel accounts: {type(e).__name__}: {e}", file=sys.stderr)
        return []


def conversation_level(who, conv) -> str:
    """What `who` may do with one stored conversation (a row of conversations.chi_tiet): "reply", "view" or ""."""
    if not isinstance(conv, dict):
        return ""
    level = access.inbox_level(who, str(conv.get("channel_account_id") or ""))
    return level if level in SEEN else ""


def turn_account() -> str:
    """The account of the chat turn running now, "" for the owner's turns and a customer bot's, and
    identity.NO_ACCOUNT for a turn stamped with nobody."""
    import turn_context
    return identity.turn_account(turn_context.current())


def sender_name(user_id) -> str:
    """The name an account's reply carries in the inbox: its display name, else its id."""
    try:
        import accounts as accounts_store
        rec = accounts_store.get(user_id) or {}
        return str(rec.get("name") or "").strip()[:80] or str(user_id or "")
    except Exception:  # noqa: BLE001
        return str(user_id or "")
