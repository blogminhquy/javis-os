"""What an account owns, and handing it to someone else when the account is locked or leaves (2026-12-22).

The plugin that manages people (Javis Business) decides who leaves and who receives; the core only lists and moves,
through two narrow calls on the plugin context (`ctx.owned_items`, `ctx.hand_over`), for a bundled plugin or a plugin
of an installed pack. Every move writes one security log line and leaves one notice in the receiver's bell.

What an account owns, per kind (`owned` and `hand_over` read the same lists):
- "agents", "workflows": agent and workflow files it created in a brain (account_agents.py keeps the author outside
  the brain, with the account's record `since`, so a later account with the same id owns none of them). Handing one
  over changes the author only; the file stays where it is.
- "loops": loops it made (the loop file's `account` key). Handed over, a loop is switched off and its report chats
  (`owner_chat`, `origin_chat`) are cleared: the receiver reads it and switches it on.
- "reminders": its live reminders (`user_id`, `user_since`). Handed over, a reminder is paused with a reason and its
  report chats are cleared.
- "tasks": its unfinished Kanban jobs (task_store.hand_over_user). A job in review keeps its status; every other one
  waits as blocked `handover` until its receiver reads it, so text the account wrote never runs with the receiver's
  rights unread. A running job is listed `pending`: it moves when it stops.
- Customer inbox chats: the core keeps no per-chat assignee, so there is nothing to list or move ("unsupported").
- Its own Sub Brain moves with `own_sub_brain.transfer` (ctx.own_sub_brains().transfer). Move it first when its loops
  go to the same receiver: a receiver gets only what lies in a brain it may open.

The receiver `to` is "" (or "owner") for the owner, or another open account. For an account receiver, an item in a
brain it may not open stays, and so does what would pass the per-account caps (account_background.MAX_LOOPS,
MAX_REMINDERS, MAX_QUEUED_JOBS); both are listed under `skipped` and named in `errors`. A store that cannot be read, or
is not bound in this process, is named in `errors[kind]` instead of looking empty. Nothing here asks the permission
provider about the move itself: the caller (the plugin) already decided."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import sys
import threading
import time
from pathlib import Path

import identity

KINDS = ("agents", "workflows", "loops", "reminders", "tasks")
UNSUPPORTED = ("inbox_chats",)
REASON = "handed over"
LOCK_WAIT_S = 30.0


class HandoverError(ValueError):
    """`code`: unknown_account (no such account to hand from, or the owner), bad_receiver (`to` is not the owner nor an
    open account, or is the account itself), bad_kind (a kind outside KINDS)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class _StoreError(Exception):
    """A store that cannot be read or reached: its kind goes to `errors`."""


def _features():
    import account_background
    return account_background._FEATURES


def _feature(name):
    f = _features().get(name)
    if f is None:
        raise _StoreError(f"the {name} store is not available in this process")
    return f


def _from(user_id) -> str:
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID:
        raise HandoverError("unknown_account")
    return uid


def _receiver(to, uid) -> str:
    if to is None:
        to = ""
    if not isinstance(to, str):
        raise HandoverError("bad_receiver")
    if to in ("", identity.OWNER_ID):
        return ""
    dest = identity.clean_user_id(to)
    import access
    import accounts
    if not dest or dest == uid or not accounts.get(dest) or not access.account_open(dest):
        raise HandoverError("bad_receiver")
    return dest


def _kinds(kinds) -> tuple:
    if kinds is None:
        return KINDS
    if isinstance(kinds, str):
        kinds = [kinds]
    if not isinstance(kinds, (list, tuple, set, frozenset)) or any(k not in KINDS for k in kinds):
        raise HandoverError("bad_kind")
    return tuple(k for k in KINDS if k in kinds)


def _label(root) -> str:
    try:
        import account_agents
        return account_agents.brain_name(root) or Path(str(root)).name
    except Exception:  # noqa: BLE001
        return Path(str(root)).name


# ---- reading each store, the same way for listing and for moving ----

def _authors(uid, what) -> list:
    import accounts
    import account_agents
    path = account_agents._authors_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as e:
        raise _StoreError(f"the author store cannot be read: {type(e).__name__}") from None
    try:
        d = json.loads(raw)
    except ValueError:
        raise _StoreError("the author store cannot be read") from None
    if not isinstance(d, dict):
        raise _StoreError("the author store cannot be read")
    since = accounts.since(uid)
    return [{"brain": a.get("brain", ""), "slug": a.get("slug", "")} for a in account_agents.authors()
            if a.get("id") == uid and a.get("what") == what and float(a.get("since") or 0) == since]


