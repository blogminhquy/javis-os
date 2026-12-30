"""What an account made in a brain it runs, and how long that works (2026-12-30, with brain_admin.py).

A chatbot, a bot account or a connection made by an account that runs a brain carries `made_by`: {"id", "created"}, the
account and the moment its record was made, since an id can be given out again. So does one the owner made once such an
account put its own key in it. A record without the key is the owner's, as every record was before, and nothing in this
file changes it.

- It works while its maker still runs that brain (`access.brain_admin`, asked again each time), on the same account.
  Otherwise it sleeps: a bot does not read or answer, a connection is not used. Nothing is deleted.
- The owner switches it on or saves it: `take_over`, the key goes and it is the owner's from then on.
- Its brain is deleted: `brain_deleted`, the one function both ways of deleting a brain call. What was made for it is
  switched off and marked `gone`: only the owner still sees it, also when a brain of the same name is made later.
  The owner's own bots and bot accounts of that brain go on exactly as before; they carry `old_brain`, which nobody
  sees, so that whoever runs a later brain of that name does not find them, their keys or their customers' chats there.
- The plugins that keep something per brain hear of the deletion (`ctx.on_brain_deleted`).
"""
from __future__ import annotations

import functools
import importlib
import sys
import threading
from pathlib import Path
from typing import Callable, List, Optional

import brain_ident
import identity
import localefmt

KEY = "made_by"
OLD = "old_brain"                 # True on the owner's own bot or bot account of a brain that was deleted
LEFT, GONE = "left", "gone"       # why a thing sleeps: its maker no longer runs the brain, the brain was deleted

# kind -> (store module, its lock, the list in its file)
_STORES = {"bot": ("chatbot_store", "_lock", "bots"), "account": ("channel_accounts", "_lock", "accounts"),
           "connection": ("mcp_store", "_LOCK", "connections")}

ON_CHANGE: list = []              # called with nothing after a brain was deleted: main.py stops what ran for it
_LISTENERS: dict = {}             # plugin slug -> its function (ctx.on_brain_deleted)
_guard = threading.Lock()


def stamp(user_id) -> dict:
    import accounts
    uid = identity.clean_user_id(user_id)
    return {"id": uid, "created": accounts.since(uid)}


def of(rec) -> Optional[dict]:
    """Who made a record, None when it is the owner's. A key that cannot be read is an account nobody has."""
    if not isinstance(rec, dict) or KEY not in rec:
        return None
    return rec[KEY] if isinstance(rec[KEY], dict) else {}


def gone(rec) -> bool:
    return bool((of(rec) or {}).get("gone"))


def past(rec) -> bool:
    """Left from a brain that was deleted, whoever made it: a brain made later under that name does not have it."""
    return gone(rec) or isinstance(rec, dict) and rec.get(OLD) is True


def name(rec) -> str:
    """The maker's shown name, or a few words when that account is no longer there."""
    import accounts
    made = of(rec) or {}
    uid = str(made.get("id") or "")
    now = accounts.get(uid) if uid else None
    return str(now["name"]) if now and now.get("created") == made.get("created") else localefmt.chu(
        "một tài khoản đã xoá", "a deleted account")


