"""What an account that runs a brain may set up in it (2026-12-30, the core side of brain admins).

A permission provider may say that an account runs a brain (`access.brain_admin`, the declared kind "brain_admin").
Such an account sets up what belongs to THAT brain: its chatbots, the bot accounts and the connections made for it, its
name and whether Javis keeps new memories in it. Nothing else of the owner's opens: the owner's routes stay the owner's,
all of them, and the ones below are routes of their own under /me/brain.

- `ROUTES` is the one list of what opens, closed by default: routes/brain_admin.py cannot register a route that is not
  named here, and tests/python/test_brain_admin.py goes red when the route table has another one.
- The gate is per brain and per request, on the thing itself: a bot, a bot account or a connection is looked up first,
  and the brain IT belongs to is asked about (`Places.of_bot`, `of_account`, `of_connection`). The name of a brain a page
  sends is only ever used to choose a list, never to reach a thing.
- A brain is resolved strictly (`Places.brain`): an unknown folder is refused. `main._brain_root` answers the default
  brain for a folder it does not know, so it is never used here.
- Not allowed and not there are one answer (404), so nobody learns what other brains hold.
- With no provider, one that did not declare the kind, or one that fails, every route here refuses every account.

What stays the owner's inside a brain it handed over (`bot_kept`): a bot at a level that acts (Can write, Full power),
one with a chat raised to such a level, and one on an account this list does not cover (a personal Zalo nick, an account
of another brain). The brain's admin sees them and cannot change them: widening who may talk to a Full power bot would
hand out the owner's machine.

What such an account makes here carries its name (`made_by`, made_by.py): it works while the account runs the brain, and
what is left from a deleted brain is not there for whoever runs a later one of the same name.
"""
from __future__ import annotations

import ipaddress
import sys
from pathlib import Path
from typing import Callable, List, Optional
from urllib.parse import urlsplit

import access
import brain_ident
import channel_accounts
import channels
import chatbot_store
import conversations
import identity
import localefmt
import made_by
import mcp_catalog
import mcp_store

# Every route an account that runs a brain gets, and nothing else. All are class "member" in route_access.json: the
# auth guard knows only method and path, so each handler asks again about the brain of the thing it touches.
ROUTES = (
    "GET /me/brain/managed",
    # the chatbots of the brain
    "GET /me/brain/bots",
    "POST /me/brain/bots/new",
    "POST /me/brain/bots/{bot_id}/update",
    "POST /me/brain/bots/{bot_id}/enable",
    "POST /me/brain/bots/{bot_id}/delete",
    "POST /me/brain/bots/{bot_id}/try",
    "GET /me/brain/bots/{bot_id}/log",
    "GET /me/brain/bots/{bot_id}/chats",
    # the bot accounts made for the brain
    "GET /me/brain/channels",
    "POST /me/brain/channels/new",
    "POST /me/brain/channels/{account_id}/update",
    "POST /me/brain/channels/{account_id}/delete",
    # the connections made for the brain
    "GET /me/brain/connections",
    "POST /me/brain/connections/new",
    "POST /me/brain/connections/{conn_id}/update",
    "POST /me/brain/connections/{conn_id}/test",
    "POST /me/brain/connections/{conn_id}/delete",
    # the brain itself
    "GET /me/brain/settings",
    "POST /me/brain/settings",
)

# The levels such an account may give a bot: the two that only read. The other two act (chatbot_store.MUC_NANG): one
# writes in the brain and calls its connections for strangers, the other runs with the owner's shell.
LEVELS = tuple(m for m in chatbot_store.MUC_QUYEN if m not in chatbot_store.MUC_NANG)

# The channels such an account may add a bot account of: a token pasted here, checked with the platform at a fixed
# address, and nothing else to set up. The others need the owner's domain, app secrets or webhook (Messenger, WhatsApp,
# Zalo OA, WeChat, Threads, Lark), or hand out a key of this Javis (the internal API). An account of those the owner
# made for the brain can still be given to its bots.
CHANNELS = ("telegram", "zalo", "slack")

