"""Teams and the pack that keeps their people (2026-12-31).

Javis itself has one person, the owner. An installed pack that adds more people (Javis Business) keeps who they are and
what each may do, signed and checked in its own data. The Team page is Javis's own, one page for everybody, so the two
meet here:

- **The pack answers the "team" question** (access.team_rights) for each person and team: read, write, send files, call
  AI coworkers, put people in, take messages down, run the team.
- **The pack keeps who is in a team.** When the owner, or someone with the right to, adds, removes or promotes a person
  on the Team page, the page's route hands that change to the pack (`change`), which checks it and keeps it, and Javis
  then mirrors the people it is told about into `team_people` (`Teams.set_people`): from when each one reads the chat,
  up to where they have read, whether they muted it. Without a pack the owner's own routes keep working as they did.
- **The pack may keep a team of its own**, found again by its own key: the company's team that everyone is in, listed
  first in every brain (`Teams.ensure`).

`ctx.teams()` (plugins_host.py) gives a pack the `Teams` object below, and `ctx.register_team_people(handler)` its side
of it. Both are for bundled plugins and installed packs only.

The handler, every call from a worker thread:
- `change(actor, team_id, user_id, op)`: `actor` ("owner" or an account id) wants `user_id` "add"ed, "remove"d, made
  "lead" or back to "member", or "leave" (actor and user_id are the same). It checks, keeps it, calls `set_people` for
  the team and returns. A refusal is a `Refused` (or any exception with `text` and `status`), whose words the page shows.
- `addable(actor, team_id)`: [{"user_id", "name"}], the people this actor may add now.
- `removable(actor, team_id)`: a set of account ids this actor may take out now.
- `changed(team_id, what, actor)`: `actor` did something to a team on Javis's side: "made", "renamed", "archived",
  "opened". Best effort, nothing to answer.
- `deleting(team_id, actor)`: this team is about to be deleted for good; whatever its people had from it must end now. When it
  raises, the team is not deleted.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Any, Callable, Optional

import localefmt

OPS = ("add", "remove", "lead", "member", "leave")
_lock = threading.Lock()
_holder: tuple = ("", None)          # (plugin slug, handler): one at a time, like the permission provider


class Refused(Exception):
    """A change the pack refuses: the words for the page and the HTTP status."""

    def __init__(self, text: str, status: int = 403):
        super().__init__(text)
        self.text = str(text)
        self.status = status if isinstance(status, int) and 400 <= status <= 599 else 403


class NotReady(RuntimeError):
    """Javis has not set up its Team page yet (right after a start): try again in a moment."""


# ---- the pack's side ----

def register(slug: str, handler: Any) -> None:
    global _holder
    if not callable(getattr(handler, "change", None)):
        raise TypeError("a team people handler needs a change() method")
    with _lock:
        held, old = _holder
        if old is not None and held != slug:
            raise ValueError(f"team people are already kept by {held!r}")
        _holder = (str(slug), handler)


def unregister(slug: str) -> None:
    global _holder
    with _lock:
        if _holder[0] == str(slug):
            _holder = ("", None)


def holder() -> str:
    """The slug of the pack that keeps team people, "" when none does."""
    return _holder[0]


def _handler():
    """The handler, only while its plugin is also the permission provider and declared the kind "team": a pack that
    was turned off, or an older one, keeps nobody."""
    slug, handler = _holder
    if handler is None:
        return None
    import access
    if not access.provider_active() or access.provider_name() != slug or "team" not in access.provider_kinds():
        return None
    return handler


def active() -> bool:
    """Is there a pack that keeps team people now. This is what turns the people part of the Team page on."""
    try:
        return _handler() is not None
    except Exception:  # noqa: BLE001 - in doubt the page stays the owner's alone
        return False


def change(actor: str, team_id: str, user_id: str, op: str) -> None:
    """Hand a change of a team's people to the pack. Raises Refused with words for the page."""
    if op not in OPS:
        raise ValueError(f"unknown change {op!r}")
    handler = _handler()
    if handler is None:
        raise Refused(localefmt.chu("Phần nhiều người chưa bật trên máy này.",
                                    "This Javis is not set up for more people."), 409)
    try:
        handler.change(str(actor), str(team_id), str(user_id), op)
    except Refused:
        raise
    except Exception as e:  # noqa: BLE001
        text = getattr(e, "text", None)
        if isinstance(text, str) and text:
            raise Refused(text, getattr(e, "status", 0)) from e
        print(f"[team people] {type(e).__name__}: {e}", file=sys.stderr)
        raise Refused(localefmt.chu("Chưa đổi được. Thử lại sau ít phút.", "Not changed. Try again in a few minutes."),
                      500) from e


def addable(actor: str, team_id: str) -> list:
    return _ask("addable", [], actor, team_id)


def removable(actor: str, team_id: str) -> set:
    return set(_ask("removable", [], actor, team_id))


