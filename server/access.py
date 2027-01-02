"""One place that answers "may this account do this".

Javis has one account, the owner, who may do everything. This module is where a second kind of account gets its
answer, so no route, socket or tool has to carry its own idea of who is allowed.

Three parts:

1. Every route has a class, declared in `route_access.json` next to this file: "owner", "admin", "member",
   "plugin" or "public". A route that is not declared is "owner": forgetting to declare can lock someone out, it can
   never let someone in. `tests/python/test_route_access.py` goes red for a route with no declaration.
2. `allowed(principal, need, ...)` is the single question. The owner is always allowed. Nobody is allowed only what
   is public. Anyone else is allowed only what a permission provider says yes to.
3. The provider is a slot, empty in Javis itself. A plugin fills it with `set_provider`. With no provider, or one
   that raises or answers anything but True, the answer is no. Javis knows only "owner or not"; roles and grants are
   the provider's own data.
4. Declared kinds (2026-12-20, Javis Business v4). The question kinds added from then on (DECLARED_KINDS: "inbox",
   "background", "share", "spend", since 2026-12-22 "agent", "channel_account" and "ai_account", since 2026-12-30
   "brain_admin", and since 2026-12-31 "member_task", "team" and "view_as") are put to a provider only when it declared that kind
   (`set_provider(fn, name, kinds=...)`). For a kind it did not declare the core answers a fixed fallback without
   asking (FALLBACKS): a provider written before the kind existed, which answers no to anything it does not know,
   must not suddenly block what worked before it. Every older kind ("route", "connection", "brain", "channel",
   "model", "engine"...) is asked exactly as before, declared or not.

5. A view (2026-12-31, account_view.py) runs as the account looked at. While the viewer is not the owner, every
   question about that account is answered with the narrower of the two answers (`_in_view`), in this one place, so no
   caller has to know. One thing is the person's own and opens with their screen: their own Sub Brain, where their
   chats are (`_own_brain_shown`). A chat turn in a view of a person only reads, and a test account's turns never reach a customer
   (`_CAPS`), whoever is looking and also in work that runs later.

The classes:
- owner   only the owner.
- admin   the owner, and accounts the provider lets manage the install.
- member  the owner, and accounts the provider lets use this route.
- plugin  a plugin's own HTTP route under /ext. The plugin decides whether it is public; for a signed-in account
          that is not the owner the provider is asked about that exact path, never covered by a blanket grant.
- public  no sign-in needed. Must agree with the paths the auth guard lets through.
"""
import decimal
import functools
import json
import math
import numbers
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

import identity
import turn_context

# The shape of the question handed to a provider. Raised when a key is removed or changes meaning.
QUESTION_VERSION = 1

OWNER, ADMIN, MEMBER, PLUGIN, PUBLIC = "owner", "admin", "member", "plugin", "public"
CLASSES = (OWNER, ADMIN, MEMBER, PLUGIN, PUBLIC)

TABLE_PATH = Path(__file__).with_name("route_access.json")
# What an account may do through one connection (mcp_catalog.PERM_RANK), lightest first.
LEVELS = ("readonly", "safe", "full")

# ---- the declared kinds (2026-12-20, Javis Business v4) ----
# What an account may do with the customer chats of one channel account (Chatbot page, inbox_find / inbox_reply),
# lightest first.
INBOX_LEVELS = ("view", "reply")
# What background work an account may create, lightest first: a reminder runs once at a set time, a loop repeats.
BACKGROUND_LEVELS = ("reminder", "loop")
# What an account may hand outside the install: a share link (/s/<token>/) or an exported file.
SHARE_WHATS = ("link", "export")
# The kinds a provider is asked only when it declared them, and what the core answers for a kind it did not declare.
# Each fallback is what an account could do before the kind existed, so an older provider changes nothing:
#   inbox       ""     no customer chat (accounts had no inbox access)
#   background  ""     no reminder or loop (accounts had no tool that creates one)
#   share       False  no link, no export (those routes were owner-only)
#   spend       None   no daily limit (no spend was counted, so nothing stopped a chat)
#   agent            False  no agent or workflow of a shared brain (accounts had none, 2026-12-22)
#   channel_account  False  no bot of a channel account to edit (accounts edited no bot, 2026-12-22)
#   ai_account       False  no account of anyone else (2026-12-22, ai_accounts.py): an account may still use the
#                           OWNER's AI accounts, as it always could; only an account someone else signed in is refused,
#                           and nobody but the owner signs one in
#   brain_admin      False  nobody sets up a brain but the owner (2026-12-30, brain_admin.py)
#   member_task      False  no task list for people, nobody sees or gives them tasks (2026-12-31, member_tasks.py)
#   team             None   no answer (2026-12-31): the core's own rule of the Team page stands (team_people.rights)
#   view_as          False  nobody but the owner uses Javis as someone else sees it (2026-12-31, account_view.py)
DECLARED_KINDS = ("inbox", "background", "share", "spend", "agent", "channel_account", "ai_account", "brain_admin",
                  "member_task", "team", "view_as")
FALLBACKS = {"inbox": "", "background": "", "share": False, "spend": None, "agent": False, "channel_account": False,
             "ai_account": False, "brain_admin": False, "member_task": False, "team": None, "view_as": False}
# What an account may do in one team of the Team page (2026-12-31, the "team" question). "enter" reads the chat from
# when the person joined, the jobs' progress and the files; "send" writes; "files" sends pictures and files; "agents"
# calls the team's AI coworkers by @, which then answer with the caller's own rights; "people" puts people in and takes
# them out; "chat" takes down other people's messages; "manage" changes the team itself (name, picture, AI coworkers,
# archive, delete).
TEAM_ACTIONS = ("enter", "send", "files", "agents", "people", "chat", "manage")
# Who a person is in a team, for the badge next to the name. Never a right of its own.
TEAM_ROLES = ("lead", "member")
# The agent question (2026-12-22): what an account does with an agent or a workflow of a brain. "use" is chatting with
# an agent or handing it a task, and running a workflow or reading its runs; "edit" creates or changes one; "delete"
# removes one; "share" puts one of the account's own into a team.
AGENT_WHATS = ("agent", "workflow")
AGENT_ACTIONS = ("use", "edit", "delete", "share")
# The channel account question (2026-12-22): "manage" is editing the bot that answers on a channel account.
CHANNEL_ACCOUNT_ACTIONS = ("manage",)
# What an account may do with an AI account of the Models page (ai_accounts.py): run a turn on it, or sign in one of
# its own.
AI_ACCOUNT_ACTIONS = ("use", "add")
# The task question (2026-12-31, member_tasks.py): "own" is having a task list of one's own; "view" is seeing the tasks of
# another person, or every task given in a team; "give" is giving a task to another person, or to the people of a team.
MEMBER_TASK_ACTIONS = ("own", "view", "give")
# spend_state: a day's spend at or above this share of the limit warns; at or above the limit, stops.
SPEND_OK, SPEND_WARN, SPEND_STOP = "ok", "warn", "stop"
SPEND_WARN_RATIO = 0.8
SOCKET, MOUNT = "WS", "MOUNT"            # the "method" of a WebSocket route and of a mounted app in a table key
_SKIP_METHODS = ("HEAD", "OPTIONS")      # follow GET, and CORS preflight: never declared on their own

