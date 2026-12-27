"""Who holds each AI account of the Models page, and who may run a turn on it (2026-12-22).

A card of the Models page (Claude Code, ChatGPT, OpenRouter...) holds several AI accounts and uses them one after the
other (plan_accounts.py for the subscription plans, model_routing.py for API keys). The free core has one person, so
every account is the owner's and nothing here changes a turn: every account is held by "owner" and the owner may use
all of them.

A permission provider that declares the question kind "ai_account" (access.ai_account_allowed) decides the rest:

- A HOLDER per account: the account that signed it in, "owner" for the owner's. Kept in the `model` section of
  settings.json under HOLDERS, keyed "<card>|<account id>", next to `model.accounts` (whose own entries are rebuilt by
  every save of the card's list, so they cannot carry it). An account with no entry is the owner's.
- `added_at` per sign-in: a number above 0, new for every sign-in, also under an id used before ("main", or the same
  `acc_<hex>` signed in again after a removal), so a choice made for an earlier sign-in never applies to a new one.
  Signing in again from a row's menu keeps it (same sign-in). Removing an account drops its entry.
- Rotation asks: a turn runs only on the accounts the person behind it may use (`allowed`). The owner's own accounts
  always work for the owner. Shared work (a customer bot, the server's own background work, anything that names no
  person) keeps to the owner's accounts and asks nobody. A person may use what the provider says yes to; a provider
  error or a missing answer is no.
- Hooks a plugin hands over (`ctx.on_ai_account`): `added` once a sign-in works and before a turn uses it, `removed`
  for every account the core removes (a card's Disconnect included). When `added` raises for a person's sign-in, the
  sign-in is removed again; the owner's own stays (it needs no record).

Nothing here exposes an e-mail or a token: `listing()` gives provider, account, holder, label (the name typed on the
Models page, never the sign-in's e-mail), kind, signed_in and added_at.

Not covered here: the cards with one endpoint and no account list (OpenAI and Claude
Compatible, Ollama local, Muse) and the gateways of an API card are no AI accounts in this sense; a person's turn on
them is held by the engine and model questions only, as before.
"""
from __future__ import annotations

import contextlib
import contextvars
import sys
import threading
import time
from typing import Callable, Optional

import config as cfgmod
import identity

OWNER = identity.OWNER_ID
MAIN = "main"
HOLDERS = "account_holders"
PLAN_CARDS = ("anthropic-cli", "openai-oauth", "grok-cli", "antigravity-cli")
# A person never signs in Antigravity here yet: `agy` keeps one Google login per machine, and an own login per person
# needs a separate OS keyring per account, not built yet. Nor is an Antigravity account shared.
NO_MEMBER_SIGNIN = ("antigravity-cli",)
# Set by main.py: the API cards whose keys are accounts ({card: key field}) and the cards signed in now
# (callable(settings) -> ids). ai_accounts cannot import main.
API_CARDS: dict = {}
CONNECTED: Optional[Callable] = None
# Set by main.py: whether account 1 of a plan card is known to be signed out (callable(card) -> bool).
FIRST_OUT: Optional[Callable] = None

_lock = threading.Lock()
_last_stamp = [0.0]
# The plugin's hooks: one holder at a time, as the permission provider slot (access.set_provider).
_hooks: dict = {"slug": "", "added": None, "removed": None}
# Who a pick is for, when the caller says so (ai_accounts.acting_as); else identity.acting_user().
_ACTING: contextvars.ContextVar = contextvars.ContextVar("javis_ai_account_user", default=None)
# Whether that pick is for the person's background work (acting_as); a run says so on its turn (BACKGROUND_TURN).
_ACTING_BG: contextvars.ContextVar = contextvars.ContextVar("javis_ai_account_background", default=False)
BACKGROUND_TURN = "account_background"
# The account a person's turn ran on, for usage (track / note / current_key). A mutable box so a pick made in a worker
# thread (asyncio.to_thread copies the context, not the box) is still seen by the turn that records usage.
_BOX: contextvars.ContextVar = contextvars.ContextVar("javis_ai_account_box", default=None)


class NoAccount(Exception):
    """The person behind a turn may use no account of the card it would run on."""

    def __init__(self, provider: str = "", text: str = ""):
        super().__init__(text or refusal())
        self.provider = provider