# The bot settings such an account may send, by the names the bot form uses. Left out on purpose: the token and the
# bot's username (its account has them), its brain, per-chat exceptions (`ngoai_le`, they raise a level), accepting
# friend requests under a person's name (`nhan_ket_ban`), answering on another of the owner's models when one runs out
# (`quota_fallback`) and, inside `reply_policy`, the ids Javis takes for the owner (`trainer_ids`).
BOT_FIELDS = ("name", "icon", "agent_slug", "muc_quyen", "nguon_tra_loi", "account_ids", "audience", "groups", "people",
              "blocked", "reply_when", "gio_truc", "nhuong_tay_phut", "bell_gap_min", "escalate_private",
              "quiet_wait_s", "reply_delay_s", "group_typing", "skip_labels", "pancake_only_labels", "call_names",
              "confirm_all")

# The settings that name chats by id: `inbox_view` says which of them an account may see.
CHAT_LISTS = ("groups", "people", "blocked")

# How much one brain may hold when accounts make it, so a page left in a loop cannot fill the install.
MAX_BOTS, MAX_ACCOUNTS, MAX_CONNECTIONS = 50, 50, 30


class Refused(Exception):
    """A request that is not allowed or not understood: the HTTP status and the text for the page."""

    def __init__(self, status: int, text: str, code: str = "", **extra):
        super().__init__(text)
        self.status, self.text, self.code, self.extra = status, text, code, extra


def not_here() -> Refused:
    """One answer for a thing that is gone and for one in a brain the account does not run."""
    return Refused(404, localefmt.chu("Mục này không còn, hoặc không thuộc bộ não bạn quản trị.",
                                      "This item is gone, or it is not in a brain you run."), "not_here")


def no_brain() -> Refused:
    return Refused(404, localefmt.chu("Bạn chưa được giao quản trị bộ não này.", "You do not run this brain."),
                   "not_admin")


def kept(text: str = "") -> Refused:
    return Refused(403, text or localefmt.chu("Phần này do chủ máy giữ. Nhờ chủ máy đổi giúp.",
                                              "The owner keeps this one. Ask the owner to change it."), "owner_only")


class Place:
    """One brain an account runs: `root`, its folder with links followed (how its bots and bot accounts name it: a
    folder, never the "brain" shorthand, which would follow the owner to another default brain), and `name`, its entry
    in the brain list (what the provider is asked about, and what its connections name it by)."""
    __slots__ = ("root", "name")

    def __init__(self, root: str, name: str):
        self.root, self.name = root, name


class Places:
    """The brains one account runs, asked on every request. `find_brain(user id, brain as the page or a record names
    it)` -> (folder, refusal), `name_of(folder)` and `brains_dir()` come from main.py (`_member_brain`,
    `_member_brain_name`): the same strict resolver the account's chat uses."""

    def __init__(self, user_id, find_brain: Callable, name_of: Callable, brains_dir: Callable):
        self.uid = identity.clean_user_id(user_id)
        self._find, self._name, self._brains_dir = find_brain, name_of, brains_dir
        self._seen: dict = {}

    def brain(self, raw) -> Optional[Place]:
        """The brain named `raw` ("brain" or a folder path), None unless the account runs it. An empty name is no
        brain. One question per brain and request."""
        want = str(raw or "").strip()
        if not self.uid or self.uid == identity.OWNER_ID or not want or len(want) > 400:
            return None
        if want.startswith("path:"):
            want = want[5:].strip()
        if want not in self._seen:
            self._seen[want] = self._look(want)
        return self._seen[want]

    def _look(self, want) -> Optional[Place]:
        try:
            root, why = self._find(self.uid, want)
            if why or not root:
                return None
            name = self._name(root)
            if not name or not access.brain_admin(self.uid, name):
                return None
            return Place(str(Path(root).resolve()), name)
        except Exception as e:  # noqa: BLE001 - in doubt, not its brain
            print(f"[brain_admin] cannot tell who runs a brain: {type(e).__name__}: {e}", file=sys.stderr)
            return None

    def need(self, raw) -> Place:
        p = self.brain(raw)
        if p is None:
            raise no_brain()
        return p

    def of_bot(self, bot) -> Optional[Place]:
        """The brain a stored bot belongs to, None unless the account runs it. Its partner must come from that brain
        too: a record pointing into another brain is not of this one."""
        b = bot if isinstance(bot, dict) else {}
        p = None if made_by.gone(b) else self.brain(b.get("brain"))
        if p is None or brain_ident.canonical((b.get("agent") or {}).get("brain")) != p.root:
            return None
        return p

    def of_account(self, acc) -> Optional[Place]:
        """The brain a stored bot account was made for. One with no brain of its own (an old record, a personal Zalo
        nick) is nobody's here, although the default brain shows it to the owner."""
        a = acc if isinstance(acc, dict) else {}
        if a.get("ao") or a.get("kind") != "bot" or made_by.gone(a):
            return None
        return self.brain(a.get("brain"))

    def of_connection(self, conn) -> Optional[Place]:
        """The brain a stored connection was made for: that one brain only. A shared connection, or one made for
        several brains, is the owner's."""
        names = mcp_store.brains_of(conn)
        if not names or len(names) != 1 or made_by.gone(conn):
            return None
        folder = Path(self._brains_dir()) / names[0]
        p = self.brain(str(folder)) if folder.is_dir() else self.brain("brain")
        return p if p is not None and p.name == names[0] else None