_lock = threading.Lock()
_table: Optional[dict] = None
# The provider slot as one tuple (fn, name, declared kinds), replaced in one assignment under _lock, so a reader that
# takes one snapshot never pairs one provider's fn with another install's kinds.
_EMPTY_SLOT: tuple = (None, "", frozenset())
_slot: tuple = _EMPTY_SLOT
_loader: Optional[Callable[[], None]] = None   # loads the plugins that may fill the slot (plugins_host)
_loading = threading.local()


def route_key(method, template) -> str:
    return f"{str(method or '').upper()} {template}"


def load_table(path=None) -> dict:
    """{route key: class} as declared. A file that is missing or unreadable gives {}, so every route is "owner"."""
    try:
        data = json.loads(Path(path or TABLE_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"[access] cannot read {Path(path or TABLE_PATH).name}: {e}", file=sys.stderr)
        return {}
    return {str(k): str(v) for k, v in data.items() if str(v) in CLASSES} if isinstance(data, dict) else {}


def table() -> dict:
    global _table
    if _table is None:
        with _lock:
            if _table is None:
                _table = load_table()
    return _table


def forget_table() -> None:
    global _table
    with _lock:
        _table = None


def route_class(method, template) -> str:
    """The declared class of a route, "owner" when it has none."""
    m = str(method or "").upper()
    if m == "HEAD":
        m = "GET"
    return table().get(route_key(m, template), OWNER)


# ---- the provider slot ----

def _clean_kinds(kinds) -> frozenset:
    """The declared kinds as a set of names. None or empty declares nothing. A single string declares that one kind
    (never read letter by letter). A name this core does not know (outside DECLARED_KINDS) is kept, for a newer core,
    with one warning: it is usually a typo, and the kind it meant then gets its fallback. Bytes, or an entry that is
    not a non-empty string, raise TypeError."""
    if kinds is None:
        return frozenset()
    if isinstance(kinds, str):
        kinds = [kinds]
    if isinstance(kinds, (bytes, bytearray)):
        raise TypeError("kinds must be a list of kind names")
    out = set()
    for k in kinds:
        if not isinstance(k, str) or not k.strip():
            raise TypeError(f"a declared kind must be a non-empty string, not {k!r}")
        out.add(k.strip())
    unknown = sorted(out - set(DECLARED_KINDS))
    if unknown:
        print(f"[access] declared kinds this Javis does not know (kept, never asked here): {', '.join(unknown)}",
              file=sys.stderr)
    return frozenset(out)


def set_provider(fn: Callable[[dict], bool], name: str = "", kinds=None) -> None:
    """Install the permission provider. There is one slot: the same name may install again (a plugin is loaded once
    per brain), another name is refused while the slot is taken.

    `kinds` lists the question kinds of DECLARED_KINDS the provider answers. Those it leaves out get their FALLBACKS
    answer without asking it. Declaring changes nothing for the older kinds, which are always asked. Installing again
    replaces the declared set."""
    global _slot
    if not callable(fn):
        raise TypeError("a permission provider must be callable")
    declared = _clean_kinds(kinds)
    name = str(name or getattr(fn, "__module__", "") or "provider")
    with _lock:
        held, holder, _kinds = _slot
        if held is not None and holder != name:
            raise ValueError(f"a permission provider is already installed by {holder!r}")
        _slot = (fn, name, declared)


def clear_provider(name: str = "") -> bool:
    """Empty the slot. With a name, only when that name holds it. Returns True when the slot was emptied."""
    global _slot
    with _lock:
        held, holder, _kinds = _slot
        if name and holder != str(name):
            return False
        _slot = _EMPTY_SLOT
    return held is not None


def provider_name() -> str:
    return _slot[1]


def provider_kinds() -> frozenset:
    """The question kinds the installed provider declared (`set_provider(..., kinds=...)`), as it gave them. Empty
    with no provider or a provider that declared nothing. Does not load plugins: ask any question first for that."""
    fn, _name, kinds = _slot
    return kinds if fn is not None else frozenset()


def provider_active() -> bool:
    """Is a permission provider installed now (plugins loaded first, as for any question). The daily install count
    (install_ping.py) sends this one boolean to tell a free install from a paid one. Never raises."""
    try:
        return _current_provider() is not None
    except Exception:  # noqa: BLE001
        return False


def set_loader(fn: Optional[Callable[[], None]]) -> None:
    """Install what loads the plugins before an empty slot is believed. plugins_host installs it on import."""
    global _loader
    _loader = fn


def _current_provider() -> Optional[Callable[[dict], bool]]:
    """The provider, after making sure the plugins that could install one have been loaded (see _current_slot)."""
    return _current_slot()[0]


def _current_slot() -> tuple:
    """The provider slot (fn, name, declared kinds) as one snapshot, after making sure the plugins that could install
    a provider have been loaded.

    Plugins load lazily, so right after a start or a pack update the slot is empty although a provider is installed:
    an empty slot read too early would answer "paused" to a correct sign-in. Loading also drops a provider whose
    plugin is no longer loaded (turned off, removed, refused). A load already running on this thread (a plugin's
    `register` asking a question) is not started again; the slot is read as it is."""
    fn = _loader
    if fn is not None and not getattr(_loading, "busy", False):
        _loading.busy = True
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - a failed load leaves the slot as it is
            print(f"[access] loading plugins failed: {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            _loading.busy = False
    return _slot


def account_open(user_id) -> bool:
    """May this account act at all right now: sign in, or have its queued work started.

    The owner always. Another account only while it exists, is active (accounts.py), and a permission provider is
    installed: with the provider gone nobody can say what the account may do, so it does nothing until the provider
    is back. Nothing is deleted meanwhile; the account, its sessions and its work wait.

    `user_id` is an account id, as `identity.created_by` returns it for a stored row. An empty or malformed id is
    nobody's and is refused. Never raises."""
    try:
        user_id = identity.clean_user_id(user_id)
        if user_id == identity.OWNER_ID:
            return True
        if not user_id or _current_provider() is None:
            return False
        import accounts
        return accounts.usable(user_id)
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether an account is open, answering no: {type(e).__name__}: {e}", file=sys.stderr)
        return False


# ---- a view: the narrower of the account looked at and its viewer (2026-12-31, account_view.py) ----

def _lower(levels):
    """The lighter of two answers out of `levels`, "" being none."""
    def join(a, b):
        return min((a, b), key=lambda v: levels.index(v) if v in levels else -1)
    return join


def _both(a, b) -> bool:
    return a is True and b is True


def _least(a, b):
    """The lower of two spend limits, None being no limit."""
    return b if a is None else a if b is None else min(a, b)


def _account_of(who) -> str:
    return who.user_id if isinstance(who, identity.Principal) else identity.clean_user_id(who)


def _held_turn(uid, viewer) -> str:
    """How a turn running for `uid` is held besides its rights: "person" for a turn in a view of a real person, "test"
    for any turn of a test account, "" for every other turn and outside one (a request: account_view.ROUTES decides
    there what may be changed, and the page shows what the account itself would see)."""
    if not uid or not isinstance(turn_context.current(), dict) or identity.acting_user() != uid:
        return ""
    import accounts
    if accounts.is_test(uid):
        return "test"
    return "person" if viewer else ""


def _own_brain_shown(uid, viewer, brain, *_a) -> bool:
    """The Sub Brain of the person looked at is part of their screen, so whoever may look at the screen reads it there:
    nobody else's, and only inside the view (the brain stays closed to that viewer everywhere else)."""
    return bool(uid) and _claim(str(brain or "")) == uid and view_allowed(viewer, uid)


def _in_view(none, join, caps=None, shown=None):
    """Wrap a question about one account so that it also holds for a view of that account. `none`: the answer when
    something fails. `join(theirs, viewers)`: the narrower of two answers. `caps`: {"person": fn, "test": fn}, what is
    left of an answer in a turn held that way (`_held_turn`), called with (answer, *the arguments of the question).
    `shown(uid, viewer, *arguments)`: True for what belongs to the person's own screen, which the view alone opens."""
    def wrap(fn):
        @functools.wraps(fn)
        def asked(who, /, *args, **about):
            answer = fn(who, *args, **about)
            uid = _account_of(who)
            if uid == identity.OWNER_ID:
                return answer
            try:
                viewer = who.viewer if isinstance(who, identity.Principal) and who.viewer else identity.viewer_of(uid)
                cap = (caps or {}).get(_held_turn(uid, viewer)) if caps else None
                if cap is not None:
                    answer = cap(answer, *args)
                if viewer and viewer != identity.OWNER_ID and not (shown and answer and shown(uid, viewer, *args)):
                    theirs = identity.user(viewer, who.via) if isinstance(who, identity.Principal) else viewer
                    answer = join(answer, fn(theirs, *args, **about))
                return answer
            except Exception as e:  # noqa: BLE001 - in doubt, nothing
                print(f"[access] cannot tell what a view may do, answering none: {type(e).__name__}: {e}",
                      file=sys.stderr)
                return none() if callable(none) else none
        return asked
    return wrap


def _no(*_a):
    return False


def _nothing(*_a):
    return ""


@_in_view(False, _both)
def allowed(principal, need: str, /, **about) -> bool:
    """May `principal` do something of class `need`. `about` describes it for the provider: kind ("route",
    "socket"...), method, path, template, brain.

    Never raises. Anything unexpected is a no."""
    try:
        if need == PUBLIC:
            return True
        if not isinstance(principal, identity.Principal) or not principal.known:
            return False
        if principal.is_owner:
            return True
        if need not in (ADMIN, MEMBER, PLUGIN):       # "owner", or a class this version does not know
            return False
        ask = _current_provider()
        if ask is None:
            return False
        question = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": need}
        question.update({k: v for k, v in about.items() if k not in question})
        return ask(question) is True
    except Exception as e:  # noqa: BLE001 - a broken provider must not open anything
        print(f"[access] {_slot[1] or 'provider'} failed, answering no: {type(e).__name__}: {e}", file=sys.stderr)
        return False


@_in_view("", _lower(LEVELS), {"person": lambda a, *_: _lower(LEVELS)(a, "readonly"),
                               "test": lambda a, *_: _lower(LEVELS)(a, "safe")})
def connection_level(user_id, connection_id, /, **about) -> str:
    """The most an account may do through one connection: one of LEVELS, or "" when the connection is not there for
    it at all.

    The owner: "full" (the connection's own level and the mode of the turn still apply on top of this). Another
    account: the highest level the provider says yes to. The provider is asked the same kind of question as for a
    route, from the top level down: {"need": "member", "kind": "connection", "connection": id, "level": level}.
    An account that is not open, no provider, a provider that raises: "". Never raises."""
    try:
        principal = identity.user(user_id)
        if principal.is_owner:
            return LEVELS[-1]
        connection_id = str(connection_id or "")
        if not principal.known or not connection_id:
            return ""
        # The provider is looked up once for all three levels (the hub asks this for every call and every listed
        # connection), and the same checks as `account_open` and `allowed` are made against it.
        ask = _current_provider()
        if ask is None:
            return ""
        import accounts
        if not accounts.usable(principal.user_id):
            return ""
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "connection", "connection": connection_id}
        extra = {k: v for k, v in about.items() if k not in base and k != "level"}
        for level in reversed(LEVELS):
            if ask({**extra, **base, "level": level}) is True:
                return level
        return ""
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell a connection level, answering none: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


def _own_sub_brain(user_id, brain) -> bool:
    """Is `brain` (a name of the brain list) the own Sub Brain of this active account (own_sub_brain.py)."""
    try:
        import own_sub_brain
        return own_sub_brain.is_own(user_id, brain)
    except Exception as e:  # noqa: BLE001 - in doubt, not its own
        print(f"[access] cannot tell whose Sub Brain this is, answering no: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def _claim(brain) -> str:
    """Whose private Sub Brain the brain named `brain` is (own_sub_brain.claimed_by_name, 2026-12-20): an account id,
    own_sub_brain.UNREADABLE when it cannot be checked, "" for any other brain. Raises in doubt: the callers answer
    no."""
    import own_sub_brain
    return own_sub_brain.claimed_by_name(brain)


def _ask_brain(principal, brain, kind, about) -> bool:
    """Ask the provider one brain question (`kind` "brain", "brain_write" or "brain_admin") about a brain nobody claims.
    The question carries `brain_kind` ("main" or "sub") and `sub_brain_of`, reserved and always "" here: a claimed brain
    is refused before any question is built."""
    ask = _current_provider()
    if ask is None:
        return False
    import accounts
    if not accounts.usable(principal.user_id):
        return False
    import own_sub_brain
    base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
            "kind": kind, "brain": brain, "brain_kind": own_sub_brain.kind_of_name(brain), "sub_brain_of": ""}
    return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True


@_in_view(False, _both, shown=_own_brain_shown)
def brain_allowed(user_id, brain, /, **about) -> bool:
    """May an account open this brain in its chat (and so read it: every read path of an account asks this).

    The owner: always. The account's own Sub Brain (own_sub_brain.py, 2026-12-18): yes while the account is open
    (account_open: active, and a provider installed), without asking the provider for a grant. A brain that is (or was)
    someone's private Sub Brain, or whose ownership cannot be checked (own_sub_brain.claimed_by_name): no for every
    other account, whatever the provider would answer, and the provider is not even asked (privacy rule, 2026-12-20).
    Any other brain: only an open account the provider says yes to, asked {"need": "member", "kind": "brain",
    "brain": <the brain folder's name>, "brain_kind": "main" | "sub", "sub_brain_of": ""}. No provider, an account that
    is not open, a provider that raises: no. Never raises."""
    try:
        principal = identity.user(user_id)
        if principal.is_owner:
            return True
        brain = str(brain or "")
        if not principal.known or not brain:
            return False
        # Every answer for an account starts with "is it open" (D12): no provider installed, a lock or a removal closes
        # its own Sub Brain too.
        if not account_open(principal.user_id):
            return False
        claim = _claim(brain)
        if claim:
            return claim == principal.user_id and _own_sub_brain(principal.user_id, brain)
        return _ask_brain(principal, brain, "brain", about)
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a brain is granted, answering no: {type(e).__name__}: {e}", file=sys.stderr)
        return False


@_in_view(False, _both, {"person": _no}, shown=_own_brain_shown)
def brain_writable(user_id, brain, /, **about) -> bool:
    """May an account WRITE into this brain from its chat (2026-12-15, D11). Opening a brain (`brain_allowed`) gives
    reading only: writing is a question of its own, so a provider that only knows which brains a person may open never
    lets them write by accident.

    The owner: always. Another account: only an open account that may still open the brain (the provider's "brain"
    question, so taking opening away also stops writing) and that the provider says yes to, asked
    {"need": "member", "kind": "brain_write", "brain": <the brain's name in the list>, "brain_kind": "main" | "sub",
    "sub_brain_of": ""}. A provider gives it to whoever may write there (an admin of a shared brain). No provider, an
    account that is not open, a provider that raises: no. Never raises.

    An account's own Sub Brain (own_sub_brain.py) is decided here, not by the provider: its account writes there while
    it is open (account_open, so only while a provider is installed), and no other account ever does, nor reads it
    (2026-12-20), whatever the provider answers."""
    try:
        principal = identity.user(user_id)
        if principal.is_owner:
            return True
        brain = str(brain or "")
        if not principal.known or not brain:
            return False
        if not account_open(principal.user_id):     # D12: no provider, no write, own Sub Brain included
            return False
        claim = _claim(brain)
        if claim:
            return claim == principal.user_id and _own_sub_brain(principal.user_id, brain)
        return _ask_brain(principal, brain, "brain", about) and _ask_brain(principal, brain, "brain_write", about)
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a brain may be written, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


@_in_view(False, _both)
def channel_allowed(user_id, channel, /, **about) -> bool:
    """May an account talk to Javis through the owner's bot on this channel ("telegram", "zalo") from its own linked
    chat (2026-12-16, D6). Yes means its messages there run exactly as its dashboard chat does, with its own brains,
    grants and model: the switch says whether, never how much.

    The owner: always. Another account: only an open account the provider says yes to, asked
    {"need": "member", "kind": "channel", "channel": <channel>}. No provider, an account that is not open, a provider
    that raises: no. Never raises. Asked at every message, so turning it off stops the chat at once."""
    try:
        principal = identity.user(user_id)
        if principal.is_owner:
            return True
        channel = str(channel or "")
        if not principal.known or not channel:
            return False
        ask = _current_provider()
        if ask is None:
            return False
        import accounts
        if not accounts.usable(principal.user_id):
            return False
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "channel", "channel": channel}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a channel is granted, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