def _roots() -> list:
    import account_background
    lf = _features().get("loops")
    rf = _features().get("reminders")
    deps = (rf or lf)
    if deps is None:
        raise _StoreError("the brain list is not available in this process")
    out, seen = [], set()
    for brain in account_background._brains():
        try:
            root = str(Path(deps.deps.brain_root(brain)).resolve())
        except Exception:  # noqa: BLE001
            continue
        if root not in seen:
            seen.add(root)
            out.append(root)
    return out


def _reminder_data(rf, root) -> dict:
    """The reminder file of one brain, or _StoreError when it exists and cannot be read (the store's own `_load`
    reads a damaged file as empty)."""
    p = rf._path(root)
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"reminders": []}
    except OSError as e:
        raise _StoreError(f"{_label(root)}: reminders cannot be read ({type(e).__name__})") from None
    try:
        d = json.loads(text)
    except ValueError:
        d = None
    if not isinstance(d, dict) or not isinstance(d.get("reminders"), list):
        raise _StoreError(f"{_label(root)}: reminders cannot be read")
    return d


def _reminders(uid) -> tuple:
    """([{"brain", "path", "id", "title", "status"}], [damaged brain texts])."""
    import account_background
    rf = _feature("reminders")
    out, bad = [], []
    for root in _roots():
        try:
            data = _reminder_data(rf, root)
        except _StoreError as e:
            bad.append(str(e))
            continue
        for r in data.get("reminders", []):
            if isinstance(r, dict) and r.get("status") in ("pending", "paused") and account_background.mine(r, uid):
                out.append({"brain": _label(root), "path": root, "id": r.get("id"),
                            "title": str(r.get("label") or r.get("text") or "")[:160], "status": r.get("status")})
    return out, bad


def _loops(uid) -> list:
    import account_background
    lf = _feature("loops")
    out = []
    for root in _roots():
        for lp in lf.list_loops(root):
            if account_background.mine(lp, uid):
                out.append({"brain": _label(root), "path": root, "id": lp["slug"], "title": lp["name"][:160],
                            "enabled": bool(lp["enabled"])})
    return out


def _tasks(uid) -> list:
    tf = _feature("tasks")
    return [{"id": t["id"], "title": str(t.get("title") or "")[:160], "status": t["status"],
             "brain": _label(t["brain_root"]), "path": t["brain_root"], "pending": t["pending"]}
            for t in tf.store.owned_tasks(uid)]


def owned(user_id) -> dict:
    """{"agents": [{"brain", "slug"}], "workflows": [...], "loops": [{"brain", "path", "id", "title", "enabled"}],
    "reminders": [{"brain", "path", "id", "title", "status"}], "tasks": [{"id", "title", "status", "brain", "path",
    "pending"}], "unsupported": ["inbox_chats"], "errors": {kind: text}}. A task with `pending` is running: it moves
    when it stops. Raises HandoverError("unknown_account") for the owner or an id that is not valid. A store that
    cannot be read or is not bound in this process is named in `errors`, never raises."""
    uid = _from(user_id)
    out = {k: [] for k in KINDS}
    out["unsupported"] = list(UNSUPPORTED)
    out["errors"] = {}
    readers = {"agents": lambda: _authors(uid, "agent"), "workflows": lambda: _authors(uid, "workflow"),
               "loops": lambda: _loops(uid), "tasks": lambda: _tasks(uid)}
    for kind, read in readers.items():
        try:
            out[kind] = read()
        except _StoreError as e:
            out["errors"][kind] = str(e)
        except Exception as e:  # noqa: BLE001
            out["errors"][kind] = f"{type(e).__name__}: {e}"
    try:
        out["reminders"], bad = _reminders(uid)
        if bad:
            out["errors"]["reminders"] = "; ".join(bad)
    except _StoreError as e:
        out["errors"]["reminders"] = str(e)
    except Exception as e:  # noqa: BLE001
        out["errors"]["reminders"] = f"{type(e).__name__}: {e}"
    return out


# ---- what an account receiver may take ----

def _room(dest, kind) -> int:
    """How many more items of `kind` the receiver may hold (no limit for the owner)."""
    import account_background
    if not dest or kind not in ("task", "loop", "reminder"):
        return 1 << 30
    if kind == "task":
        tf = _feature("tasks")
        return max(0, account_background.MAX_QUEUED_JOBS - len(tf.store.owned_tasks(dest)))
    have = len(_loops(dest)) if kind == "loop" else len(_reminders(dest)[0])
    limit = account_background.MAX_LOOPS if kind == "loop" else account_background.MAX_REMINDERS
    return max(0, limit - have)


