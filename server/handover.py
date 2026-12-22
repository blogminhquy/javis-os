"""What an account owns, and handing it to someone else when the account is locked or leaves (2026-12-22).

The plugin that manages people (Javis Business) decides who leaves and who receives; the core only lists and moves,
through two narrow calls on the plugin context (`ctx.owned_items`, `ctx.hand_over`), for a bundled plugin or a plugin
of an installed pack. Every move writes one security log line.

What an account owns, per kind:
- "agents", "workflows": agent and workflow files it created in a brain (account_agents.py keeps the author outside
  the brain). Handing one over changes the author only; the file stays where it is.
- "loops": loops it made (the loop file's `account` key). Handed over, a loop is switched off and its report chat is
  cleared: the receiver (or the owner) reads it and switches it on.
- "reminders": its live reminders (`user_id`, `user_since`). Handed over, a reminder is paused with a reason and its
  report chat is cleared.
- "tasks": its unfinished Kanban jobs, not running (task_store.hand_over_user). Handed to the owner, a queued job is
  blocked until the owner reads it: text an account wrote never runs at the owner's reach unread.
- Customer inbox chats: the core keeps no per-chat assignee, so there is nothing to list or move ("unsupported").
- Its own Sub Brain moves with `own_sub_brain.transfer` (ctx.own_sub_brains().transfer), not here.

The receiver `to` is "" (or "owner") for the owner, or another existing account. Damaged data in one store does not
stop the others: its error is reported under `errors`. Nothing here asks the permission provider: the caller (the
plugin) already decided."""
from __future__ import annotations

import asyncio
import sys
import threading
import time
from pathlib import Path

import identity

KINDS = ("agents", "workflows", "loops", "reminders", "tasks")
UNSUPPORTED = ("inbox_chats",)
REASON = "handed over"
_lock = threading.Lock()