@_in_view(False, _both)
def model_allowed(user_id, provider, model, /, **about) -> bool:
    """May an account pick this engine and model as its own main model (2026-12-15, D7). A turn on it spends the
    owner's key or personal plan, so the owner grants it: without a yes the account runs on the install's choice.

    The owner: always. Another account: only an open account the provider says yes to, asked
    {"need": "member", "kind": "model", "provider": <engine id>, "model": <model id, "" for the engine's default>}.
    No provider, an account that is not open, a provider that raises: no. Never raises."""
    try:
        principal = identity.user(user_id)
        if principal.is_owner:
            return True
        provider = str(provider or "")
        if not principal.known or not provider:
            return False
        ask = _current_provider()
        if ask is None:
            return False
        import accounts
        if not accounts.usable(principal.user_id):
            return False
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "model", "provider": provider, "model": str(model or "")}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a model is granted, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


def models_allowed(user_id, provider, models, /):
    """`model_allowed` for a list of one engine's models: yields the ones the account may pick, in their order. The
    provider and the account are looked up once and each model is still asked by itself, so a catalog of hundreds
    (OpenRouter) does not cost hundreds of look-ups. In a view, only what the viewer may pick too. Never raises."""
    viewer = identity.viewer_of(user_id)
    if viewer and viewer != identity.OWNER_ID:
        models = list(models)
        both = set(_models_allowed(viewer, provider, models))
        models = [m for m in models if m in both]
    yield from _models_allowed(user_id, provider, models)