def _ask(name: str, empty: Any, *args) -> Any:
    """One reading question. No pack, no such method, or one that fails: `empty`."""
    try:
        fn = getattr(_handler(), name, None)
        return list(fn(*[str(a) for a in args]) or []) if callable(fn) else empty
    except Exception as e:  # noqa: BLE001
        print(f"[team people] {name}: {type(e).__name__}: {e}", file=sys.stderr)
        return empty


def changed(team_id: str, what: str, actor: str = "owner") -> None:
    try:
        fn = getattr(_handler(), "changed", None)
        if callable(fn):
            fn(str(team_id), str(what), str(actor))
    except Exception as e:  # noqa: BLE001
        print(f"[team people] {what} {team_id}: {type(e).__name__}: {e}", file=sys.stderr)


def deleting(team_id: str, actor: str = "owner") -> None:
    """Before a team is deleted. Raises Refused when the pack could not end what its people had from it."""
    handler = _handler()
    fn = getattr(handler, "deleting", None)
    if not callable(fn):
        return
    try:
        fn(str(team_id), str(actor))
    except Exception as e:  # noqa: BLE001
        print(f"[team people] deleting {team_id}: {type(e).__name__}: {e}", file=sys.stderr)
        raise Refused(getattr(e, "text", "") or localefmt.chu(
            "Chưa xoá được team vì chưa thu lại được quyền của người trong team. Thử lại sau ít phút.",
            "The team was not deleted: what its people had from it could not be taken back. Try again in a few minutes."),
            500) from e


# ---- Javis's side, for a pack ----

class Teams:
    """What a pack may do with the Team page's teams (`ctx.teams()`). Every call blocks: use a worker thread. Each one
    raises NotReady while Javis is still starting."""

    Refused = Refused
    NotReady = NotReady

    def __init__(self, slug: str, ops: Optional[Callable] = None):
        self._slug, self._find = str(slug), ops

    def _ops(self):
        if self._find is not None:
            got = self._find()
        else:
            import team_api
            got = team_api.current()
        if got is None:
            raise NotReady("the Team page is not ready yet")
        return got

    @staticmethod
    def _row(ops, t: dict) -> dict:
        return {"id": t["team_id"], "name": t["name"], "status": t["status"], "brain": ops.api.brain_name(t["brain_id"]),
                "key": t.get("kept_key") or "", "kept_by": t.get("kept_by") or "", "made_by": t.get("created_by") or "owner",
                "created": t["created_at"]}

    def listed(self) -> list:
        """Every team of every brain: [{"id", "name", "status" ("active" | "paused" | "archived"), "brain" (its name in
        the brain list), "key" (yours, "" for a team you did not make), "kept_by", "made_by", "created"}]."""
        ops = self._ops()
        return [self._row(ops, t) for t in ops.api.teams().all_teams()] if ops.api.exists() else []

    def get(self, team_id: str) -> Optional[dict]:
        ops = self._ops()
        t = ops.api.teams().get(team_id) if ops.api.exists() else None
        return self._row(ops, t) if t else None

    def ensure(self, key: str, name: str, *, brain: str = "", everywhere: bool = False) -> dict:
        """The team you know by `key`, made when it is not there: no AI coworker in it, so writing there is people
        talking. `brain`: the name of the brain whose Team page lists it, "" for the default one. `everywhere`: it heads
        the Team page of every brain and cannot be archived or deleted while you are on."""
        ops = self._ops()
        return self._row(ops, ops.ensure_kept(self._slug, str(key), str(name), str(brain or ""), bool(everywhere)))

    def set_people(self, team_id: str, people: dict, told: Optional[dict] = None) -> dict:
        """The people of a team are exactly these: {account id: joined at (epoch seconds), the moment from which they
        read the chat}. `told`: {account id: {"event", "by", "by_name"}} for changes worth a line in the chat ("joined",
        "left", "removed", "lead", "member"). Open pages follow at once. {"added": [...], "removed": [...]}."""
        return self._ops().set_people(str(team_id), dict(people or {}), dict(told or {}), by=self._slug)

    def bring(self, team_id: str, messages: list, marks: Optional[dict] = None, muted=()) -> dict:
        """Move an older chat into this team, in order, each message with its own time and author: [{"id" (yours, so a
        second run adds nothing twice), "ts", "author" (account id or "owner"), "name" (of an author whose account is
        gone), "text", "files": [{"path", "name"}],
        "people": [account ids it names], "gone": {"by", "name"}, "event": {...}}]. `marks`: {account id or "owner":
        your id of the last message they read}; `muted`: who had it on mute. {"moved": n, "files": n, "lost": [names of
        files that could not be copied]}. Nobody is told about these messages."""
        return self._ops().bring(str(team_id), self._slug, list(messages or []), dict(marks or {}), list(muted or []))


def path_ok(path: Any) -> bool:
    try:
        return Path(str(path)).is_file()
    except OSError:
        return False