def refusal() -> str:
    import localefmt
    return localefmt.chu("Bạn chưa có tài khoản AI nào để dùng. Nhờ chủ máy chia sẻ một tài khoản, hoặc thêm tài "
                         "khoản của bạn ở trang Models.",
                         "You have no AI account to use yet. Ask the owner to share one, or add your own on the "
                         "Models page.")


def key(provider, account) -> str:
    return f"{provider}|{account}"


def _stamp() -> float:
    """A new `added_at`: the time, strictly above every one given before in this process."""
    with _lock:
        now = max(time.time(), _last_stamp[0] + 0.001)
        _last_stamp[0] = now
    return round(now, 3)


def _clean_meta(v) -> Optional[dict]:
    if not isinstance(v, dict):
        return None
    holder = identity.clean_user_id(v.get("holder")) or OWNER
    try:
        added = float(v.get("added_at") or 0)
    except (TypeError, ValueError):
        added = 0.0
    return {"holder": holder, "added_at": added if added > 0 else 0.0}


def meta(m, provider, account) -> Optional[dict]:
    """{"holder", "added_at"} of one account in the `model` section `m`, or None when it has no entry (the owner's)."""
    table = (m or {}).get(HOLDERS)
    return _clean_meta(table.get(key(provider, account))) if isinstance(table, dict) else None


def holder(m, provider, account) -> str:
    got = meta(m, provider, account)
    return got["holder"] if got else OWNER


def any_held(m) -> bool:
    """Does any account of `m` belong to someone other than the owner."""
    table = (m or {}).get(HOLDERS)
    return isinstance(table, dict) and any((_clean_meta(v) or {}).get("holder", OWNER) != OWNER
                                           for v in table.values())


def put(m: dict, provider, account, who=OWNER, added_at=None) -> dict:
    """Write one account's entry into the `model` section `m` (the caller saves settings). A new `added_at` unless one
    is given."""
    entry = {"holder": identity.clean_user_id(who) or OWNER, "added_at": float(added_at or 0) or _stamp()}
    table = m.get(HOLDERS)
    if not isinstance(table, dict):
        table = m[HOLDERS] = {}
    table[key(provider, account)] = entry
    return dict(entry)


_PENDING_REMOVED: list = []    # (provider, account, added_at) dropped in a save not yet written; see flush
# 2026-12-22: a save in progress (`saving`, or `begin`/`end`) keeps what it dropped and stamped in its own box, so
# the plugin hears only of what that save wrote (`commit`, after the write), and nothing when the write failed. The
# global queues above are for a save made without a box.
_TX: contextvars.ContextVar = contextvars.ContextVar("javis_ai_accounts_tx", default=None)


def begin():
    """Open a box for one save. Returns (box, token for `end`)."""
    box = {"removed": [], "added": []}
    return box, _TX.set(box)


def end(token) -> None:
    try:
        _TX.reset(token)
    except (ValueError, LookupError):
        pass


def current_tx():
    return _TX.get()


@contextlib.contextmanager
def saving():
    """`with saving() as box:` ... write settings ..., then `commit(box)` once the write is done (outside the lock).
    A box left uncommitted (the write raised) tells the plugin nothing."""
    box, tok = begin()
    try:
        yield box
    finally:
        end(tok)


def commit(box) -> None:
    """Tell the plugin of what one save dropped and stamped, now that it is written. Never raises."""
    if not isinstance(box, dict):
        return
    gone, box["removed"] = list(box.get("removed") or []), []
    added, box["added"] = list(dict.fromkeys(box.get("added") or [])), []
    for provider, account, added_at in gone:
        call_removed(provider, account, added_at)
    _tell_added(added)
    flush()      # anything a save without a box queued (each logged a warning when it did) goes out with this write


def _outside_box(what: str, provider, account) -> None:
    print(f"[ai accounts] {what} {provider}|{account} outside a save box: the plugin hears of it at the next commit",
          file=sys.stderr)