def _models_allowed(user_id, provider, models):
    try:
        principal, provider = identity.user(user_id), str(provider or "")
        if principal.is_owner:
            yield from models
            return
        if not principal.known or not provider:
            return
        ask = _current_provider()
        if ask is None:
            return
        import accounts
        if not accounts.usable(principal.user_id):
            return
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "model", "provider": provider}
        for model in models:
            if ask({**base, "model": str(model or "")}) is True:
                yield model
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell which models are granted, answering no: {type(e).__name__}: {e}", file=sys.stderr)


@_in_view(False, _both, {"person": _no})
def engine_allowed(user_id, engine, /, **about) -> bool:
    """May an account's turns use Grok Build's or Antigravity's own tools (2026-12-17, D8; engine_grants.py). Without
    a yes the engine still answers that account, held as before: Grok with no tools, Antigravity tripped at its first
    step of its own.

    The owner: always. Another account: only an open account the provider says yes to, asked
    {"need": "member", "kind": "engine", "engine": <"grok-cli" or "antigravity-cli">}. No provider, an account that is
    not open, a provider that raises: no. Never raises."""
    try:
        principal = identity.user(user_id)
        if principal.is_owner:
            return True
        engine = str(engine or "")
        if not principal.known or not engine:
            return False
        ask = _current_provider()
        if ask is None:
            return False
        import accounts
        if not accounts.usable(principal.user_id):
            return False
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "engine", "engine": engine}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether an engine's own tools are granted, answering no: {type(e).__name__}: "
              f"{e}", file=sys.stderr)
        return False