def _may_open(dest, root=None, brain=None) -> bool:
    if not dest:
        return True
    try:
        if root is not None:
            import account_background
            return account_background.brain_open(dest, root)
        import access
        return bool(brain) and access.brain_allowed(dest, brain)
    except Exception:  # noqa: BLE001 - in doubt, it stays
        return False


def _fit(items, dest, kind, where):
    """(items that move, [skipped with why]). `where(item)` gives (root, brain) for the brain check."""
    take, skipped = [], []
    room = _room(dest, kind) if dest else None
    for it in items:
        root, brain = where(it)
        if not _may_open(dest, root, brain):
            skipped.append({**it, "why": "brain"})
        elif room is not None and len(take) >= room:
            skipped.append({**it, "why": "cap"})
        else:
            take.append(it)
    return take, skipped


# ---- moving ----

def _move_authors(uid, dest, what):
    import account_agents
    take, skipped = _fit(_authors(uid, what), dest, what, lambda a: (None, a["brain"]))
    moved = [a for a in take if account_agents.set_author(a["brain"], what, a["slug"], dest)]
    return moved, skipped


def _move_loops(uid, dest):
    import account_background
    lf = _feature("loops")
    take, skipped = _fit(_loops(uid), dest, "loop", lambda x: (x["path"], None))
    moved = []
    for item in take:
        lp = lf.get_loop(item["path"], item["id"])
        if not lp or not account_background.mine(lp, uid):
            continue
        lp["account"] = dest
        lp["account_since"] = account_background.since(dest) if dest else 0
        lp["enabled"] = False
        lp["owner_chat"] = ""
        lp["origin_chat"] = ""
        lf.save_loop(item["path"], lp)
        moved.append({k: item[k] for k in ("brain", "id", "title")})
    return moved, skipped


def _under_reminder_lock(rf, fn):
    """Run `fn` holding the reminder store's write lock, never without it.

    On the server's event loop itself `fn` runs at once when nobody holds the lock (it is synchronous, so nothing can
    interleave); when somebody does, the store is busy. From another thread it is handed to the event loop under the
    lock and waited for at most LOCK_WAIT_S; past that it is called off and can no longer apply later. With no event
    loop running the store cannot be reached."""
    try:
        asyncio.get_running_loop()
        on_loop = True
    except RuntimeError:
        on_loop = False
    if on_loop:
        if rf._io.locked():
            raise _StoreError("the reminder store is busy, try again")
        return fn()
    try:
        import main
        loop = main._MAIN_LOOP[0]
    except Exception:  # noqa: BLE001
        loop = None
    if loop is None or not loop.is_running():
        raise _StoreError("the reminder store is not reachable from here")
    gate = threading.Lock()
    state = {"dead": False, "ran": False}

    async def locked():
        async with rf._io:
            with gate:
                if state["dead"]:
                    return None
                state["ran"] = True
            return fn()
    fut = asyncio.run_coroutine_threadsafe(locked(), loop)
    try:
        return fut.result(timeout=LOCK_WAIT_S)
    except concurrent.futures.TimeoutError:
        with gate:
            started = state["ran"]
            state["dead"] = True
        if started:
            return fut.result()     # fn is synchronous and already running: it ends soon, and its answer counts
        fut.cancel()
        raise _StoreError("the reminder store did not answer in time; nothing changed there") from None


def _move_reminders(uid, dest):
    import account_background
    rf = _feature("reminders")
    items, bad = _reminders(uid)
    take, skipped = _fit(items, dest, "reminder", lambda x: (x["path"], None))
    wanted = {}
    for it in take:
        wanted.setdefault(it["path"], set()).add(it["id"])
    moved = []
    for root, ids in wanted.items():
        def edit(root=root, ids=ids):
            data = _reminder_data(rf, root)
            out = []
            for r in data.get("reminders", []):
                if (not isinstance(r, dict) or r.get("id") not in ids or r.get("status") not in ("pending", "paused")
                        or not account_background.mine(r, uid)):
                    continue
                if dest:
                    r["user_id"], r["user_since"] = dest, account_background.since(dest)
                else:
                    r.pop("user_id", None)
                    r.pop("user_since", None)
                r["status"] = "paused"
                r["paused_reason"] = REASON
                for key in ("chat_id", "origin_chat"):
                    if key in r:
                        r[key] = ""
                out.append({"brain": _label(root), "id": r.get("id"),
                            "title": str(r.get("label") or r.get("text") or "")[:160]})
            if out:
                rf._save(root, data)
            return out
        moved += _under_reminder_lock(rf, edit) or []
    if bad:
        raise _Partial(moved, skipped, "; ".join(bad))
    return moved, skipped