# ---- bots ----

def same_brain(raw, place: Place) -> bool:
    return bool(str(raw or "").strip()) and brain_ident.canonical(raw) == place.root


def account_of_brain(acc, place: Place) -> bool:
    """Is this stored bot account made for this brain: a token account that names it."""
    a = acc if isinstance(acc, dict) else {}
    return not a.get("ao") and a.get("kind") == "bot" and not made_by.gone(a) and same_brain(a.get("brain"), place)


def bot_kept(bot: dict, place: Place) -> str:
    """Why the owner keeps this bot of the brain: "level" or "account", "" when the brain's admin may change it."""
    b = bot or {}
    if b.get("muc_quyen") not in LEVELS:
        return "level"
    if any((e or {}).get("muc_quyen") not in LEVELS for e in b.get("ngoai_le") or []):
        return "level"
    if any(not account_of_brain(a, place) for a in b.get("accounts") or []):
        return "account"
    return ""


def bots_of(place: Place) -> List[dict]:
    return [b for b in chatbot_store.list_bots() if not made_by.gone(b)
            and same_brain(b.get("brain"), place) and same_brain((b.get("agent") or {}).get("brain"), place)]


def _flag(v) -> bool:
    return v is True or str(v if v is not None else "").strip().lower() in ("1", "true", "on", "yes")


def clean_bot(body: dict, place: Place, current: Optional[dict] = None) -> dict:
    """The part of a request a bot is made or changed with, in the names of chatbot_store. A field outside BOT_FIELDS,
    a level that acts, or an account that is not this brain's refuses the whole request: nothing is dropped in
    silence. The partner is checked by the caller (it asks the provider)."""
    if not isinstance(body, dict):
        raise Refused(400, localefmt.chu("Yêu cầu không đọc được.", "The request could not be read."), "bad_request")
    extra = sorted(k for k in body if k not in BOT_FIELDS)
    if extra:
        raise kept(localefmt.chu("Mục này chỉ chủ máy đổi được: ", "Only the owner changes this: ")
                   + ", ".join(str(x)[:40] for x in extra[:5]))
    out = {k: v for k, v in body.items() if k not in ("call_names", "confirm_all")}
    if "muc_quyen" in out:
        level = str(out["muc_quyen"] or "").strip().lower()
        if level not in LEVELS:
            raise kept(localefmt.chu("Chỉ chủ máy đặt được mức quyền này cho chatbot.",
                                     "Only the owner gives a chatbot this level."))
        out["muc_quyen"] = level
    if str(out.get("audience") or "") == "all" and _flag(body.get("confirm_all")):
        # The store asks for this before a bot speaks in every group; at these levels it means nothing else.
        out["xac_nhan_rui_ro"] = True
    if "call_names" in body:
        names = body["call_names"]
        if not isinstance(names, list):
            raise Refused(400, localefmt.chu("Tên gọi phải là một danh sách.", "Call names must be a list."),
                          "bad_request")
        out["reply_policy"] = {"aliases": [str(x) for x in names if isinstance(x, (str, int))]}
    for k in CHAT_LISTS:
        if k in out and not isinstance(out[k], list):
            raise Refused(400, localefmt.chu("Danh sách người và nhóm không đọc được.",
                                             "The list of people and groups could not be read."), "bad_request")
    if "account_ids" in out:
        out["account_ids"] = clean_accounts(out["account_ids"], place, current)
    return out