# ---- the declared kinds ----
# Each helper below answers one question of DECLARED_KINDS. The owner gets the most there is. NOBODY, a closed account
# (locked, removed) and every account while no provider is installed (D12) get nothing. An open account gets the
# provider's answer when the provider declared the kind, else the kind's FALLBACKS answer without the provider being
# asked. A provider that raises gives the safe answer of its kind. The places that enforce them come with the features
# (v4 tasks C3 to C8); `background_level` is enforced by account_background.py (C7).

def _principal(who) -> "identity.Principal":
    """An account id or an identity.Principal, as a clean principal (an invalid id is NOBODY)."""
    if isinstance(who, identity.Principal):
        return identity.user(who.user_id, who.via)
    return identity.user(who)


def _declared_provider(principal, kind):
    """(ask, declared) for a question of `kind` about an account that is not the owner. `ask` is None when the account
    gets nothing: no provider is installed (D12), or the account is not open. `declared` says whether the provider
    declared `kind`; when it did not, the caller answers FALLBACKS[kind] and does not ask. Both come from one snapshot of
    the slot."""
    ask, _name, kinds = _current_slot()
    if ask is None:
        return None, False
    import accounts
    if not accounts.usable(principal.user_id):
        return None, False
    return ask, kind in kinds


def _ask_levels(principal, ask, kind, levels, fields, about) -> str:
    """The highest of `levels` the provider says yes to, asked from the top down as connection_level does."""
    base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
            "kind": kind, **fields}
    extra = {k: v for k, v in about.items() if k not in base and k != "level"}
    for level in reversed(levels):
        if ask({**extra, **base, "level": level}) is True:
            return level
    return ""


@_in_view("", _lower(INBOX_LEVELS), {"person": lambda a, *_: _lower(INBOX_LEVELS)(a, "view"),
                                     "test": lambda a, *_: _lower(INBOX_LEVELS)(a, "view")})
def inbox_level(who, channel_account_id, /, **about) -> str:
    """What an account may do with the customer chats of one channel account (a bot account on the Chatbot page):
    "reply" (read and answer), "view" (read only), or "" (not there for it at all).

    `channel_account_id` is the id of the channel account in the customer inbox store (conversations.py, table
    `channel_accounts`), of the form "<channel>:<external_account_id>", for example "telegram:123456". The question's
    `channel_account` key carries it as is.

    An empty id: "" for everyone, the owner included (checked before the owner shortcut). The owner: "reply". Another
    open account: the highest level the provider says yes to, asked from the top down
    {"need": "member", "kind": "inbox", "channel_account": <id>, "level": "reply" | "view"}, when the provider declared
    "inbox"; "" when it did not (FALLBACKS). NOBODY, a closed account, no provider, a provider that raises: "".
    Never raises."""
    try:
        principal = _principal(who)
        channel_account_id = str(channel_account_id or "")
        if not channel_account_id:
            return ""
        if principal.is_owner:
            return INBOX_LEVELS[-1]
        if not principal.known:
            return ""
        ask, declared = _declared_provider(principal, "inbox")
        if ask is None:
            return ""
        if not declared:
            return FALLBACKS["inbox"]
        return _ask_levels(principal, ask, "inbox", INBOX_LEVELS, {"channel_account": channel_account_id}, about)
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell an inbox level, answering none: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


def _views_only(got, *_a) -> dict:
    return {cid: "view" for cid in got}


def _lower_each(a, b) -> dict:
    return {cid: _lower(INBOX_LEVELS)(level, b[cid]) for cid, level in a.items() if cid in b}


@_in_view(dict, _lower_each, {"person": _views_only, "test": _views_only})
def inbox_levels(who, channel_account_ids, /, **about) -> dict:
    """`inbox_level` for many channel accounts at once: {channel_account_id: "reply" | "view"} for those that have a
    level, the others left out. The checks about the account (owner, open, provider installed, "inbox" declared) are
    made once rather than once per channel account; the provider is still asked per channel account, from the top
    down, exactly as `inbox_level` asks. Empty ids are skipped. Never raises: anything unexpected is {} (or no level
    for the one channel account whose question failed)."""
    try:
        principal = _principal(who)
        ids = []
        for raw in channel_account_ids or ():
            cid = str(raw or "")
            if cid and cid not in ids:
                ids.append(cid)
        if principal.is_owner:
            return {cid: INBOX_LEVELS[-1] for cid in ids}
        if not principal.known or not ids:
            return {}
        ask, declared = _declared_provider(principal, "inbox")
        if ask is None or not declared:
            return {}           # FALLBACKS["inbox"] is "" for every channel account
        out = {}
        for cid in ids:
            try:
                level = _ask_levels(principal, ask, "inbox", INBOX_LEVELS, {"channel_account": cid}, about)
            except Exception as e:  # noqa: BLE001 - one failed question leaves that channel account out
                print(f"[access] cannot tell an inbox level, answering none: {type(e).__name__}: {e}", file=sys.stderr)
                level = ""
            if level:
                out[cid] = level
        return out
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell inbox levels, answering none: {type(e).__name__}: {e}", file=sys.stderr)
        return {}


@_in_view("", _lower(BACKGROUND_LEVELS), {"person": _nothing})
def background_level(who, /, **about) -> str:
    """What background work an account may create: "loop" (loops and reminders), "reminder" (reminders only), or ""
    (none).

    The owner: "loop". Another open account: the highest level the provider says yes to, asked from the top down
    {"need": "member", "kind": "background", "level": "loop" | "reminder"}, when the provider declared "background";
    "" when it did not (FALLBACKS). NOBODY, a closed account, no provider, a provider that raises: "". Never raises.

    Enforced by account_background.py (C7, 2026-12-20): "reminder" opens `javis_task` (one-off jobs) and reminders of
    `javis_schedule` in the account's turn, "loop" also loops in its own Sub Brain; every run of that work checks the
    level again. A queued Kanban job of an account also waits while a provider that declared this kind gives it ""
    (tasks._account_hold_reason); a provider that did not declare it changes nothing for jobs."""
    try:
        principal = _principal(who)
        if principal.is_owner:
            return BACKGROUND_LEVELS[-1]
        if not principal.known:
            return ""
        ask, declared = _declared_provider(principal, "background")
        if ask is None:
            return ""
        if not declared:
            return FALLBACKS["background"]
        return _ask_levels(principal, ask, "background", BACKGROUND_LEVELS, {}, about)
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell a background level, answering none: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