def drop(m: dict, provider, account) -> Optional[dict]:
    """Take one account's entry out of `m` (the caller saves settings). The plugin is told it was removed at `commit`,
    once the save is written and no settings lock is held (its hook may read `listing`, which takes that lock, while
    the plugin holds its own). Returns the entry it had (None when it had none: the plugin is still told, with no
    `added_at`)."""
    table = m.get(HOLDERS) if isinstance(m, dict) else None
    got = _clean_meta(table.pop(key(provider, account), None)) if isinstance(table, dict) else None
    item = (str(provider), str(account), (got or {}).get("added_at") or None)
    box = _TX.get()
    if box is not None:
        box["removed"].append(item)
    else:
        _outside_box("dropped", provider, account)
        with _lock:
            _PENDING_REMOVED.append(item)
    return got


def flush() -> None:
    """Tell the plugin of the removals and owner's additions saved since the last flush. Call it after the save is
    written, never while holding the settings lock. Never raises."""
    with _lock:
        gone = list(_PENDING_REMOVED)
        _PENDING_REMOVED.clear()
    for provider, account, added_at in gone:
        call_removed(provider, account, added_at)
    flush_added()


def merge(m: dict, before, fresh: dict) -> None:
    """Three-way merge of the holder table for a save that read settings without the lock (settings_set): `before` is
    the table as that save read it, `fresh` the model section on disk now, `m` the model section about to be written.
    What this save changed wins; what changed on disk meanwhile (a sign-in stamped, an entry dropped) is kept, so a
    stamp is never lost to a stale page. The caller holds the settings lock and writes right after."""
    if not isinstance(m, dict):
        return
    before = before if isinstance(before, dict) else {}
    now = (fresh or {}).get(HOLDERS) if isinstance(fresh, dict) else None
    now = now if isinstance(now, dict) else {}
    mine = m.get(HOLDERS) if isinstance(m.get(HOLDERS), dict) else {}
    out = dict(mine)
    for k in set(before) | set(now) | set(mine):
        b, n, x = before.get(k), now.get(k), mine.get(k)
        if x != b:
            continue                    # this save changed it: keep its value
        if n is None:
            out.pop(k, None)            # dropped on disk meanwhile
        else:
            out[k] = n                  # stamped on disk meanwhile (or unchanged)
    m[HOLDERS] = out


_PENDING: list = []      # (provider, account) the owner added in a save not yet written; see flush_added


def stamp_new(m: dict, provider, account) -> None:
    """An account the owner just added in `m` (an API key on the Models page), saved by the caller: the owner's, a new
    `added_at`, in the same save. The plugin hears of it at `flush_added`, once the save is written."""
    put(m, provider, account, OWNER)
    box = _TX.get()
    if box is not None:
        box["added"].append((str(provider), str(account)))
        return
    _outside_box("added", provider, account)
    with _lock:
        _PENDING.append((str(provider), str(account)))


def flush_added() -> None:
    """Tell the plugin of the accounts `stamp_new` wrote, now that they are saved. Never raises; the owner's own account
    stays whatever the plugin says."""
    with _lock:
        todo = list(dict.fromkeys(_PENDING))
        _PENDING.clear()
    _tell_added(todo)


def _tell_added(todo) -> None:
    if not todo or _hooks["added"] is None:
        return
    try:
        m = cfgmod.read_settings().get("model") or {}
    except Exception:  # noqa: BLE001
        return
    for provider, account in todo:
        got = meta(m, provider, account)
        if not got or got["holder"] != OWNER:
            continue
        try:
            call_added(OWNER, provider, account, {}, got["added_at"])
        except Exception as e:  # noqa: BLE001
            print(f"[ai accounts] added hook {provider}|{account}: {type(e).__name__}: {e}", file=sys.stderr)


def ensure(provider, account) -> dict:
    """The entry of one account, written now (the owner's, a new `added_at`) when it has none yet: an account signed in
    before holders existed, or added by a path that does not stamp. Never raises; {} when settings cannot be written."""
    try:
        with cfgmod._SETTINGS_LOCK:
            cfg = cfgmod.read_settings()
            m = cfg.setdefault("model", {})
            got = meta(m, provider, account)
            if got and got["added_at"]:
                return got
            got = put(m, provider, account, (got or {}).get("holder", OWNER))
            cfgmod.write_settings(cfg)
            return got
    except Exception as e:  # noqa: BLE001
        print(f"[ai accounts] cannot stamp {provider}|{account}: {type(e).__name__}: {e}", file=sys.stderr)
        return {}