def clean_accounts(raw, place: Place, current: Optional[dict] = None) -> List[str]:
    """The bot accounts a bot of this brain may serve, from the ids a page sent: accounts made for this brain, free or
    already this bot's. The store refuses an account another bot serves by naming that bot, which may live in another
    brain, so it is refused here first."""
    ids = [str(x or "").strip() for x in raw] if isinstance(raw, list) else None
    if ids is None or len(ids) > MAX_ACCOUNTS:
        raise Refused(400, localefmt.chu("Danh sách tài khoản không đọc được.", "The account list could not be read."),
                      "bad_request")
    mine = str((current or {}).get("id") or "")
    out = []
    for aid in ids:
        if not aid or aid in out:
            continue
        if not account_of_brain(channel_accounts.get_account(aid), place):
            raise Refused(403, localefmt.chu("Tài khoản bot này không thuộc bộ não của bạn.",
                                             "This bot account is not in your brain."), "not_here")
        if any(b.get("id") != mine for b in chatbot_store.bots_using_account(aid)):
            raise Refused(409, localefmt.chu("Tài khoản này đang do một chatbot khác trực.",
                                             "Another chatbot already serves this account."), "taken")
        out.append(aid)
    return out


class Inboxes:
    """Which customer chats an account may see, by the channel account they came in on (access.inbox_level): asked for
    the account of each row, never for the accounts a bot runs on now, since those are the account's to change."""

    def __init__(self, user_id):
        self.uid = user_id
        self._asked: dict = {}
        self._known = None

    def may(self, keys) -> set:
        new = [k for k in keys if k and k not in self._asked]
        if new:
            have = access.inbox_levels(self.uid, new)
            self._asked.update({k: k in have for k in new})
        return {k for k in keys if self._asked.get(k)}

    def waiting(self, rows) -> list:
        """The rows of `chatbot_runtime.nhom_cho` it may see; one that does not say its account is the owner's."""
        ok = self.may([r.get("acc") for r in rows])
        return [r for r in rows if r.get("acc") in ok]

    def hidden(self, bot) -> set:
        """The chat ids of the bot's lists that are known only from inboxes the account may not see."""
        ids = [str(x) for k in CHAT_LISTS for x in (bot or {}).get(k) or []]
        if not ids:
            return set()
        if self._known is None:
            self._known = [str(a.get("id") or "") for a in conversations.tai_khoan()]
        keys, ok = self._known, self.may(self._known)
        elsewhere = conversations.ten_theo_chat_id([k for k in keys if k not in ok], ids)
        return set(elsewhere) - set(conversations.ten_theo_chat_id(sorted(ok), ids))


def without(bot: dict, ids: set) -> dict:
    """The bot as a page may show it, its chat lists without `ids`."""
    return {**bot, **{k: [x for x in bot.get(k) or [] if str(x) not in ids] for k in CHAT_LISTS}} if ids else bot


def with_hidden(patch: dict, bot: dict, ids: set) -> dict:
    """A save of a page that was not shown `ids` keeps them on the lists they are on."""
    for k in CHAT_LISTS:
        if ids and k in patch:
            patch[k] = patch[k] + [x for x in bot.get(k) or [] if str(x) in ids and x not in patch[k]]
    return patch


def change_bot(bot_id: str, places: Places, fn: Callable[[dict, Place], object]):
    """Run `fn(bot, brain)` on a bot the account may change, with no other write to the bots in between: the bot is
    looked up and its brain asked, then under the store's lock it must still be that bot, of that brain and not the
    owner's to keep, so a bot the owner raises or moves meanwhile is never changed on the old answer."""
    bot = chatbot_store.get_bot(str(bot_id or ""))
    place = places.of_bot(bot)
    if place is None:
        raise not_here()
    if bot_kept(bot, place):
        raise kept()
    with chatbot_store._lock:
        now = chatbot_store.get_bot(bot["id"])
        if not now or not same_brain(now.get("brain"), place) \
                or not same_brain((now.get("agent") or {}).get("brain"), place):
            raise not_here()
        if bot_kept(now, place):
            raise kept()
        return fn(now, place)


