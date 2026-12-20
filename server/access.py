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

The classes:
- owner   only the owner.
- admin   the owner, and accounts the provider lets manage the install.
- member  the owner, and accounts the provider lets use this route.
- plugin  a plugin's own HTTP route under /ext. The plugin decides whether it is public; for a signed-in account
          that is not the owner the provider is asked about that exact path, never covered by a blanket grant.
- public  no sign-in needed. Must agree with the paths the auth guard lets through.
"""
import json
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

import identity

# The shape of the question handed to a provider. Raised when a key is removed or changes meaning.
QUESTION_VERSION = 1

OWNER, ADMIN, MEMBER, PLUGIN, PUBLIC = "owner", "admin", "member", "plugin", "public"
CLASSES = (OWNER, ADMIN, MEMBER, PLUGIN, PUBLIC)

TABLE_PATH = Path(__file__).with_name("route_access.json")
# What an account may do through one connection (mcp_catalog.PERM_RANK), lightest first.
LEVELS = ("readonly", "safe", "full")
SOCKET, MOUNT = "WS", "MOUNT"            # the "method" of a WebSocket route and of a mounted app in a table key
_SKIP_METHODS = ("HEAD", "OPTIONS")      # follow GET, and CORS preflight: never declared on their own

_lock = threading.Lock()
_table: Optional[dict] = None
_provider: Optional[Callable[[dict], bool]] = None
_provider_name = ""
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

def set_provider(fn: Callable[[dict], bool], name: str = "") -> None:
    """Install the permission provider. There is one slot: the same name may install again (a plugin is loaded once
    per brain), another name is refused while the slot is taken."""
    global _provider, _provider_name
    if not callable(fn):
        raise TypeError("a permission provider must be callable")
    name = str(name or getattr(fn, "__module__", "") or "provider")
    if _provider is not None and _provider_name != name:
        raise ValueError(f"a permission provider is already installed by {_provider_name!r}")
    _provider, _provider_name = fn, name


def clear_provider(name: str = "") -> bool:
    """Empty the slot. With a name, only when that name holds it. Returns True when the slot was emptied."""
    global _provider, _provider_name
    if name and _provider_name != str(name):
        return False
    had = _provider is not None
    _provider, _provider_name = None, ""
    return had


def provider_name() -> str:
    return _provider_name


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
    """The provider, after making sure the plugins that could install one have been loaded.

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
    return _provider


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
        print(f"[access] {_provider_name or 'provider'} failed, answering no: {type(e).__name__}: {e}", file=sys.stderr)
        return False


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


def _brain_facts(brain) -> dict:
    """What the provider's brain question says about the brain besides its name (own_sub_brain.describe, 2026-12-20):
    `brain_kind` ("main" or "sub") and `sub_brain_of` (the account whose own Sub Brain it is, "" otherwise). An
    exception from it makes the callers answer no."""
    import own_sub_brain
    return own_sub_brain.describe(brain)


def brain_allowed(user_id, brain, /, **about) -> bool:
    """May an account open this brain in its chat (and so read it: every read path of an account asks this).

    The owner: always. The account's own Sub Brain (own_sub_brain.py, 2026-12-18): yes while the account is open
    (account_open: active, and a provider installed), without asking the provider for a grant. Another account's own
    Sub Brain: never, whatever the provider would answer (privacy rule, 2026-12-20): it is private to its account and
    the owner, and the provider is not even asked. Any other brain: only an open account the provider says yes to,
    asked {"need": "member", "kind": "brain", "brain": <the brain folder's name>, "brain_kind": "main" | "sub",
    "sub_brain_of": ""}. No provider, an account that is not open, a provider that raises: no. Never raises."""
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
        if _own_sub_brain(principal.user_id, brain):
            return True
        facts = _brain_facts(brain)
        if facts.get("sub_brain_of"):
            return False
        ask = _current_provider()
        if ask is None:
            return False
        import accounts
        if not accounts.usable(principal.user_id):
            return False
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "brain", "brain": brain, **facts}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a brain is granted, answering no: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def brain_writable(user_id, brain, /, **about) -> bool:
    """May an account WRITE into this brain from its chat (2026-12-15, D11). Opening a brain (`brain_allowed`) gives
    reading only: writing is a question of its own, so a provider that only knows which brains a person may open never
    lets them write by accident.

    The owner: always. Another account: only an open account that may still open the brain (`brain_allowed`, so taking
    opening away also stops writing) and that the provider says yes to, asked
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
        if _own_sub_brain(principal.user_id, brain):
            return True
        facts = _brain_facts(brain)
        if facts.get("sub_brain_of"):
            return False
        ask = _current_provider()
        if ask is None:
            return False
        import accounts
        if not accounts.usable(principal.user_id):
            return False
        if not brain_allowed(principal.user_id, brain, **about):
            return False
        base = {"version": QUESTION_VERSION, "user_id": principal.user_id, "via": principal.via, "need": MEMBER,
                "kind": "brain_write", "brain": brain, **facts}
        return ask({**{k: v for k, v in about.items() if k not in base}, **base}) is True
    except Exception as e:  # noqa: BLE001
        print(f"[access] cannot tell whether a brain may be written, answering no: {type(e).__name__}: {e}",
              file=sys.stderr)
        return False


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


# ---- which route a path belongs to ----
# The auth guard runs before the router has picked a route, so for an account that is not the owner the template is
# found here, the way the router finds it: in registration order, first match wins. Built once per route list.

_index_for: Optional[int] = None
_index: list = []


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