# ---------------------------------------------------------------- who a pick is for

def acting() -> str:
    """The account a pick is for: the one named by `acting_as`, else the person of the turn or request in progress
    ("owner", an account id), else "" (the server's own work, a customer bot: shared work)."""
    v = _ACTING.get()
    if v is not None:
        return v
    try:
        return identity.acting_user()
    except Exception:  # noqa: BLE001
        return ""


@contextlib.contextmanager
def acting_as(user_id, background=False):
    """Pick accounts for `user_id` inside the block (an engine chosen before the turn is bound). `background`: for
    their background work."""
    token = _ACTING.set(identity.clean_user_id(user_id) if user_id else "")
    bg = _ACTING_BG.set(bool(background))
    try:
        yield
    finally:
        _ACTING_BG.reset(bg)
        _ACTING.reset(token)


def _in_background() -> bool:
    if _ACTING_BG.get():
        return True
    try:
        import turn_context
        turn = turn_context.current()
        return isinstance(turn, dict) and turn.get(BACKGROUND_TURN) is True
    except Exception:  # noqa: BLE001
        return False


def _in_their_order(m, provider, accs, who) -> list:
    """The accounts a person may use, in the order they arranged on their Models page (2026-12-27); one they never
    placed stays behind those, in the card's own order. Their background work takes an account shared with them before
    one they signed in, so it leaves their own quota for their chats."""
    if len(accs) < 2:
        return accs
    import member_models
    import user_prefs
    want = member_models.account_order(user_prefs.get(who), provider)
    at = {a: i for i, a in enumerate(want)}
    bg = _in_background()
    return sorted(accs, key=lambda a: (bg and holder(m, provider, a.get("id")) == who, at.get(a.get("id"), len(at))))