@_in_view(False, _both, {"person": _no})
def share_allowed(who, what, /, **about) -> bool:
    """May an account hand something outside the install: `what` is "link" (a share link) or "export" (a file it takes
    away). One kind, "share", with the field `what`, so a provider declares sharing once.

    A `what` outside SHARE_WHATS: no for everyone, the owner included (checked before the owner shortcut). The owner:
    yes. Another open account: only when the provider declared "share" and says yes to
    {"need": "member", "kind": "share", "what": "link" | "export"}; no when it did not declare it (FALLBACKS). NOBODY,
    a closed account, no provider, a provider that raises: no. Never raises."""
    try:
        principal = _principal(who)
        what = str(what or "")
        if what not in SHARE_WHATS:
            return False
        if principal.is_owner:
            return True
        if not principal.known:
            return False
        ask, declared = _declared_provider(principal, "share")
        if ask is None:
            return False
        if not declared:
            return FALLBACKS["share"]
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "share", "what": what}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether sharing is granted, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


def _spend_answer(value) -> Optional[float]:
    """A provider's answer to the spend question as a limit. True or infinity: no limit (None). A finite real number
    at or above zero (int, float, Decimal, Fraction, numpy number...): that many USD a day, so 1 is one dollar while
    True is no limit. Anything else (False, None, text, a negative number, NaN, a number too big for a float): 0.0,
    nothing may be spent, so a provider that forgets to return reads as a stop, never as no limit."""
    if value is True:
        return None
    if isinstance(value, (bool, str, bytes)) or not isinstance(value, (numbers.Real, decimal.Decimal)):
        return 0.0
    try:
        v = float(value)
    except (OverflowError, ValueError, TypeError, ArithmeticError):
        return 0.0
    if math.isnan(v) or v < 0:
        return 0.0
    if math.isinf(v):
        # Infinity means no limit; a finite Decimal too big for a float also turns into inf here: that is an
        # overflow, and fails closed like an int too big for a float.
        if isinstance(value, decimal.Decimal) and not value.is_infinite():
            return 0.0
        return None
    return v


@_in_view(0.0, _least)
def spend_limit(who, /, **about) -> Optional[float]:
    """How many USD a day an account's turns may spend of the owner's keys, or None for no limit. Only the protocol:
    the spend is counted elsewhere (v4 task C3), which then compares it with spend_state.

    The owner: None. Another open account: when the provider declared "spend", its answer to
    {"need": "member", "kind": "spend"} (a number: that limit; True: none; anything else: 0.0, see _spend_answer);
    when it did not, None (FALLBACKS), so a provider written before this kind never stops a chat. NOBODY, a closed
    account, no provider: 0.0 (such an account runs no turn anyway). A provider that declared "spend" and raises: 0.0.
    An error inside the core: 0.0 when the provider declared "spend", else None. Never raises."""
    declared = None
    try:
        principal = _principal(who)
        if principal.is_owner:
            return None
        if not principal.known:
            return 0.0
        ask, declared = _declared_provider(principal, "spend")
        if ask is None:
            return 0.0
        if not declared:
            return FALLBACKS["spend"]
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "spend"}
        return _spend_answer(ask({**{k: v for k, v in about.items() if k not in base}, **base}))
    except Exception as e:  # noqa: BLE001
        # The declaration this call already read, else one snapshot of the slot: never one provider's fn with
        # another install's kinds.
        stop = declared if declared is not None else "spend" in provider_kinds()
        print(f"[access] cannot tell a spend limit, answering {'0' if stop else 'no limit'}: {type(e).__name__}: {e}",
              file=sys.stderr)
        return 0.0 if stop else None


def spend_verdict(limit, spent_today) -> str:
    """SPEND_OK, SPEND_WARN or SPEND_STOP for a day's spend against a limit (None: no limit, always ok). At or above
    the limit stops, so a limit of 0 stops at once; at or above SPEND_WARN_RATIO of it warns. A spend that is not a
    number, or NaN, stops when there is a limit: it cannot be told to be under it. A negative spend counts as 0."""
    if limit is None:
        return SPEND_OK
    try:
        spent = float(spent_today)
        lim = float(limit)
    except (TypeError, ValueError, OverflowError):
        return SPEND_STOP
    if math.isnan(spent) or math.isnan(lim):
        return SPEND_STOP
    spent = max(spent, 0.0)
    if spent >= lim:
        return SPEND_STOP
    if spent >= lim * SPEND_WARN_RATIO:
        return SPEND_WARN
    return SPEND_OK


def spend_state(who, spent_today, /, **about) -> str:
    """spend_verdict of an account's spend so far today against its spend_limit. Never raises."""
    try:
        return spend_verdict(spend_limit(who, **about), spent_today)
    except Exception as e:  # noqa: BLE001 - spend_limit never raises; this guards spend_verdict
        print(f"[access] cannot tell a spend state, answering stop: {type(e).__name__}: {e}", file=sys.stderr)
        return SPEND_STOP


def ai_account_allowed(who, action, /, **fields) -> bool:
    """`_ai_account_allowed`, and in a view never an AI account the person looked at signed in themselves, nor a sign-in
    in their name: those are theirs alone (2026-12-31)."""
    uid = _account_of(who)
    viewer = who.viewer if isinstance(who, identity.Principal) and who.viewer else identity.viewer_of(uid)
    if viewer and (str(action or "") != "use" or identity.clean_user_id(fields.get("holder")) in ("", uid)):
        return False
    return _ai_account_allowed(who, action, **fields)