class _Partial(Exception):
    """Some of a kind moved, some of its store could not be read."""

    def __init__(self, moved, skipped, why):
        super().__init__(why)
        self.moved, self.skipped = moved, skipped


def _move_tasks(uid, dest):
    tf = _feature("tasks")
    take, skipped = _fit(_tasks(uid), dest, "task", lambda x: (x["path"], None))
    if not take:
        return [], skipped
    moved = tf.store.hand_over_user(uid, dest, ids=[t["id"] for t in take])
    return [{"id": t["id"], "title": t["title"], "status": t["status"], "brain": _label(t["brain_root"]),
             "pending": t["pending"]} for t in moved], skipped


_MOVERS = {
    "agents": lambda uid, dest: _move_authors(uid, dest, "agent"),
    "workflows": lambda uid, dest: _move_authors(uid, dest, "workflow"),
    "loops": _move_loops,
    "reminders": _move_reminders,
    "tasks": _move_tasks,
}


def _notify(uid, dest, moved) -> None:
    """One notice in the receiver's bell (the owner's when `dest` is "")."""
    n = sum(len(v) for v in moved.values())
    if not n:
        return
    try:
        import accounts
        import inbox
        import localefmt
        name = str((accounts.get(uid) or {}).get("name") or uid)
        text = localefmt.chu(
            f"Bạn được giao lại {n} việc của {name}. Việc lặp đang tắt, nhắc hẹn đang dừng, việc trên bảng chờ bạn "
            "đọc rồi mới chạy.",
            f"{n} items of {name} were handed to you. Loops are off, reminders paused, and board jobs wait for you "
            "to read them before they run.")
        inbox.add(text, kind="system", title=localefmt.chu("Bàn giao việc", "Work handed over"), level="important",
                  source="handover", user_id=dest or None, group="handover")
    except Exception as e:  # noqa: BLE001 - the move is done; the log line still names it
        print(f"[handover] notice: {type(e).__name__}: {e}", file=sys.stderr)


def hand_over(user_id, to="", kinds=None, *, by="plugin") -> dict:
    """Hand what `user_id` owns of each kind in `kinds` (default: every kind) to `to` ("" or "owner" for the owner, or
    another open account). Returns {"from", "to", "moved": {kind: [...]}, "skipped": {kind: [{..., "why": "brain" |
    "cap"}]}, "errors": {kind: text}, "unsupported": [...], "at"}. A moved task with `pending` is running and moves
    when it stops. One security log line `handover` and one bell notice for the receiver. Raises HandoverError for a
    bad account, receiver or kind; a store that fails is named in `errors` and the rest still moves."""
    uid = _from(user_id)
    dest = _receiver(to, uid)
    want = _kinds(kinds)
    out = {"from": uid, "to": dest or identity.OWNER_ID, "moved": {}, "skipped": {}, "errors": {},
           "unsupported": list(UNSUPPORTED)}
    for kind in want:
        try:
            out["moved"][kind], out["skipped"][kind] = _MOVERS[kind](uid, dest)
        except _Partial as e:
            out["moved"][kind], out["skipped"][kind] = e.moved, e.skipped
            out["errors"][kind] = str(e)
        except _StoreError as e:
            out["moved"][kind], out["skipped"][kind] = [], []
            out["errors"][kind] = str(e)
        except Exception as e:  # noqa: BLE001 - one damaged store never stops the others
            out["moved"][kind], out["skipped"][kind] = [], []
            out["errors"][kind] = f"{type(e).__name__}: {e}"
            print(f"[handover] {kind} of {uid}: {type(e).__name__}: {e}", file=sys.stderr)
        left = out["skipped"].get(kind) or []
        if left and kind not in out["errors"]:
            why = sorted({x["why"] for x in left})
            out["errors"][kind] = (f"{len(left)} not moved: " + ", ".join(
                {"brain": "the receiver may not open that brain", "cap": "the receiver holds the most allowed"}[w]
                for w in why))
    try:
        import security_log
        counts = ", ".join(f"{k} {len(v)}" for k, v in out["moved"].items())
        security_log.record("handover", user=uid, detail=f"to {out['to']} by {by}: {counts}"
                            + (f"; errors: {', '.join(out['errors'])}" if out["errors"] else ""), source="handover")
    except Exception as e:  # noqa: BLE001
        print(f"[handover] log: {type(e).__name__}: {e}", file=sys.stderr)
    _notify(uid, dest, out["moved"])
    out["at"] = time.time()
    return out