def allowed(m, provider, account, user=None) -> bool:
    """May `user` (default: `acting()`) run a turn on this account. Never raises: an error is no, except for the
    owner's own accounts on the owner's or shared work, which never ask anyone."""
    try:
        who = acting() if user is None else (identity.clean_user_id(user) if user else "")
        got = meta(m, provider, account)
        held_by = got["holder"] if got else OWNER
        if who in ("", OWNER) and held_by == OWNER:
            return True
        if not who:
            return False          # shared work keeps to the owner's accounts
        import access
        added = (got or {}).get("added_at") or 0.0
        if not added and (who != OWNER or held_by != OWNER):
            added = ensure(provider, account).get("added_at") or 0.0
        return access.ai_account_allowed(who, "use", provider=provider, account=account, holder=held_by,
                                         added_at=added) is True
    except Exception as e:  # noqa: BLE001
        print(f"[ai accounts] {provider}|{account}: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def keep(m, provider, accs, user=None) -> list:
    """The accounts of `accs` (dicts with "id") `user` may run on, in their order (a person's own arrangement:
    `_in_their_order`). The owner's and shared work skip every question when no account is held by someone else."""
    who = acting() if user is None else (identity.clean_user_id(user) if user else "")
    if who in ("", OWNER) and not any_held(m):
        return list(accs)
    mine = [a for a in accs if allowed(m, provider, a.get("id"), who)]
    if who in ("", OWNER):
        return mine
    if any(a.get("id") == MAIN for a in mine) and _first_is_out(m, provider, who):
        mine = [a for a in mine if a.get("id") != MAIN]
    return _in_their_order(m, provider, mine, who)


def _first_is_out(m, provider, who) -> bool:
    """Whether account 1 of a plan card is signed out while the person has another account there that is signed in: the
    card runs for them then (main._member_connected_ids), on that other one. `plan_accounts.signed_in` counts account 1
    as signed in always, its own card says when it is not."""
    if provider not in PLAN_CARDS or not callable(FIRST_OUT):
        return False
    import plan_accounts
    try:
        return any(a["id"] != MAIN and a["enabled"] and plan_accounts.signed_in(provider, a["id"])
                   and allowed(m, provider, a["id"], who) for a in plan_accounts.accounts(m, provider)) \
            and bool(FIRST_OUT(provider))
    except Exception as e:  # noqa: BLE001 - unknown keeps account 1
        print(f"[ai accounts] account 1 of {provider}: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def member_turn() -> bool:
    """Is the code running now a person's turn (not the owner's, not shared work)."""
    return acting() not in ("", OWNER)


_TOKEN_ACCOUNT: dict = {}      # recent ChatGPT access token -> plan account id it belongs to (chatgpt_creds)


def _remember_token(creds, account) -> None:
    tok = str((creds or {}).get("access_token") or "")
    if not tok:
        return
    with _lock:
        _TOKEN_ACCOUNT.pop(tok, None)
        _TOKEN_ACCOUNT[tok] = str(account)
        while len(_TOKEN_ACCOUNT) > 64:
            _TOKEN_ACCOUNT.pop(next(iter(_TOKEN_ACCOUNT)))


def chatgpt_account_of(access_token) -> str:
    """The plan account a ChatGPT access token handed out by `chatgpt_creds` belongs to; "main" when unknown (account
    1's token, as every such call used before 2026-12-22). A lock the provider reports is recorded on this account."""
    with _lock:
        return _TOKEN_ACCOUNT.get(str(access_token or ""), MAIN)


def chatgpt_creds() -> dict:
    """ChatGPT credentials of a direct HTTP call (Responses, image making, image reading): account 1, as before, for the
    owner and shared work; for a person's turn the ChatGPT account that person may use now, {} when there is none
    (2026-12-22). {} also when the card is paused for this person (plan_ban)."""
    import openai_oauth
    import plan_accounts
    if not member_turn():
        creds = openai_oauth.valid_creds() or {}
        _remember_token(creds, MAIN)
        return creds
    try:
        m = cfgmod.read_settings().get("model") or {}
        aid = plan_accounts.current(m, "openai-oauth")
        if not keep(m, "openai-oauth", [{"id": aid}]):
            return {}
    except Exception:  # noqa: BLE001 - NoAccount, or anything else: a person never falls back to account 1
        return {}
    note("openai-oauth", aid)
    creds = (openai_oauth.valid_creds_for(aid) if aid != plan_accounts.MAIN else openai_oauth.valid_creds()) or {}
    _remember_token(creds, aid)
    return creds


# ---------------------------------------------------------------- the list the plugin reads

def _connected(settings) -> set:
    fn = CONNECTED
    if not callable(fn):
        return set()
    try:
        return set(fn(settings) or ())
    except Exception as e:  # noqa: BLE001
        print(f"[ai accounts] connected cards: {type(e).__name__}: {e}", file=sys.stderr)
        return set()


def _rows(settings) -> list:
    """(provider, account, label, kind, signed_in) of every AI account, before holders."""
    import model_routing
    import plan_accounts
    m = (settings or {}).get("model") or {}
    out = []
    on = _connected(settings)
    for p in PLAN_CARDS:
        if not plan_accounts.available(p):
            continue
        for a in plan_accounts.accounts(m, p):
            if a["id"] == MAIN:
                if p in on:
                    out.append((p, MAIN, a["label"], "plan", True))
                continue
            out.append((p, a["id"], a["label"], "plan", plan_accounts.signed_in(p, a["id"])))
    for p, field in sorted(API_CARDS.items()):
        for a in model_routing.accounts(m, p, field):
            if a.get("key"):
                out.append((p, a["id"], a["label"], "api", bool(a.get("enabled"))))
    return out


def listing() -> list:
    """Every AI account the install has: [{provider, account, holder, label, kind, signed_in, added_at}], never an
    e-mail or a token. Accounts with no entry yet get one now (the owner's, a new `added_at`). Never raises."""
    try:
        settings = cfgmod.read_settings()
        rows = _rows(settings)
        m = settings.get("model") or {}
        missing = [(p, a) for p, a, *_ in rows if not (meta(m, p, a) or {}).get("added_at")]
        if missing:
            with cfgmod._SETTINGS_LOCK:
                cfg = cfgmod.read_settings()
                mm = cfg.setdefault("model", {})
                for p, a in missing:
                    cur = meta(mm, p, a)
                    if not (cur or {}).get("added_at"):
                        put(mm, p, a, (cur or {}).get("holder", OWNER))
                cfgmod.write_settings(cfg)
                m = mm
        out = []
        for p, a, label, kind, signed in rows:
            got = meta(m, p, a) or {}
            out.append({"provider": p, "account": a, "holder": got.get("holder", OWNER), "label": str(label or "")[:60],
                        "kind": kind, "signed_in": bool(signed), "added_at": got.get("added_at") or 0.0})
        return out
    except Exception as e:  # noqa: BLE001
        print(f"[ai accounts] listing: {type(e).__name__}: {e}", file=sys.stderr)
        return []


# ---------------------------------------------------------------- removing one

def remove(provider, account) -> bool:
    """Sign out and remove one account (the plugin's Gỡ, a locked or removed person's accounts). Account 1 of a plan
    card is the card's own sign-in and is removed with the card's Disconnect, so it is refused here. True once the
    account is gone (also when it was already gone), False when it could not be removed."""
    import model_routing
    import plan_accounts
    provider, account = str(provider or ""), str(account or "")
    if not provider or not account:
        return False
    try:
        with saving() as box, cfgmod._SETTINGS_LOCK:
            cfg = cfgmod.read_settings()
            m = cfg.setdefault("model", {})
            if provider in PLAN_CARDS:
                if account == MAIN:
                    return False
                accs = plan_accounts.accounts(m, provider)
                if any(a["id"] == account for a in accs):
                    plan_accounts.save(m, provider, [a for a in accs if a["id"] != account], removed=[account])
                elif meta(m, provider, account):
                    drop(m, provider, account)
                else:
                    return True
            elif provider in API_CARDS:
                field = API_CARDS[provider]
                accs = model_routing.accounts(m, provider, field)
                if not any(a["id"] == account for a in accs):
                    if meta(m, provider, account):
                        drop(m, provider, account)
                    else:
                        return True
                else:
                    model_routing.save_accounts(m, provider, [a for a in accs if a["id"] != account], field)
                    if not model_routing.accounts(m, provider, field):
                        model_routing.drop_from_order(m, provider)
            else:
                return False
            cfgmod.write_settings(cfg)
        commit(box)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[ai accounts] remove {provider}|{account}: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def forget_main(provider) -> None:
    """A plan card's own sign-in (account 1) was signed out (its Disconnect): its entry goes, so the next sign-in is a
    new one, and the plugin is told. Its quota meter goes too. Never raises."""
    import plan_limits
    plan_limits.forget_account(provider, MAIN)
    try:
        with saving() as box:
            with cfgmod._SETTINGS_LOCK:
                cfg = cfgmod.read_settings()
                m = cfg.setdefault("model", {})
                drop(m, provider, MAIN)
                cfgmod.write_settings(cfg)
            commit(box)
    except Exception as e:  # noqa: BLE001
        print(f"[ai accounts] forget {provider}: {type(e).__name__}: {e}", file=sys.stderr)


# ---------------------------------------------------------------- the plugin's hooks

def set_hooks(slug: str, added: Callable, removed: Callable) -> None:
    """Install a plugin's hooks. One holder at a time: the same slug may install again (a plugin loads once per brain),
    another slug is refused while one holds them."""
    if not callable(added) or not callable(removed):
        raise TypeError("added and removed must be callables")
    slug = str(slug or "")
    with _lock:
        if _hooks["slug"] and _hooks["slug"] != slug:
            raise ValueError(f"AI account hooks are already held by {_hooks['slug']!r}")
        _hooks.update(slug=slug, added=added, removed=removed)


def clear_hooks(slug: str = "") -> bool:
    with _lock:
        if slug and _hooks["slug"] != str(slug):
            return False
        held = bool(_hooks["slug"])
        _hooks.update(slug="", added=None, removed=None)
    return held


def hooks_slug() -> str:
    return _hooks["slug"]


def ready() -> bool:
    """Is a plugin running AI accounts for staff now: it holds the hooks and is the permission provider that declared
    "ai_account". Without all of it, nobody but the owner signs in, and the Models page has no sharing slot."""
    try:
        import access
        slug = _hooks["slug"]
        if not slug or access._current_provider() is None:
            return False
        return access.provider_name() == slug and "ai_account" in access.provider_kinds()
    except Exception:  # noqa: BLE001
        return False


def call_added(who, provider, account, choice=None, added_at=None):
    """The plugin's `added(holder, provider, account, choice, added_at)`. Raises what it raises; nothing without hooks."""
    fn = _hooks["added"]
    if fn is None:
        return None
    return fn(identity.clean_user_id(who) or OWNER, provider, account, dict(choice or {}), added_at)


def call_removed(provider, account, added_at=None) -> None:
    """The plugin's `removed(provider, account, added_at)`. Never raises."""
    fn = _hooks["removed"]
    if fn is None:
        return
    try:
        fn(provider, account, added_at)
    except Exception as e:  # noqa: BLE001 - a missed call costs a stale row in the plugin, nothing more
        print(f"[ai accounts] removed hook {provider}|{account}: {type(e).__name__}: {e}", file=sys.stderr)


def signed_in(provider, account, who=OWNER, choice=None, new=False) -> dict:
    """A sign-in finished (the caller already wrote the account into the card's list). Stamps the entry when it has
    none (a new sign-in; a sign-in again keeps its entry) and, for a new one, calls the plugin's `added`. `new`: the
    caller already wrote a new entry for this sign-in in the same save as the account (plan sign-ins do).

    Returns {"ok": True, "added_at"} or, when `added` raised for a person's sign-in, removes that sign-in again and
    returns {"ok": False, "error"}. The owner's sign-in stays whatever `added` does: the owner's own account needs no
    record."""
    who = identity.clean_user_id(who) or OWNER
    new = bool(new)
    with cfgmod._SETTINGS_LOCK:
        cfg = cfgmod.read_settings()
        m = cfg.setdefault("model", {})
        got = meta(m, provider, account)
        if not got or not got["added_at"] or got["holder"] != who:
            got = put(m, provider, account, who)
            new = True
            cfgmod.write_settings(cfg)
    if not new and not choice:
        return {"ok": True, "added_at": got["added_at"]}
    try:
        call_added(who, provider, account, choice, got["added_at"])
    except Exception as e:  # noqa: BLE001
        print(f"[ai accounts] added hook {provider}|{account} ({who}): {type(e).__name__}: {e}", file=sys.stderr)
        if who != OWNER:
            remove(provider, account)
            import localefmt
            return {"ok": False, "error": localefmt.chu(
                "Chưa thêm được tài khoản này cho bạn, nên Javis đã gỡ nó ra. Nhờ chủ máy kiểm tra quyền của bạn.",
                "This account could not be added for you, so Javis removed it. Ask the owner to check your rights.")}
    return {"ok": True, "added_at": got["added_at"]}


# ---------------------------------------------------------------- the owner's bell

def notify_owner(title, text, path="", source="") -> dict:
    """A notice in the owner's bell. `path` (optional) is a page of a plugin, "/ext/<slug>/..." with an optional
    "#fragment": the notice opens it. Raises ValueError for an empty text or another kind of path."""
    import inbox
    import re
    body = str(text or "").strip()
    if not body:
        raise ValueError("empty notice")
    path = str(path or "").strip()
    if path and not re.fullmatch(r"/ext/[a-z0-9][a-z0-9._-]{0,63}/[A-Za-z0-9._~/?=&%#|:+-]{0,300}", path):
        raise ValueError("path must be a plugin page, /ext/<slug>/...")
    channel = ("ext:" + path) if path else ""
    return inbox.add(body, kind="system", title=str(title or "").strip(), source=str(source or ""),
                     level="important", channel=channel, user_id=OWNER)


# ---------------------------------------------------------------- usage per account

def track():
    """Start counting the account of a person's turn (usage_store reads `current_key`). Returns the token for
    `untrack`."""
    import uuid
    return _BOX.set({"key": "", "turn": uuid.uuid4().hex[:16]})


def untrack(token) -> None:
    try:
        _BOX.reset(token)
    except (ValueError, LookupError):
        pass


def note(provider, account) -> None:
    """The turn being tracked runs on this account now."""
    box = _BOX.get()
    if isinstance(box, dict) and provider and account:
        box["key"] = key(provider, account)


def current_key() -> str:
    box = _BOX.get()
    return box.get("key", "") if isinstance(box, dict) else ""


def current_turn() -> str:
    """Id of the person's turn being tracked, so its usage counts one turn per account however many calls it made."""
    box = _BOX.get()
    return box.get("turn", "") if isinstance(box, dict) else ""