@_in_view(False, _both)
def _ai_account_allowed(who, action, /, **fields) -> bool:
    """May an account use one AI account of the Models page (`action` "use"), or sign in one of its own ("add")
    (2026-12-22, ai_accounts.py). One kind, "ai_account", with the field `action`.

    "use" names the account: `provider` (the card, "anthropic-cli", "openrouter"...), `account` (its id on the card,
    "main" or "acc_<hex>"), `holder` (the account that signed it in, "owner" for the owner's) and `added_at` (a number
    above 0 that names this one sign-in; a new sign-in under a reused id gets a new one). "add" names `provider`.

    The owner: "add" yes; "use" of its own accounts yes, of an account someone else holds only when the provider
    declared "ai_account" and says yes (asked with user_id "owner"), and while that holder is open. Another open
    account: when the provider declared "ai_account", its answer to {"need": "member", "kind": "ai_account",
    "action": ..., <the fields>}; when it did not, the owner's accounts as before (yes) and nothing else (FALLBACKS).
    An account held by someone who is not open (locked, removed) is nobody's to use. NOBODY, a closed account, no
    provider, a provider that raises, an unknown action or missing fields: no. Never raises."""
    try:
        action = str(action or "")
        provider = str(fields.get("provider") or "")
        if action not in AI_ACCOUNT_ACTIONS or not provider:
            return False
        holder = ""
        if action == "use":
            holder = identity.clean_user_id(fields.get("holder"))
            if not holder or not str(fields.get("account") or ""):
                return False
        principal = _principal(who)
        if not principal.known:
            return False
        import accounts
        if holder and holder != identity.OWNER_ID and not accounts.usable(holder):
            return False
        if principal.is_owner:
            if action == "add" or holder == identity.OWNER_ID:
                return True
            ask, _name, kinds = _current_slot()
            if ask is None or "ai_account" not in kinds:
                return False
        else:
            ask, declared = _declared_provider(principal, "ai_account")
            if ask is None:
                return False
            if not declared:
                return action == "use" and holder == identity.OWNER_ID
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "ai_account", "action": action, "provider": provider}
        if action == "use":
            base.update(account=str(fields.get("account") or ""), holder=holder, added_at=fields.get("added_at"))
        return ask({**{k: v for k, v in fields.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether an AI account may be used, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


@_in_view(False, _both, {"person": lambda a, what, action, *_: a if action == "use" else False})
def agent_allowed(who, what, action, brain, item="", /, **about) -> bool:
    """May an account do `action` ("use", "edit", "delete", "share") with an agent or a workflow (`what` "agent" or
    "workflow") of the brain named `brain` (its entry in the brain list), the item being `item` (its slug, "" for any
    or a new one). Since 2026-12-22.

    A `what` or `action` outside AGENT_WHATS, AGENT_ACTIONS, or no brain: no for everyone, the owner included (checked
    before the owner shortcut). The owner: yes. NOBODY, a closed account, no provider: no. When the provider did not
    declare "agent": no (FALLBACKS), for the account's own Sub Brain too, so an older provider changes nothing.
    Otherwise:
    - the account's own Sub Brain (own_sub_brain.py, D11): "use", "edit" and "delete" are its own, yes without asking;
      "share" (putting one of its own into a team) is asked;
    - a brain someone else claims as private, or whose claim cannot be checked: no, never asked;
    - any other brain: only one the account may open (`brain_allowed`), and only when the provider says yes to
      {"need": "member", "kind": "agent", "what", "action", "brain", "brain_kind": "main" | "sub", "item"}.
    A provider that raises: no. Never raises."""
    try:
        principal = _principal(who)
        what, action, brain = str(what or ""), str(action or ""), str(brain or "")
        if what not in AGENT_WHATS or action not in AGENT_ACTIONS or not brain:
            return False
        if principal.is_owner:
            return True
        if not principal.known:
            return False
        ask, declared = _declared_provider(principal, "agent")
        if ask is None or not declared:
            return False
        if not account_open(principal.user_id):
            return False
        claim = _claim(brain)
        if claim:
            if claim != principal.user_id or not _own_sub_brain(principal.user_id, brain):
                return False
            if action != "share":
                return True
        elif not brain_allowed(principal.user_id, brain):
            return False
        import own_sub_brain
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "agent", "what": what, "action": action, "brain": brain,
                "brain_kind": own_sub_brain.kind_of_name(brain), "item": str(item or "")}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether an agent is granted, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


@_in_view(False, _both, {"person": _no, "test": _no})
def channel_account_allowed(who, channel_account_id, action="manage", /, **about) -> bool:
    """May an account edit the bot that answers on one channel account (its settings and the partner that answers,
    from the Chatbot page or a tool). `channel_account_id` is the inbox's id, "<channel>:<external_account_id>", as
    `inbox_level` takes it. Since 2026-12-22.

    An empty id or an `action` outside CHANNEL_ACCOUNT_ACTIONS: no for everyone, the owner included. The owner: yes.
    Another open account: only when the provider declared "channel_account" and says yes to
    {"need": "member", "kind": "channel_account", "channel_account": <id>, "action": "manage"}; no when it did not
    (FALLBACKS). NOBODY, a closed account, no provider, a provider that raises: no. Never raises. Choosing which
    partner answers is asked on top of this as the agent question "use" on that partner's brain: "manage" never
    stands in for a right on the partner itself."""
    try:
        principal = _principal(who)
        cid, action = str(channel_account_id or ""), str(action or "")
        if not cid or action not in CHANNEL_ACCOUNT_ACTIONS:
            return False
        if principal.is_owner:
            return True
        if not principal.known:
            return False
        ask, declared = _declared_provider(principal, "channel_account")
        if ask is None or not account_open(principal.user_id):
            return False
        if not declared:
            return FALLBACKS["channel_account"]
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "channel_account", "channel_account": cid, "action": action}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a channel account is granted, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


@_in_view(False, _both, {"person": _no, "test": _no})
def brain_admin(user_id, brain, /, **about) -> bool:
    """May an account set up this brain: its chatbots, the bot accounts and the connections made for it, its own
    settings (2026-12-30). What that opens is one closed list, brain_admin.ROUTES; everything else of the owner's
    stays the owner's, whatever the provider answers here.

    The owner: always. Another account: only an open account, for a brain that is nobody's private Sub Brain (its own
    included: a private Sub Brain has no shared setup), that it may open and write (`brain_writable`), and only when
    the provider declared "brain_admin" and says yes to {"need": "member", "kind": "brain_admin", "brain": <the brain's
    name in the list>, "brain_kind": "main" | "sub", "sub_brain_of": ""}. A provider that did not declare it: no
    (FALLBACKS), without being asked. No provider, an account that is not open, a provider that raises: no. Never
    raises. Asked on every request and about the brain a stored thing belongs to, never about the name a page sent."""
    try:
        principal = _principal(user_id)
        if principal.is_owner:
            return True
        brain = str(brain or "")
        if not principal.known or not brain:
            return False
        ask, declared = _declared_provider(principal, "brain_admin")
        if ask is None or not declared:
            return False
        if not account_open(principal.user_id) or _claim(brain):
            return False
        return (_ask_brain(principal, brain, "brain", about) and _ask_brain(principal, brain, "brain_write", about)
                and _ask_brain(principal, brain, "brain_admin", about))
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a brain is run by an account, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


@_in_view(False, _both, {"person": lambda a, action, *_: a if action != "give" else False})
def member_task_allowed(who, action, /, person="", team="", **about) -> bool:
    """May an account keep tasks of its own ("own"), or see ("view") or give ("give") the tasks of someone else, on the
    Tasks page and in a team chat (2026-12-31, member_tasks.py).

    "view" and "give" name whom it is about: `person`, an account id, as the one in charge of that person; or `team`, the
    id of a core team, as someone of that team (then `person`, when given, is the one in the team it is for). Neither: no.

    An action outside MEMBER_TASK_ACTIONS, a `person` that is not an account id: no for everyone, the owner included. The
    owner: yes. Another open account: only when the provider declared "member_task" and says yes to
    {"need": "member", "kind": "member_task", "action", "person", "team"}; no when it did not declare it (FALLBACKS).
    About the owner's own tasks ("person": "owner"): no, never asked. NOBODY, a closed account, no provider, a provider
    that raises: no. Never raises. The core checks on its own, before it acts, that both people may enter the team."""
    try:
        principal = _principal(who)
        action, team = str(action or ""), str(team or "")
        if action not in MEMBER_TASK_ACTIONS:
            return False
        if person:
            person = identity.clean_user_id(person)
            if not person:
                return False
        person = person or ""
        if action != "own" and not person and not team:
            return False
        if principal.is_owner:
            return True
        if not principal.known or person == identity.OWNER_ID:
            return False
        ask, declared = _declared_provider(principal, "member_task")
        if ask is None:
            return False
        if not declared:
            return FALLBACKS["member_task"]
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "member_task", "action": action, "person": person, "team": team}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a task right is granted, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