class HandoverError(ValueError):
    """`code`: unknown_account (no such account to hand from, or the owner), bad_receiver (`to` is not the owner nor an
    account, or is the account itself), bad_kind (a kind outside KINDS)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _features():
    import account_background
    return account_background._FEATURES


def _from(user_id) -> str:
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID:
        raise HandoverError("unknown_account")
    return uid


def _receiver(to, uid) -> str:
    raw = "" if to in (None, "") else to
    if not isinstance(raw, str):
        raise HandoverError("bad_receiver")
    if raw in ("", identity.OWNER_ID):
        return ""
    dest = identity.clean_user_id(raw)
    import accounts
    if not dest or dest == uid or not accounts.get(dest):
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


def owned(user_id) -> dict:
    """{"agents": [{"brain", "slug"}], "workflows": [...], "loops": [{"brain", "path", "id", "title", "enabled"}],
    "reminders": [{"brain", "path", "id", "title", "status"}], "tasks": [{"id", "title", "status", "brain", "path"}],
    "unsupported": ["inbox_chats"], "errors": {kind: text}}. Raises HandoverError("unknown_account") for the owner or
    an id that is not valid. Never raises for damaged data."""
    uid = _from(user_id)
    out = {k: [] for k in KINDS}
    out["unsupported"] = list(UNSUPPORTED)
    out["errors"] = {}
    try:
        import account_agents
        for a in account_agents.authors():
            if a.get("id") != uid:
                continue
            kind = "agents" if a.get("what") == account_agents.AGENT else "workflows"
            out[kind].append({"brain": a.get("brain", ""), "slug": a.get("slug", "")})
    except Exception as e:  # noqa: BLE001
        out["errors"]["agents"] = out["errors"]["workflows"] = f"{type(e).__name__}: {e}"
    try:
        import account_background
        items = account_background.own_items(uid)
        for lp in items.get("loops") or []:
            out["loops"].append({"brain": lp.get("brain_name", ""), "path": lp.get("brain", ""), "id": lp.get("id"),
                                 "title": lp.get("title", ""), "enabled": bool(lp.get("enabled"))})
        for r in items.get("reminders") or []:
            out["reminders"].append({"brain": r.get("brain_name", ""), "path": r.get("brain", ""), "id": r.get("id"),
                                     "title": r.get("title", ""), "status": r.get("status", "")})
        for t in items.get("tasks") or []:
            if t.get("status") in ("done", "cancelled", "archived"):
                continue
            out["tasks"].append({"id": t.get("id"), "title": t.get("title", ""), "status": t.get("status", ""),
                                 "brain": t.get("brain_name", ""), "path": t.get("brain", "")})
    except Exception as e:  # noqa: BLE001
        out["errors"]["loops"] = f"{type(e).__name__}: {e}"
    return out


# ---- moving ----

def _move_authors(uid, dest, what) -> list:
    import account_agents
    moved = []
    for a in account_agents.authors():
        if a.get("id") != uid or a.get("what") != what:
            continue
        if account_agents.set_author(a.get("brain", ""), what, a.get("slug", ""), dest):
            moved.append({"brain": a.get("brain", ""), "slug": a.get("slug", "")})
    return moved


def _move_loops(uid, dest) -> list:
    import account_background
    lf = _features().get("loops")
    if lf is None:
        return []
    moved = []
    for item in account_background.own_items(uid).get("loops") or []:
        root, slug = item.get("brain"), item.get("id")
        lp = lf.get_loop(root, slug)
        if not lp or not account_background.mine(lp, uid):
            continue
        lp["account"] = dest
        lp["account_since"] = account_background.since(dest) if dest else 0
        lp["enabled"] = False
        lp["owner_chat"] = ""
        lf.save_loop(root, lp)
        moved.append({"brain": item.get("brain_name", ""), "id": slug, "title": item.get("title", "")})
    return moved


def _under_reminder_lock(rf, fn):
    """Run `fn` while no coroutine of the reminder store writes: on the server's event loop under its write lock when
    called from another thread, else directly (on the loop itself nothing else runs between the read and the write)."""
    try:
        asyncio.get_running_loop()
        return fn()
    except RuntimeError:
        pass
    loop = None
    try:
        import main
        loop = main._MAIN_LOOP[0]
    except Exception:  # noqa: BLE001
        loop = None
    if loop is None or not loop.is_running():
        with _lock:
            return fn()

    async def locked():
        async with rf._io:
            return fn()
    return asyncio.run_coroutine_threadsafe(locked(), loop).result(timeout=30)


def _move_reminders(uid, dest) -> list:
    import account_background
    rf = _features().get("reminders")
    if rf is None:
        return []
    roots = {}
    for item in account_background.own_items(uid).get("reminders") or []:
        roots.setdefault(item.get("brain"), item.get("brain_name", ""))
    moved = []
    for root, label in roots.items():
        def edit(root=root, label=label):
            data = rf._load(root)
            out = []
            for r in data.get("reminders", []):
                if r.get("status") not in ("pending", "paused") or not account_background.mine(r, uid):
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
                out.append({"brain": label, "id": r.get("id"),
                            "title": str(r.get("label") or r.get("text") or "")[:160]})
            if out:
                rf._save(root, data)
            return out
        moved += _under_reminder_lock(rf, edit)
    return moved


def _move_tasks(uid, dest) -> list:
    tf = _features().get("tasks")
    if tf is None:
        return []
    moved = tf.store.hand_over_user(uid, dest)
    return [{"id": t["id"], "title": t["title"], "status": t["status"], "brain": _label(t["brain_root"])}
            for t in moved]


_MOVERS = {
    "agents": lambda uid, dest: _move_authors(uid, dest, "agent"),
    "workflows": lambda uid, dest: _move_authors(uid, dest, "workflow"),
    "loops": _move_loops,
    "reminders": _move_reminders,
    "tasks": _move_tasks,
}


def hand_over(user_id, to="", kinds=None, *, by="plugin") -> dict:
    """Hand what `user_id` owns of each kind in `kinds` (default: every kind) to `to` ("" or "owner" for the owner, or
    another account). Returns {"from", "to", "moved": {kind: [...]}, "errors": {kind: text}, "unsupported": [...]}. One
    security log line `handover`. Raises HandoverError for a bad account, receiver or kind; a store that fails is
    reported in `errors` and the rest still moves."""
    uid = _from(user_id)
    dest = _receiver(to, uid)
    want = _kinds(kinds)
    out = {"from": uid, "to": dest or identity.OWNER_ID, "moved": {}, "errors": {}, "unsupported": list(UNSUPPORTED)}
    for kind in want:
        try:
            out["moved"][kind] = _MOVERS[kind](uid, dest)
        except Exception as e:  # noqa: BLE001 - one damaged store never stops the others
            out["moved"][kind] = []
            out["errors"][kind] = f"{type(e).__name__}: {e}"
            print(f"[handover] {kind} of {uid}: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        import security_log
        counts = ", ".join(f"{k} {len(v)}" for k, v in out["moved"].items())
        security_log.record("handover", user=uid, detail=f"to {out['to']} by {by}: {counts}"
                            + (f"; errors: {', '.join(out['errors'])}" if out["errors"] else ""), source="handover")
    except Exception as e:  # noqa: BLE001
        print(f"[handover] log: {type(e).__name__}: {e}", file=sys.stderr)
    out["at"] = time.time()
    return out