def bot_view(bot: dict, place: Place, state: dict, partner: dict, waiting: list) -> dict:
    """A bot as its brain's admin sees it: the settings it may change and how it runs. No engine error text: it can
    name the owner's keys and plans (member_chat.failed), so the page only learns that something failed."""
    keep = ("id", "name", "icon", "enabled", "channel", "muc_quyen", "nguon_tra_loi", "audience", "groups", "people",
            "blocked", "reply_when", "gio_truc", "nhuong_tay_phut", "bell_gap_min", "escalate_private", "quiet_wait_s",
            "reply_delay_s", "group_typing", "skip_labels", "pancake_only_labels")
    out = {k: bot.get(k) for k in keep}
    out["call_names"] = list((bot.get("reply_policy") or {}).get("aliases") or [])
    out["accounts"] = [{"id": a.get("id"), "channel": a.get("channel") or "", "channel_label": a.get("channel_label") or "",
                        "label": a.get("label") or ""} for a in bot.get("accounts") or [] if isinstance(a, dict)]
    out["agent_slug"] = str((bot.get("agent") or {}).get("slug") or "")
    out["agent_name"], out["agent_missing"] = partner.get("name") or "", bool(partner.get("missing"))
    out["kept"] = bot_kept(bot, place)
    st = state or {}
    out["state"] = st.get("state") or "off"
    if made_by.bot_asleep(bot):       # whoever made it left: shown off, and the next one who switches it on answers for it
        out.update(enabled=False, state="asleep")
    out["failed"] = bool(st.get("last_error"))
    out["waiting"] = waiting
    return out


# ---- bot accounts ----

def accounts_of(place: Place) -> List[dict]:
    return [a for a in channel_accounts.list_accounts() if account_of_brain(a, place)]


def account_held(acc: dict, place: Place) -> bool:
    """Does the owner keep this account's key: a channel this list does not cover, or an account that a bot the owner
    keeps (or a bot of another brain) serves. A new token there would hand that bot, at its level, to whoever owns the
    new one. Its name can still be changed."""
    return acc.get("channel") not in CHANNELS or any(
        bot_kept(b, place) or not same_brain(b.get("brain"), place) or not same_brain((b.get("agent") or {}).get("brain"), place)
        for b in chatbot_store.bots_using_account(acc.get("id") or ""))


def account_view(acc: dict, place: Place) -> dict:
    """A bot account without its key: only that one is saved."""
    s = channels.spec(acc.get("channel") or "")
    serving = [b for b in chatbot_store.bots_using_account(acc.get("id") or "")]
    here = [b for b in serving if same_brain(b.get("brain"), place)]
    return {"id": acc.get("id"), "channel": acc.get("channel") or "", "channel_label": s.nhan if s else "",
            "asleep": bool(made_by.account_asleep(acc)),
            "logo": s.logo if s else "", "color": s.mau if s else "", "label": acc.get("label") or "",
            "external_id": acc.get("external_id") or "", "key_set": bool(acc.get("token_set")),
            "bot_id": here[0]["id"] if here else "", "bot_name": here[0].get("name") or "" if here else "",
            "taken": bool(serving), "editable": not account_held(acc, place)}


def channel_choices() -> List[dict]:
    """The channels such an account may add, with how to get their token, for the page."""
    out = []
    for cid in CHANNELS:
        s = channels.spec(cid)
        if s is not None and s.kind == "bot":
            out.append({"id": s.id, "label": s.nhan, "logo": s.logo, "color": s.mau,
                        "how": next((c.get("lay_token") or "" for c in channels.cho_giao_dien() if c.get("id") == s.id),
                                    "")})
    return out


# ---- connections ----

def _public_https(url) -> bool:
    """A fixed https address of the catalog that names a host on the internet, not a machine nearby."""
    try:
        u = urlsplit(str(url or ""))
        host = (u.hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    if u.scheme != "https" or u.username or u.password or "." not in host or "{" in str(url):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not host.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".home.arpa", ".test"))