def view_allowed(who, person, /, **about) -> bool:
    """May an account use Javis as `person` (an account id) sees it: their pages, chats and coworkers, with the narrower
    of both rights (2026-12-31, account_view.py).

    Never oneself, and never the owner's screen. The owner: yes, for every other account. Another open account: only when
    the provider declared "view_as" and says yes to {"need": "member", "kind": "view_as", "person": <id>}; no when it did
    not declare it (FALLBACKS). NOBODY, a closed account, no provider, a provider that raises: no. Never raises. Asked
    again on every request of the view."""
    try:
        principal, person = _principal(who), identity.clean_user_id(person)
        if not person or person in (identity.OWNER_ID, principal.user_id):
            return False
        if principal.is_owner:
            return True
        if not principal.known:
            return False
        ask, declared = _declared_provider(principal, "view_as")
        if ask is None:
            return False
        if not declared:
            return FALLBACKS["view_as"]
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "view_as", "person": person}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a screen may be looked at, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


def kind_answered(kind) -> bool:
    """Is a provider installed that declared this question kind (plugins loaded first). What shows a part of the app that
    only exists with such a provider, to the owner too. Never raises."""
    try:
        ask, _name, kinds = _current_slot()
        return ask is not None and kind in kinds
    except Exception:  # noqa: BLE001
        return False


# ---- which route a path belongs to ----
# The auth guard runs before the router has picked a route, so for an account that is not the owner the template is
# found here, the way the router finds it: in registration order, first match wins. Built once per route list.

_index_for: Optional[int] = None
_index: list = []


def team_rights(user_id, team_id, /, brain="", **about) -> Optional[dict]:
    """What an account may do in a team of the Team page: {"enter": bool, ..., "role": "lead" | "member" | ""} with every
    action of TEAM_ACTIONS, or None when nobody but the core decides (a provider that did not declare "team", or one that
    answers None for a team it does not keep): then team_people.rights applies the core's own rule.

    The owner: every action, without asking. Another account: only an open one, asked {"need": "member", "kind": "team",
    "team": <team id, "" for a team that is not made yet>, "brain": <the team's brain, by its name in the list>}. The
    answer is a dict; an action counts only when it is exactly True there. An account that is not open, a provider that
    raises or answers anything else: no action at all. Never raises."""
    none = dict({a: False for a in TEAM_ACTIONS}, role="")
    try:
        principal = _principal(user_id)
        if principal.is_owner:
            return dict({a: True for a in TEAM_ACTIONS}, role="")
        if not principal.known:
            return none
        ask, declared = _declared_provider(principal, "team")
        if ask is None:
            return none
        if not declared:
            return FALLBACKS["team"]
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "team", "team": str(team_id or ""), "brain": str(brain or "")}
        got = ask({**{k: v for k, v in about.items() if k not in base}, **base})
        if got is None:
            return None
        if not isinstance(got, dict):
            return none
        out = {a: got.get(a) is True for a in TEAM_ACTIONS}
        out["role"] = got.get("role") if got.get("role") in TEAM_ROLES else ""
        return out
    except Exception as e:  # noqa: BLE001 - a broken provider must not open anything
        print(f"[access] cannot tell what an account may do in a team, answering nothing: {type(e).__name__}: {e}",
              file=sys.stderr)
        return none


def _walk(routes, out, seen):
    for r in routes:
        kind = type(r).__name__
        path = getattr(r, "path", None)
        if path is not None:
            if "WebSocket" in kind:
                out.append((SOCKET, None, getattr(r, "path_regex", None), path))
            elif kind == "Mount":
                out.append((MOUNT, None, None, path))
            else:
                methods = frozenset(getattr(r, "methods", None) or ())
                out.append(("HTTP", methods, getattr(r, "path_regex", None), path))
        inner = getattr(r, "routes", None) or getattr(getattr(r, "original_router", None), "routes", None)
        if inner and id(r) not in seen:
            seen.add(id(r))
            _walk(inner, out, seen)


def routes_of(app) -> list:
    """Every route of the app as (kind, methods, regex, template), nested routers included, in router order."""
    out: list = []
    _walk(app.routes, out, set())
    return out


def declared_keys(app) -> list:
    """The table keys this app needs: one per route and method, per socket and per mount."""
    keys = []
    for kind, methods, _regex, template in routes_of(app):
        if kind == "HTTP":
            keys += [route_key(m, template) for m in sorted(methods) if m not in _SKIP_METHODS]
        else:
            keys.append(route_key(kind, template))
    return list(dict.fromkeys(keys))


def match(app, method, path):
    """(table method, template) of the route that serves `path`, or None when no route does."""
    global _index_for, _index
    stamp = len(app.routes)
    if _index_for != stamp or not _index:
        with _lock:
            _index, _index_for = routes_of(app), stamp
    want = str(method or "").upper()
    if want == "HEAD":
        want = "GET"
    for kind, methods, regex, template in _index:
        if kind == MOUNT:
            if want != SOCKET and (path == template or str(path).startswith(template.rstrip("/") + "/")):
                return MOUNT, template
        elif kind == SOCKET:
            if want == SOCKET and regex is not None and regex.match(path):
                return SOCKET, template
        elif want != SOCKET and want in methods and regex is not None and regex.match(path):
            return want, template
    return None


def request_class(app, method, path) -> str:
    """The class of the route that would serve this request. A path no route serves is "owner"."""
    hit = match(app, method, path)
    return route_class(hit[0], hit[1]) if hit else OWNER


def public_templates() -> set:
    """Templates declared public for at least one method. For the check against the auth guard's own list."""
    return {k.split(" ", 1)[1] for k, v in table().items() if v == PUBLIC and " " in k}