def brain_name(raw) -> str:
    """The name in the brain list of the brain a record names, "" when that folder is not there. Never the default
    brain in its place."""
    try:
        root = brain_ident.canonical(raw)
        if not root or not Path(root).is_dir():
            return ""
        import account_background
        return str(account_background._brain_facts(root)[2] or "")
    except Exception as e:  # noqa: BLE001 - in doubt, no brain
        print(f"[made_by] cannot name a brain: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


def _why(rec, brain: Callable[[], str]) -> str:
    made = of(rec)
    if made is None:
        return ""
    if made.get("gone"):
        return GONE
    import access
    import accounts
    uid, where = identity.clean_user_id(made.get("id")), brain()
    if not where:
        return GONE
    if not uid or uid == identity.OWNER_ID or not made.get("created") or accounts.since(uid) != made["created"]:
        return LEFT
    return "" if access.brain_admin(uid, where) else LEFT


def account_asleep(acc) -> str:
    """Why a bot account does not work now: LEFT, GONE, or "" when it does."""
    return _why(acc, lambda: brain_name((acc or {}).get("brain")))


def connection_asleep(conn) -> str:
    import mcp_store
    names = mcp_store.brains_of(conn) or ()
    return _why(conn, lambda: names[0] if len(names) == 1 else "")


def homeless(rec) -> bool:
    """One an account made for a brain whose folder is not there: the owner's pages show it with the default brain,
    and only a save there puts it to work again."""
    return of(rec) is not None and not brain_name(rec.get("brain"))


def concerns(bot) -> bool:
    """Does an account stand behind this bot: it made the bot, or an account the bot runs on."""
    b = bot if isinstance(bot, dict) else {}
    return KEY in b or any(isinstance(a, dict) and KEY in a for a in b.get("accounts") or [])


def to_settle(bot) -> bool:
    """Does the owner saving this bot change whose or where it is (`take_over`)."""
    b = bot if isinstance(bot, dict) else {}
    return concerns(b) or past(b) or any(past(a) for a in b.get("accounts") or [])


def bot_asleep(bot, account_id="") -> str:
    """Why a chatbot does not work now, "" when it does. `account_id`: on that account of it; without one, the bot
    sleeps when none of its accounts is left."""
    if not concerns(bot):
        return ""
    why = _why(bot, lambda: brain_name(bot.get("brain")))
    if why:
        return why
    accs = [a for a in bot.get("accounts") or [] if isinstance(a, dict)
            and (not account_id or a.get("id") == account_id)]
    states = [account_asleep(a) for a in accs]
    return states[0] if states and all(states) else ""


def shown(rec, asleep: str) -> dict:
    """What the owner's pages say of a record an account made: who, and why it sleeps."""
    return {"maker": {"name": name(rec), "asleep": asleep}}


def bot_shown(bot) -> dict:
    """The same for a bot of the owner's list: its own maker, else the maker of an account it runs on. One that sleeps
    reads as switched off, so one press on its switch makes it the owner's and starts it."""
    if not concerns(bot):
        return {}
    asleep, src = bot_asleep(bot), bot
    if KEY not in bot:
        held = [a for a in bot["accounts"] if KEY in a]
        src = next((a for a in held if account_asleep(a)), held[0])
    out = shown(src, asleep or ("" if src is bot else account_asleep(src)))
    if asleep:
        out["enabled"] = False
    return out


# ---- changing it ----

def _change(kind: str, fn: Callable[[dict], bool]) -> List[str]:
    """Run `fn` on every stored record of a kind, under its store's lock; the ids of those it changed."""
    module, lock, rows = _STORES[kind]
    store = importlib.import_module(module)
    with getattr(store, lock):
        data = store._load()
        hit = [str(r.get("id") or "") for r in data[rows] if isinstance(r, dict) and fn(r)]
        if hit:
            store._save(data)
    return hit


def _accounts_of_bot(bot_id) -> set:
    import chatbot_store
    return set(chatbot_store.account_ids_of(chatbot_store.get_bot(bot_id) or {}))


def take_over(kind: str, rec_id) -> None:
    """The owner switched it on, saved it or pressed the button for it: the owner's from now on. A bot brings the
    accounts it runs on. What was made for a brain that is gone is bound to it no longer: an account belongs to no
    brain, a connection to every brain, like the owner's others. What the owner had in a brain of that name before
    (`old_brain`) is part of the one there is now, once there is one."""
    import channel_accounts
    import mcp_store
    todo = [(kind, str(rec_id or ""))] + ([("account", a) for a in _accounts_of_bot(rec_id)] if kind == "bot" else [])
    for k, i in todo:
        lost = k == "account" and homeless(channel_accounts.get_account(i)) \
            or k == "connection" and connection_asleep(mcp_store.get_connection(i)) == GONE

        def drop(r, i=i, k=k, lost=lost):
            if r.get("id") != i:
                return False
            back = OLD in r and bool(brain_name(r.get("brain")))
            if back:
                r.pop(OLD)
            if KEY not in r:
                return back
            r.pop(KEY)
            if lost:
                r.update(brain="") if k == "account" else r.pop("brains", None)
            return True
        _change(k, drop)


def give(kind: str, rec_id, user_id) -> None:
    """The account answers for this record from now on: it put its own key in it, or it switched on what an account
    that no longer runs the brain had left asleep."""
    made = stamp(user_id)

    def put(r):
        if r.get("id") != rec_id or r.get(KEY) == made:
            return False
        r[KEY] = dict(made)
        return True
    _change(kind, put)


def wake(kind: str, rec, user_id) -> None:
    """An account that runs the brain now saved or switched on something: what slept because its maker left is its own
    from now on, a bot's accounts included."""
    asleep = {"bot": lambda b: _why(b, lambda: brain_name(b.get("brain"))), "account": account_asleep,
              "connection": connection_asleep}
    for k, r in [(kind, rec)] + ([("account", a) for a in rec.get("accounts") or []] if kind == "bot" else []):
        if KEY in r and asleep[k](r) == LEFT:
            give(k, r["id"], user_id)


# ---- a brain that was deleted ----

def on_brain_deleted(slug: str, fn: Callable) -> None:
    """One function per plugin: the same plugin loaded again (once per brain) replaces its own."""
    if not callable(fn):
        raise TypeError("the function to call must be callable")
    with _guard:
        _LISTENERS[str(slug)] = fn


def forget_listener(slug: str) -> None:
    with _guard:
        _LISTENERS.pop(str(slug), None)


def keep_listeners(loaded) -> list:
    """Drop the function of every plugin that is not in `loaded`; the plugins dropped."""
    with _guard:
        lost = [s for s in _LISTENERS if s not in loaded]
        for s in lost:
            _LISTENERS.pop(s)
    return lost


def brain_deleted(folder_name, root="", *, tell=True) -> bool:
    """The brain `folder_name` (its entry in the brain list) is no longer there; `root` is the folder it was, links
    followed. Marks what was made for it, switches off what accounts made, and tells the plugins (`tell`, off when nothing was
    deleted this time). May run again for the same deletion. True when a connection was switched off. Never raises: the
    brain is gone either way."""
    import mcp_store
    folder_name, root = str(folder_name or ""), str(root or "")

    def mark(r) -> bool:
        if KEY not in r:                  # the owner's own: it goes on as before, a later brain of that name has it not
            return past(r) is False and not r.update({OLD: True})
        if gone(r):
            return False
        r[KEY] = {**(of(r) or {}), "gone": True}
        if r.get("enabled"):
            r["enabled"] = False
        return True

    def here(r) -> bool:
        return bool(root and r.get("brain")) and brain_ident.canonical(r["brain"]) == root

    off = []
    steps = [lambda: _change("bot", lambda r: here(r) and mark(r)),
             lambda: _change("account", lambda r: here(r) and mark(r)),
             lambda: off.extend(mcp_store.switch_off_for_gone_brain(folder_name)),
             lambda: _change("connection", lambda r: mcp_store.brains_of(r) == (folder_name,)
                             # one the owner took over is an ordinary one of the owner's, switched off just above
                             and (mark(r) if KEY in r else r.pop("brains") is not None))]
    steps += list(ON_CHANGE)
    if tell:
        with _guard:
            steps += [functools.partial(fn, folder_name) for fn in _LISTENERS.values()]
    for step in steps:
        try:
            step()
        except Exception as e:  # noqa: BLE001 - one step that fails never stops the others
            print(f"[made_by] after deleting a brain: {type(e).__name__}: {e}", file=sys.stderr)
    return bool(off)