def connector_open(con) -> bool:
    """May an account make a connection of this catalog card: a service at a fixed https address of the catalog that
    takes a pasted key. Never one that runs a command on the machine, one that dials an address typed in the form (a
    custom server or API, a self-hosted app), one served by Javis's own code, or one that signs in through the owner's
    app or browser. A card that asks for something this version does not know is closed."""
    c = con if isinstance(con, dict) else {}
    auth = c.get("auth") if isinstance(c.get("auth"), dict) else {}
    fields = auth.get("fields") if isinstance(auth.get("fields"), list) else []
    return bool(c.get("id") and c.get("id") != "custom" and c.get("status") != "soon"
                and c.get("transport") in ("http", "sse") and _public_https(c.get("url"))
                and auth.get("type") == "apikey" and fields
                and not (c.get("command") or c.get("args") or c.get("internal") or c.get("url_template")
                         or c.get("needs_local_browser") or c.get("isolate_home") or c.get("cred_dir")
                         or c.get("oauth_file") or c.get("oauth_env") or auth.get("exchange"))
                and not any(not isinstance(f, dict) or not f.get("key") or f.get("file") for f in fields)
                and not mcp_catalog.is_api_gateway(c))


def connectors_open() -> List[dict]:
    """The catalog cards such an account may use, in the page's language: their name, what the key form asks for and
    how to get the key. A card another one replaced is not offered again."""
    raw = mcp_catalog.load() or {}
    keep = ("id", "name", "icon", "category", "description", "fields", "guide", "guide_url", "steps", "risk",
            "default_perm")
    return [{k: p.get(k) for k in keep} for p in mcp_catalog.public_catalog()
            if connector_open(raw.get(p.get("id"))) and not p.get("replaced_by")]


def connections_of(place: Place) -> List[dict]:
    return [c for c in mcp_store.list_connections()
            if mcp_store.brains_of(c) == (place.name,) and not made_by.gone(c)]


def connection_view(conn: dict, health: Optional[dict] = None) -> dict:
    """A connection as its brain's admin sees it: which of its keys are saved, never a value, and no address."""
    con = mcp_catalog.get(conn.get("connector_id")) or {}
    h, asleep = health or {}, bool(made_by.connection_asleep(conn))
    return {"id": conn.get("id"), "connector_id": conn.get("connector_id"), "connector": con.get("name") or "",
            "icon": con.get("icon") or "", "label": conn.get("label") or "",
            "enabled": bool(conn.get("enabled")) and not asleep, "asleep": asleep,
            "perm": conn.get("perm") or "full", "saved": list(conn.get("secret_keys") or []),
            "ok": bool(h["ok"]) if "ok" in h else None, "editable": connector_open(con)}


def clean_fields(con: dict, raw, need_all: bool) -> dict:
    """The key form of a card as text, only the fields the card has. `need_all`: every field that is not optional must
    be there (a new connection); otherwise a blank one keeps what is saved."""
    fields = [f for f in ((con or {}).get("auth") or {}).get("fields") or []]
    known = {f["key"] for f in fields}
    if raw is not None and not isinstance(raw, dict) or any(k not in known for k in raw or {}):
        raise Refused(400, localefmt.chu("Ô điền không khớp với kết nối này.", "The fields do not match this connection."),
                      "bad_request")
    out = {}
    for f in fields:
        v = (raw or {}).get(f["key"])
        v = str(v).strip() if isinstance(v, (str, int)) and not isinstance(v, bool) else ""
        if len(v) > 8000 or any(ord(ch) < 32 for ch in v):
            raise Refused(400, localefmt.chu("Khoá có ký tự không dùng được.", "The key has characters that cannot be used."),
                          "bad_request")
        if v:
            out[f["key"]] = v
        elif need_all and not f.get("optional"):
            raise Refused(400, localefmt.chu("Còn thiếu: ", "Missing: ") + str(f.get("label") or f["key"]), "missing")
    return out


def clean_label(v, limit=60) -> str:
    """One line of text for a name: control characters and line breaks out, as it ends up in tool lists."""
    return " ".join("".join(ch if ch.isprintable() else " " for ch in str(v or "")).split())[:limit]
