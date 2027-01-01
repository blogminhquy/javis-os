"""The tasks of the people on this Javis, and who sees and gives them (2026-12-31).

Whoever is in charge sees what each member is working on, and members of a team can give each other tasks. On the Tasks page:

- an account that is not the owner has a list of its own, tab "Mine", which it did not have before;
- the owner, and whoever is in charge of people, has a third tab "Of the team": one card per person, what they are doing,
  what is stuck or late, and a way to give a task;
- people of one team may give each other tasks, from the Tasks page or from the team chat. Both write the same record.

Only with a permission provider that declared the question kind "member_task" (access.py). Without one nothing here
answers and nothing on the page changes.

THE STORE is the engine of the owner's own tasks (my_tasks.MyTasks), a second instance of it whose "brain" is an account
id: one folder per account, `STATE_DIR/.member-tasks/<id>-<when the account was made>/Javis/my-tasks.json`, outside every
brain, so repeats, subtasks, tags, habits, reminders at the due time and the 07:30 list work the same and a fix there is a
fix here. A new account with a reused id starts with an empty folder. What a record carries on top:

    given     {"by": "owner" | account id, "since": when that account was made, "at": epoch, "team": core team id or "",
              "cid": the page's id of the gift}
    state     "" | "doing" | "stuck" | "back" (handed back to whoever gave it), with `state_at` and `why`
    private   True: nobody but its person ever gets it, not even as a number
    seen_at   when its person first had it on screen (the page says "New" until then)
    log       [{"at", "what", "by", "since", "text"}], newest last; `since` as in `given`, so words never pass to a later
              account with the same id

A task handed back leaves the person's list for the store's `back` list, where the engine never looks (no reminder, no late
mark), until whoever gave it gives it again, passes it on or drops it. `moved` in the store says who a task went to.

One task is "doing" at a time: starting another puts the first back, so "what is each one doing" has one answer. For a
repeating task `state` counts only on the day it was set.

WHO SEES A TASK of person P: P; never anyone else when it is private or a habit; the owner; whoever the provider lets view P;
whoever gave it; whoever the provider lets view the team it was given in (the lead). WHO CHANGES IT (title, notes, due
date, person, taking it back): only a given task, and then the owner, whoever gave it, the lead of its team, and whoever may
both view P and give to P. P itself starts it, says it is stuck, ticks it, hands it back and adds subtasks, and may not
rewrite or delete it. What P wrote for itself is P's: others read it, and may answer under it.

GIVING needs access.member_task_allowed(giver, "give", person=P), or a team both may enter (TeamApi.may_enter, asked here)
in which the provider lets the giver give. A task given in the team chat leaves one message there, whose card reads the
state when it is drawn; a change of state sends a frame, never another message. The stored text of that message names people
only, not the task: team messages by "system" are read by the team's agents, and a person's words must not steer them
(team_people.py).

Nothing here raises to a route: every operation answers {"ok": False, "code", "error"}.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

import access
import identity
import localefmt
import my_tasks

KIND = "member_task"
FOLDER = ".member-tasks"
DOING, STUCK, BACK = "doing", "stuck", "back"
STATES = ("", DOING, STUCK)              # what a person sets on its own task; "back" only through `hand_back`
LOG_MAX = 60
TEXT_MAX = 1000                          # a reason or an answer
PEOPLE_MAX = 30                          # people one gift may go to
OPEN_GIVEN_MAX = 300                     # open given tasks one person may hold
CARDS_MAX = 60                           # tasks one request of a team chat asks about
DONE_DAYS = 7                            # finished tasks a viewer still gets
SERIES_DAYS = 35                         # finished days of a repeat a viewer still gets
NEW_S = 600                              # how long a given task still reads "New" after its person first saw it
CALM_S = 60                              # a second answer from the same person within this does not ring again
BACK_MAX = 200                           # tasks handed back and still waiting for their giver, per person
TRASH_S = 600                            # how long a deleted task can be put back
MOVED_MAX = 300                          # tasks passed on, remembered so a chat card finds them
# What the person a task was given to may still set on it.
GIVEN_EDITS = ("subs", "tags", "star", "remind")
# What a giver sets on a new task, and may change later.
GIVE_FIELDS = ("title", "notes", "kind", "date", "time", "end", "repeat", "remind", "location")
_CID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
_TID = re.compile(r"^m_[A-Za-z0-9]{6,32}$")


@dataclass
class MemberTasksDeps:
    state_dir: Callable[[], Any]
    atomic_write_text: Callable[[str, str], None]
    tz: Callable[[], Any]
    # async (user_id, text, dedup, ring) -> one notice in that person's bell (the owner's too); ring False: a quiet one.
    notify: Optional[Callable[..., Any]] = None
    # () -> team_api.TeamApi, or None on a host without team chats.
    team_api: Optional[Callable[[], Any]] = None
    owner_name: Optional[Callable[[], str]] = None
    language: Optional[Callable[[str], str]] = None      # account id -> its language, for a notice it reads


class Refused(Exception):
    def __init__(self, code: str, vi: str, en: str, status: int = 400):
        super().__init__(code)
        self.code, self.vi, self.en, self.status = code, vi, en, status


# How a reminder of a person's own list is told from a notice about a task that others know of (`_tell`), in the bell.
OWN_REMINDER = "mtask:own:"
_TOLD = re.compile(r"^mtask:m_[A-Za-z0-9]{6,32}:")


def is_own_reminder(item) -> bool:
    """Is this bell item a reminder of somebody's own list? It can name a task kept private, so nobody who only looks at
    that person's screen gets it (account_view.py). One kept from before the marker counts too."""
    d = str((item or {}).get("dedup") or "")
    return str((item or {}).get("source") or "") == "mytask" and not _TOLD.match(d)


def on() -> bool:
    """Does this Javis have people's tasks at all: a provider that answers "member_task" is installed."""
    return access.kind_answered(KIND)


def has_own(user_id) -> bool:
    """Does this account have a task list of its own now. Never the owner (its lists live in its brains)."""
    uid = identity.clean_user_id(user_id)
    return bool(uid) and uid != identity.OWNER_ID and access.member_task_allowed(uid, "own")


def _not_found() -> Refused:
    return Refused("not_found", "Không thấy việc này.", "This task was not found.", 404)


def _plain(text) -> str:
    """What people typed, as text only: a notice may carry a block for the bell (notice_text.split_block), and nobody
    writes one of those into someone else's bell through a title or a reason."""
    return str(text or "").replace("<!--", "< !--")


def _no() -> Refused:
    return Refused("forbidden", "Bạn chưa được làm việc này.", "You may not do this.", 403)


class MemberTasks:
    def __init__(self, deps: MemberTasksDeps):
        self.deps = deps
        self._keys: list = []                 # the accounts the reminder pass visits, one at a time (tick)
        self._trash: dict = {}                # (account, task id) -> (when, the deleted task)
        self._telling: set = set()            # notices on their way (kept, so none is collected half sent)
        self.engine = my_tasks.MyTasks(my_tasks.MyTasksDeps(
            brain_root=self.root, atomic_write_text=deps.atomic_write_text, scheduler_brains=lambda: list(self._keys),
            notify=self._remind, tz=deps.tz, cards=False))

    # ---- where, when, in which words ----
    def root(self, user_id) -> str:
        """The folder of an account's store. Raises for anything that is not an existing account other than the owner
        (the engine's own fallback name "brain" included), so no store is ever made for it."""
        import accounts
        uid = identity.clean_user_id(user_id)
        made = accounts.since(uid) if uid and uid != identity.OWNER_ID else 0
        if not made:
            raise KeyError("not an account")
        return str(Path(self.deps.state_dir()) / FOLDER / f"{uid}-{int(made)}")

    def today(self) -> str:
        return datetime.now(self.deps.tz()).date().isoformat()

    def _day_of(self, ts) -> str:
        return datetime.fromtimestamp(float(ts or 0), self.deps.tz()).date().isoformat()

    @contextlib.contextmanager
    def _words(self, user_id):
        """Texts made inside are in the language of the person who will read them."""
        lang = ""
        try:
            lang = self.deps.language(user_id) if self.deps.language else ""
        except Exception:  # noqa: BLE001 - a language is decoration
            lang = ""
        token = localefmt.dat_ngon_ngu_yeu_cau(lang) if lang else None
        try:
            yield
        finally:
            if token is not None:
                localefmt.bo_ngon_ngu_yeu_cau(token)

    def name(self, user_id) -> str:
        if user_id == identity.OWNER_ID:
            try:
                got = str(self.deps.owner_name() or "") if self.deps.owner_name else ""
            except Exception:  # noqa: BLE001
                got = ""
            return got[:80] or localefmt.chu("Chủ máy", "The owner")
        import team_people
        return team_people.display_name(user_id) or str(user_id or "")

    # ---- the store (sync, under the engine's lock) ----
    def _load(self, uid) -> dict:
        data = self.engine.load(uid)
        if not isinstance(data.get("back"), list):
            data["back"] = []
        return data

    @staticmethod
    def _in(data, tid, back=False) -> Optional[dict]:
        rows = data["tasks"] + (data["back"] if back else [])
        return next((t for t in rows if isinstance(t, dict) and t.get("id") == tid), None)

    def _task(self, uid, tid, back=False) -> tuple:
        """(the store, one of its tasks), with `back` a task handed back too. Refused when it is not there."""
        data = self._load(uid)
        task = self._in(data, tid, back)
        if task is None:
            raise _not_found()
        return data, task

    @staticmethod
    def _drop(data, task) -> None:
        for k in ("tasks", "back"):
            data[k] = [t for t in data[k] if t is not task]

    @staticmethod
    def _since(by) -> int:
        import accounts
        return 0 if by == identity.OWNER_ID else int(accounts.since(by))

    def _gave(self, viewer, given) -> bool:
        """Is `viewer` who gave it: the same account, not a later one that took its id."""
        return bool(given) and given.get("by") == viewer and (
            viewer == identity.OWNER_ID or int(given.get("since") or 0) == self._since(viewer))

    def _state(self, task) -> str:
        """The state that counts now: that of a repeat only on the day it was set."""
        state = str(task.get("state") or "")
        if state in (DOING, STUCK) and task.get("repeat") and self._day_of(task.get("state_at")) != self.today():
            return ""
        return state

    def _set_state(self, task, state, why="") -> None:
        task["state"], task["state_at"], task["why"] = state, time.time(), str(why or "")[:TEXT_MAX]

    def _log(self, task, what, by, text="") -> None:
        row = {"at": time.time(), "what": what, "by": by, "since": self._since(by)}
        if not self._shared(task):
            row["own"] = True                     # written while nobody else knew of the task: it stays the person's
        if text:
            row["text"] = str(text)[:TEXT_MAX]
        task["log"] = (list(task.get("log") or []) + [row])[-LOG_MAX:]
        task["updated_at"] = row["at"]

    def _signed(self, log) -> list:
        """The rows of a log for a page. One written by an account that is gone since has no name (`by` ""), also when its
        id belongs to someone new."""
        out = []
        for e in log or []:
            row = {k: v for k, v in e.items() if k != "since"}
            by = e.get("by") or ""
            if by != identity.OWNER_ID and int(e.get("since") or 0) != self._since(by):
                row["by"] = ""
            out.append(row)
        return out

    def _when(self, task) -> str:
        """A due date as a notice says it: "17:00 today", "Jan 2"; "" without one."""
        day, at = task.get("date") or "", task.get("time") or ""
        if not day:
            return ""
        today = date.fromisoformat(self.today())
        d = date.fromisoformat(day)
        word = (localefmt.chu("hôm nay", "today") if d == today
                else localefmt.chu("ngày mai", "tomorrow") if d == today + timedelta(days=1) else f"{d.day}/{d.month}")
        return f"{at} {word}".strip()

    # ---- who may what ----
    def _teams(self, viewer) -> list:
        """The team chats that matter for giving: every open one for the owner, those a person may enter for a person, as
        {id, name, people: [account ids], view, give}."""
        api = self.deps.team_api() if self.deps.team_api else None
        if api is None or not api.exists():
            return []
        store, owner = api.teams(), viewer == identity.OWNER_ID
        rows = store.open_teams() if owner else [
            r["team"] for r in store.teams_of_person(viewer)
            if r["team"].get("status") != "archived" and api.may_enter(viewer, r["team"])]
        out = []
        for t in rows:
            tid = t["team_id"]
            people = [p["user_id"] for p in store.people(tid)]
            if not people:
                continue
            out.append({"id": tid, "name": t.get("name") or "", "people": people,
                        "view": owner or access.member_task_allowed(viewer, "view", team=tid),
                        "give": owner or access.member_task_allowed(viewer, "give", team=tid)})
        return out

    def _in_team(self, uid, tid) -> bool:
        api = self.deps.team_api() if self.deps.team_api else None
        team = api.teams().get(tid) if api is not None and tid and api.exists() else None
        return bool(team) and team.get("status") != "archived" and api.may_enter(uid, team)

    def _leads(self, viewer, tid) -> bool:
        """Is this viewer in charge of the team chat `tid` (it sees every task given there)."""
        return viewer == identity.OWNER_ID or (
            self._in_team(viewer, tid) and access.member_task_allowed(viewer, "view", team=tid))

    @staticmethod
    def _shared(task) -> bool:
        """May anyone but its person know of this task."""
        if not isinstance(task, dict) or (task.get("private") and not task.get("given")):
            return False
        return bool(task.get("given")) or not my_tasks.is_habit(task)

    def _sees(self, viewer, uid, task, full=None, led=None) -> bool:
        if not self._shared(task):
            return False
        given = task.get("given") or {}
        if viewer == identity.OWNER_ID or self._gave(viewer, given):
            return True
        if full if full is not None else access.member_task_allowed(viewer, "view", person=uid):
            return True
        tid = given.get("team") or ""
        return bool(tid) and (tid in led if led is not None else self._leads(viewer, tid))

    def _changes(self, viewer, uid, task, full=None, give=None, led=None) -> bool:
        """May this viewer change what the task is, or take it back: only a given one."""
        given = task.get("given") or {}
        if not given or not self._shared(task):
            return False
        if viewer == identity.OWNER_ID or self._gave(viewer, given):
            return True
        tid = given.get("team") or ""
        if tid and (tid in led if led is not None else self._leads(viewer, tid)):
            return True
        full = access.member_task_allowed(viewer, "view", person=uid) if full is None else full
        return bool(full) and bool(access.member_task_allowed(viewer, "give", person=uid) if give is None else give)

    def _give_through(self, viewer, uid, team="") -> Optional[str]:
        """How `viewer` may give `uid` a task: the id of the team it goes through, "" as the one in charge of that person,
        None when it may not. A team that is named is the only one tried."""
        import accounts
        if uid == viewer or uid == identity.OWNER_ID or not accounts.usable(uid) or not has_own(uid):
            return None
        if team:
            ok = self._in_team(viewer, team) and self._in_team(uid, team) and (
                viewer == identity.OWNER_ID or access.member_task_allowed(viewer, "give", person=uid, team=team))
            return team if ok else None
        if access.member_task_allowed(viewer, "give", person=uid):
            return ""
        for t in self._teams(viewer):
            if t["give"] and uid in t["people"] and self._in_team(uid, t["id"]) \
                    and access.member_task_allowed(viewer, "give", person=uid, team=t["id"]):
                return t["id"]
        return None

    def _in_charge(self, viewer, uid, task) -> bool:
        """Sees this task by its place (the owner, whoever views the person, the lead of its team), not as its giver only."""
        return viewer == identity.OWNER_ID or access.member_task_allowed(viewer, "view", person=uid) \
            or self._leads(viewer, (task.get("given") or {}).get("team") or "")

    def _knows(self, viewer, uid) -> bool:
        """Does this viewer meet that person anyway: in its charge, or in one of its teams. A refusal names nobody else."""
        return viewer == identity.OWNER_ID or access.member_task_allowed(viewer, "view", person=uid) \
            or any(uid in t["people"] for t in self._teams(viewer))

    def _gives_still(self, viewer, uid, task) -> bool:
        team = (task.get("given") or {}).get("team") or ""
        return self._give_through(viewer, uid, "") is not None or bool(team) and self._give_through(viewer, uid, team) is not None

    def _room(self, uid, data) -> None:
        """Room for one more given task, or Refused. The engine keeps the newest MAX_TASKS and lets the oldest go, so a full
        list first lets go of its oldest finished tasks, never of an open one of the person's own."""
        full = Refused("full", f"{self.name(uid)} đang có quá nhiều việc chưa xong.",
                       f"{self.name(uid)} already has too many open tasks.", 409)
        rows = [t for t in data["tasks"] if isinstance(t, dict)]
        if sum(1 for t in rows if t.get("given") and t.get("status") != "done") >= OPEN_GIVEN_MAX:
            raise full
        over = len(data["tasks"]) + 1 - my_tasks.MAX_TASKS
        if over > 0:
            old = [t for t in rows if t.get("status") == "done" and not t.get("repeat")][:over]
            if len(old) < over:
                raise full
            data["tasks"] = [t for t in data["tasks"] if not any(t is x for x in old)]

    # ---- the person's own list ----
    def own_page(self, uid, looking=False) -> dict:
        """The list of one person. `looking`: somebody else looks at that person's screen (account_view.py), so what it
        keeps to itself (private, habits, tags and stars, what was said about a task while it was private) stays out,
        also from every number, and nothing is marked as seen. An administrator gets the tasks they are in charge of."""
        data = self.engine.page(uid, visit=not looking)
        now, seen = time.time(), {}
        if looking:
            by = identity.held_viewer(uid)
            data["tasks"] = [dict({k: v for k, v in t.items() if k != "star"}, tags=[], project="",
                                  log=[e for e in t.get("log") or [] if not e.get("own")])
                             for t in data["tasks"] if self._shared(t) and (not by or self._in_charge(by, uid, t))]
            data.update(projects=[], coach={"date": "", "head": {}, "habits": {}}, clean={"days": {}, "over_clears": 0},
                        done_total=my_tasks.done_total(data["tasks"]))
        elif any(t.get("given") and not t.get("seen_at") for t in data["tasks"]):
            store = self._load(uid)
            for t in store["tasks"]:
                if t.get("given") and not t.get("seen_at"):
                    t["seen_at"] = seen[t["id"]] = now
            self.engine.save(uid, store)
            data["rev"] = store["rev"]
        names, rows = set(), []
        for t in data["tasks"]:
            row = dict(t, state=self._state(t))
            at = seen.get(t["id"]) or t.get("seen_at")
            if t.get("given") and not row["state"] and at and now - at < NEW_S:
                row["fresh"] = True
            if t.get("log"):
                row["log"] = self._signed(t["log"])
                names.update(e["by"] for e in row["log"])
            rows.append(row)
        data["tasks"] = rows
        data["names"] = {k: self.name(k) for k in names if k}
        data["me"] = uid
        return data

    def own(self, op, uid, p) -> tuple:
        """One change by the person itself. Returns (answer, what to tell others: a list of `_tell` events)."""
        eng, tid = self.engine, str(p.get("id") or "")
        clean = {k: v for k, v in p.items() if k not in ("chat_key", "chat_done", "from_javis", "prep", "brain")}
        if op == "new":
            res = eng.create(uid, clean)
            if res.get("ok") and p.get("private"):
                data, task = self._task(uid, res["task"]["id"])
                task["private"] = True
                eng.save(uid, data)
                res = {"ok": True, "task": task, "rev": data["rev"]}
            return res, []
        if op == "tag":
            return eng.project(uid, clean), []
        if op == "tag_delete":
            return eng.project_delete(uid, tid), []
        if op == "over_clear":
            return eng.over_clear(uid), []
        if op == "restore":
            when, task = self._trash.pop((uid, tid), (0, None))
            if task is None or time.time() - when > TRASH_S:
                raise _not_found()
            return eng.restore(uid, task), []
        data, task = self._task(uid, tid)
        given = task.get("given") or {}
        if op == "update":
            if given:
                clean = {k: v for k, v in clean.items() if k in GIVEN_EDITS or k == "id"}
                if len(clean) < 2:
                    raise Refused("given", "Việc được giao thì người giao mới sửa được.",
                                  "Only the person who gave this task can change it.", 403)
            habit, shared = my_tasks.is_habit(task), self._shared(task)
            res = eng.update(uid, clean)
            if res.get("ok") and not given:
                data, task = self._task(uid, tid)
                was, want = bool(task.get("private")), p.get("private")
                if "private" not in p:
                    # A habit is nobody else's business. When it stops being one it stays so until the person says otherwise.
                    want = was or (habit and not my_tasks.is_habit(task))
                task["private"] = bool(want)
                quiet = not shared and self._shared(task) and bool(task.get("why"))
                if quiet:                                   # a reason written for oneself does not go with it
                    self._set_state(task, "")
                if bool(want) != was or quiet:
                    eng.save(uid, data)
                    res = {"ok": True, "task": task, "rev": data["rev"]}
            return res, []
        if op == "delete":
            if given:
                raise Refused("given", "Việc được giao thì không xoá được. Bạn có thể trả lại kèm lý do.",
                              "A task given to you cannot be deleted. You can hand it back with a reason.", 403)
            res = eng.delete(uid, tid)
            if res.get("ok"):
                now = time.time()
                self._trash = {k: v for k, v in self._trash.items() if now - v[0] < TRASH_S}
                self._trash[(uid, tid)] = (now, res["task"])
            return res, []
        if op in ("check", "uncheck"):
            done = op == "check"
            res = eng.check(uid, tid, str(p.get("date") or ""), "me", done)
            if not res.get("ok"):
                return res, []
            data, task = self._task(uid, tid)
            self._set_state(task, "")
            self._log(task, "done" if done else "reopen", uid)
            eng.save(uid, data)
            return {"ok": True, "task": task, "rev": data["rev"]}, [(uid, task, "done" if done else "reopen", uid, "")]
        if op == "state":
            want, why = str(p.get("state") or ""), str(p.get("why") or "").strip()[:TEXT_MAX]
            if want not in STATES or (task.get("status") == "done" and want):
                raise Refused("bad", "Không đổi được trạng thái này.", "This state cannot be set.")
            if want == STUCK and not why:
                raise Refused("why", "Bạn đang kẹt ở đâu? Viết một câu để người giao biết.",
                              "What are you stuck on? Write one line so the giver knows.")
            for other in data["tasks"] if want == DOING else ():
                if isinstance(other, dict) and other is not task and self._state(other) == DOING:
                    self._set_state(other, "")
            self._set_state(task, want, why if want == STUCK else "")
            what = {DOING: "start", STUCK: "stuck", "": "pause"}[want]
            self._log(task, what, uid, why if want == STUCK else "")
            eng.save(uid, data)
            return {"ok": True, "task": task, "rev": data["rev"]}, [(uid, task, what, uid, why)]
        if op == "reply":
            text = self._text(p)
            self._log(task, "reply", uid, text)
            eng.save(uid, data)
            return {"ok": True, "task": task, "rev": data["rev"]}, [(uid, task, "reply", uid, text)]
        if op == "back":
            if not given:
                raise Refused("bad", "Việc này do bạn tự ghi.", "You wrote this task yourself.")
            text = self._text(p)
            if len(data["back"]) >= BACK_MAX:
                raise Refused("full", "Bạn đang trả lại quá nhiều việc, chờ người giao xem đã.",
                              "Too many tasks are waiting to be looked at after you handed them back.", 409)
            self._set_state(task, BACK, text)
            self._log(task, "back", uid, text)
            self._drop(data, task)
            data["back"].append(task)
            eng.save(uid, data)
            return {"ok": True, "rev": data["rev"]}, [(uid, task, "back", uid, text)]
        raise Refused("bad", "Không rõ thao tác.", "Unknown action.")

    @staticmethod
    def _text(p) -> str:
        text = str(p.get("text") or p.get("why") or "").strip()[:TEXT_MAX]
        if not text:
            raise Refused("text", "Bạn chưa viết gì.", "Nothing was written.")
        return text

    # ---- what a viewer sees ----
    def _shown(self, task, may, today) -> dict:
        """A task as someone other than its person gets it: nothing of its tags, stars or habit data."""
        keep = ("id", "kind", "title", "notes", "date", "time", "end", "repeat", "status", "done_at", "subs", "remind",
                "location", "created_at", "updated_at", "why", "state_at", "seen_at", "log")
        out = {k: task[k] for k in keep if task.get(k) not in (None, "", [], {}, 0)}
        out.setdefault("title", "")
        out["state"] = self._state(task)
        out["may"] = bool(may)
        log = self._signed([e for e in out.pop("log", []) if not e.get("own")])
        if log:
            out["log"] = log
        given = task.get("given") or {}
        if given:
            out["given"] = {k: given[k] for k in ("by", "at", "team") if given.get(k)}
        since = (date.fromisoformat(today) - timedelta(days=SERIES_DAYS)).isoformat()
        for k in ("done_dates", "skip_dates"):
            got = {d: v for d, v in (task.get(k) or {}).items() if d >= since}
            if got:
                out[k] = got if k == "skip_dates" else {d: {"at": (v or {}).get("at") or 0} for d, v in got.items()}
        return out

    def _recent(self, task) -> bool:
        return task.get("status") != "done" or time.time() - float(task.get("done_at") or 0) < DONE_DAYS * 86400

    def board(self, viewer) -> dict:
        """What the tab "Of the team" shows to `viewer`: the people it sees, their tasks it may see, and to whom it may give.
        `people` is empty for someone who sees nobody, and then the page has no such tab."""
        import accounts
        import team_people
        if not on():
            return {"ok": True, "on": False}
        owner, today = viewer == identity.OWNER_ID, self.today()
        teams = self._teams(viewer)
        led = {t["id"] for t in teams if t["view"]}
        people, give, names = [], [], {}
        by = identity.held_viewer(viewer)           # who looks at this viewer's screen (account_view.py), if not the owner
        for acc in accounts.listed():
            uid = acc["id"]
            if uid == viewer or acc.get("test"):
                continue
            if by and uid != by and not access.member_task_allowed(by, "view", person=uid):
                continue
            live = acc["status"] == "active" and has_own(uid)
            full = owner or access.member_task_allowed(viewer, "view", person=uid)
            may_give = live and (owner or access.member_task_allowed(viewer, "give", person=uid))
            mine = [t["id"] for t in teams if uid in t["people"]]
            try:
                store = self._load(uid)
                tasks = [t for t in store["tasks"] + store["back"] if isinstance(t, dict)]
            except Exception as e:  # noqa: BLE001 - one unreadable store never hides the others
                print(f"[member tasks] {uid}: {type(e).__name__}: {e}", file=sys.stderr)
                tasks = []
            rows = [self._shown(t, self._changes(viewer, uid, t, full, may_give, led), today) for t in tasks
                    if self._recent(t) and self._sees(viewer, uid, t, full, led)]
            if not live and not any(t.get("given") and t.get("status") != "done" for t in rows):
                continue                       # a locked account is listed only while work given to it is still open
            through = "" if may_give else next((t["id"] for t in teams if t["give"] and uid in t["people"]), None)
            if live and through is not None:
                give.append({"id": uid, "team": through})
            if not (full or rows or led.intersection(mine)):
                if live and through is not None:
                    names.setdefault(uid, "")
                continue
            for t in rows:
                for e in t.get("log") or []:
                    names.setdefault(e.get("by"), "")
                names.setdefault((t.get("given") or {}).get("by"), "")
            names.setdefault(uid, "")
            people.append({"id": uid, "full": bool(full), "open": live, "teams": mine, "tasks": rows})
        ids = {p["id"] for p in people} | {g["id"] for g in give}
        # A team everyone here is in says nothing about a person: no chip and no line for it.
        shown = [{"id": t["id"], "name": t["name"]} for t in teams
                 if ids.intersection(t["people"]) and not ids.issubset(t["people"])]
        return {"ok": True, "on": True, "me": viewer, "today": today, "people": people, "teams": shown, "give": give,
                "names": {k: self.name(k) for k in names if k},
                "faces": {k: team_people.avatar_url(k) for k in ids if team_people.avatar_url(k)}}

    def givable(self, viewer, team) -> list:
        """The people of a team chat this viewer may give a task to there, now."""
        row = next((t for t in self._teams(viewer) if t["id"] == team and t["give"]), None)
        return [uid for uid in (row or {}).get("people") or [] if self._give_through(viewer, uid, team) is not None]

    def find(self, uid, tid) -> tuple:
        """(account, task) of a task that may have been passed on to someone else since."""
        for _ in range(8):
            try:
                data = self._load(uid)
            except KeyError:
                break
            task = self._in(data, tid, back=True)
            if task is not None:
                return uid, task
            uid = str((data.get("moved") or {}).get(tid) or "")
            if not uid:
                break
        return "", None

    def cards(self, viewer, team, refs) -> dict:
        """The state of tasks given in a team chat, for the cards in it (anyone who may enter the team sees them), and whom
        of the team the viewer may give one (`give`, for the chat's own way to give; `refs` may be empty for that)."""
        if not on() or not self._in_team(viewer, team):
            raise _not_found()
        import team_people
        out, today = [], self.today()
        for uid, tid in refs[:CARDS_MAX]:
            who, task = self.find(uid, tid)
            given = (task or {}).get("given") or {}
            sees = task is not None and (who == viewer or self._sees(viewer, who, task))
            if given.get("team") != team or not (sees or given.get("posted")):
                out.append({"ref": [uid, tid], "gone": True})
                continue
            done = today in (task.get("done_dates") or {}) if task.get("repeat") else task.get("status") == "done"
            state = "done" if done else self._state(task)
            out.append({"ref": [uid, tid], "person": who, "id": tid, "name": self.name(who),
                        "avatar": team_people.avatar_url(who), "title": task.get("title") or "", "date": task.get("date") or "",
                        "time": task.get("time") or "", "repeat": task.get("repeat") or None, "state": state,
                        "at": (task.get("done_at") if done else task.get("state_at")) or 0,
                        # The reason was written to whoever gave it, not to the whole team.
                        "why": (task.get("why") or "") if state in (STUCK, BACK) and sees else "",
                        "mine": who == viewer, "sees": bool(sees),
                        "over": bool(not done and not task.get("repeat") and task.get("date") and task["date"] < today),
                        "may": self._changes(viewer, who, task)})
        give = self.givable(viewer, team)
        return {"ok": True, "cards": out, "me": viewer, "today": today, "give": give,
                "names": {k: self.name(k) for k in give}, "faces": {k: team_people.avatar_url(k) for k in give
                                                                    if team_people.avatar_url(k)}}

    # ---- giving, and what a giver does after ----
    def give(self, viewer, p) -> tuple:
        people = [identity.clean_user_id(x) for x in (p.get("people") if isinstance(p.get("people"), list) else [])]
        people = list(dict.fromkeys(x for x in people if x))
        team, cid = str(p.get("team") or ""), str(p.get("client_id") or "")
        if not people or len(people) > PEOPLE_MAX:
            raise Refused("people", "Chọn người làm trước đã.", "Choose who does it first.")
        body = {k: p[k] for k in GIVE_FIELDS if k in p}
        if not str(body.get("title") or "").strip():
            raise Refused("title", "Bạn chưa viết việc cần làm.", "Write what needs doing first.")
        cid = cid if _CID.match(cid) else ""
        through = {}
        for uid in people:                        # everyone is checked before anything is written
            via = self._give_through(viewer, uid, team)
            if via is None:
                if not self._knows(viewer, uid):
                    raise Refused("person", "Bạn chưa giao việc cho người này được.", "You cannot give this person a task.", 403)
                raise Refused("person", f"Bạn chưa giao việc cho {self.name(uid)} được.",
                              f"You cannot give {self.name(uid)} a task.", 403)
            self._room(uid, self._load(uid))
            through[uid] = via
        refs, told, say = [], [], bool(team) and p.get("say") is True
        for uid in people:
            data = self._load(uid)
            old = next((t for t in data["tasks"] + data["back"] if cid and isinstance(t, dict)
                        and (t.get("given") or {}).get("cid") == cid and self._gave(viewer, t["given"])), None)
            if old is not None:                   # the page sent it twice
                refs.append([uid, old["id"]])
                continue
            try:
                size = len(data["tasks"])
                self._room(uid, data)
                if len(data["tasks"]) != size:
                    self.engine.save(uid, data)
                res = self.engine.create(uid, body)
                if res.get("ok"):
                    data, task = self._task(uid, res["task"]["id"])
                    self._mark_given(task, viewer, through[uid], cid, say)
                    self._log(task, "given", viewer)
                    self.engine.save(uid, data)
            except OSError as e:                  # the ones before got theirs and hear of it; sent again, only the rest is new
                print(f"[member tasks] {uid}: {type(e).__name__}: {e}", file=sys.stderr)
                res = {"ok": False, "code": "store", "status": 503, "error": localefmt.chu(
                    "Chưa giao xong, thử lại sau giây lát.", "Not everyone has the task yet. Try again shortly.")}
            if not res.get("ok"):
                return res, told
            refs.append([uid, task["id"]])
            told.append((uid, task, "given", viewer, ""))
        return {"ok": True, "refs": refs, "say": team if say and told else ""}, told

    @staticmethod
    def _mark_given(task, by, team, cid="", posted=False) -> None:
        """`posted`: the team chat has a message about it, so everyone in that chat may see its card."""
        task["given"] = {"by": by, "since": MemberTasks._since(by), "at": time.time(), "team": team or "",
                         "posted": bool(team and posted)}
        if cid:
            task["given"]["cid"] = cid
        for k in ("private", "seen_at", "habit", "star", "reminded"):
            task.pop(k, None)

    def manage(self, op, viewer, p) -> tuple:
        """One change by someone other than the task's person."""
        uid, tid = identity.clean_user_id(p.get("person")), str(p.get("id") or "")
        if not uid or uid == identity.OWNER_ID or uid == viewer or not _TID.match(tid):
            raise _not_found()
        data, task = self._task(uid, tid, back=True)
        if not self._sees(viewer, uid, task):
            raise _not_found()
        eng, back = self.engine, task.get("state") == BACK
        if op == "reply":
            text = self._text(p)
            # Whoever only gave it writes to the person as long as it may give that person tasks.
            if not self._in_charge(viewer, uid, task) and not self._gives_still(viewer, uid, task):
                raise _no()
            self._log(task, "reply", viewer, text)
            eng.save(uid, data)
            return {"ok": True}, [(uid, task, "reply", viewer, text)]
        if not self._changes(viewer, uid, task):
            raise _no()
        # What the task says goes to its person as a new gift does: only from someone who may still give it one.
        if op in ("again", "update", "uncheck") and viewer != identity.OWNER_ID and not self._gives_still(viewer, uid, task):
            raise Refused("person", "Bạn chưa giao việc cho người này được.", "You cannot give this person a task.", 403)
        if op == "update" and "title" in p and not str(p.get("title") or "").strip():
            raise Refused("title", "Bạn chưa viết việc cần làm.", "Write what needs doing first.")
        if op == "again" or (op == "update" and back):
            # A task that was handed back goes to the same person once more, as it is or changed.
            if not back:
                raise Refused("bad", "Việc này chưa bị trả lại.", "This task was not handed back.")
            if not self._gives_still(viewer, uid, task):    # the owner too: a closed account, or one that left the team
                raise Refused("person", "Bạn chưa giao việc cho người này được.", "You cannot give this person a task.", 403)
            self._drop(data, task)
            self._room(uid, data)
            data["tasks"].append(task)
            self._set_state(task, "")
            for k in ("seen_at", "reminded"):
                task.pop(k, None)
            self._log(task, "given", viewer, str(p.get("text") or "").strip())
            eng.save(uid, data)
            if op == "update":
                res = eng.update(uid, dict({k: p[k] for k in GIVE_FIELDS if k in p and k != "kind"}, id=tid))
                if not res.get("ok"):
                    return res, []
                data, task = self._task(uid, tid)
            return {"ok": True}, [(uid, task, "given", viewer, "")]
        if back and op in ("check", "uncheck"):
            raise Refused("bad", "Việc này đang được trả lại, giao lại hoặc đổi người trước đã.",
                          "This task was handed back. Give it again or to someone else first.")
        if op == "update":
            before = (task.get("date"), task.get("time"))
            res = eng.update(uid, dict({k: p[k] for k in GIVE_FIELDS if k in p and k != "kind"}, id=tid))
            if not res.get("ok"):
                return res, []
            data, task = self._task(uid, tid)
            due = (task.get("date"), task.get("time")) != before
            task.pop("moves", None)                       # "moved n times" is about one's own promises
            if due:
                task.pop("reminded", None)
            # The date as stored: the page words it for whoever reads the log, on whatever day.
            self._log(task, "due" if due else "edit", viewer, f"{task.get('date') or ''} {task.get('time') or ''}".strip() if due else "")
            eng.save(uid, data)
            return {"ok": True}, [(uid, task, "due" if due else "edit", viewer, "")]
        if op in ("check", "uncheck"):
            done = op == "check"
            res = eng.check(uid, tid, str(p.get("date") or ""), "me", done)
            if not res.get("ok"):
                return res, []
            data, task = self._task(uid, tid)
            self._set_state(task, "")
            self._log(task, "done" if done else "reopen", viewer)
            eng.save(uid, data)
            return {"ok": True}, [(uid, task, "closed" if done else "reopen", viewer, "")]
        if op == "delete":
            self._drop(data, task)
            eng.save(uid, data)
            return {"ok": True}, [(uid, task, "gone", viewer, "")]
        if op == "move":
            to = identity.clean_user_id(p.get("to"))
            team = task["given"].get("team") or ""
            via = self._give_through(viewer, to, "") if to else None
            if via is None and to and team:
                via = self._give_through(viewer, to, team)
            if via is None or to == uid:
                raise Refused("person", "Bạn chưa giao việc cho người này được.", "You cannot give this person a task.", 403)
            dst = self._load(to)
            self._room(to, dst)
            # The next person gets the task, not what the one before wrote and did on it (subtasks are always its own).
            item = json.loads(json.dumps(task))
            for k in ("log", "subs", "done_dates", "skip_dates", "done_at", "moves"):
                item.pop(k, None)
            item["status"], item["done_dates"] = "open", {}
            # A card in the team chat keeps showing it only while its new person is in that team.
            keep = team if team and self._in_team(to, team) else via
            self._mark_given(item, viewer, keep, posted=bool(keep) and keep == team and bool(task["given"].get("posted")))
            item["tags"], item["project"] = [], ""         # tags belong to one person's list
            self._set_state(item, "")
            self._log(item, "given", viewer)
            dst["tasks"].append(item)
            (dst.get("moved") or {}).pop(tid, None)
            eng.save(to, dst)                              # the new one first: a crash leaves it twice, never lost
            self._drop(data, task)
            moved = dict(data.get("moved") or {}, **{tid: to})
            data["moved"] = dict(list(moved.items())[-MOVED_MAX:])
            eng.save(uid, data)
            return {"ok": True, "person": to}, [(uid, task, "gone", viewer, ""), (to, item, "given", viewer, "")]
        raise Refused("bad", "Không rõ thao tác.", "Unknown action.")

    # ---- telling the others ----
    async def _tell(self, events) -> None:
        """One notice to whoever a change is for, and one frame to the team chat the task was given in. Best effort: the
        change is already saved."""
        for uid, task, what, by, text in events:
            try:
                await self._notice(uid, task, what, by, text)
            except Exception as e:  # noqa: BLE001
                print(f"[member tasks] notice: {type(e).__name__}: {e}", file=sys.stderr)
            given = task.get("given") or {}
            if given.get("team"):
                await self._frame(given["team"], uid, task)

    async def _notice(self, uid, task, what, by, text) -> None:
        if not self.deps.notify:
            return
        given = task.get("given") or {}
        title = str(task.get("title") or "").strip()
        title = title if len(title) <= 120 else title[:117].rstrip() + "..."
        to, ring = "", True
        if what in ("given", "due", "gone", "closed") or (what in ("reply", "reopen") and by != uid):
            to, ring = uid, what in ("given", "due", "reply", "reopen")
        elif what in ("stuck", "back", "done", "reply") and given:
            to, ring = str(given.get("by") or ""), what != "done"
            if to != identity.OWNER_ID and not (access.account_open(to) and self._gave(to, given)):
                to = identity.OWNER_ID                     # whoever gave it is gone, or the id is someone else's now
        if not to or to == by:
            return
        if what == "reply":
            said = [e.get("at") or 0 for e in task.get("log") or [] if e.get("what") == "reply" and e.get("by") == by]
            ring = len(said) < 2 or said[-1] - said[-2] > CALM_S
        with self._words(to):
            who, when = self.name(by), self._when(task)
            due = localefmt.chu(f" Hạn {when}.", f" Due {when}.") if when else ""
            line = {
                "given": (f"Bạn được giao việc: {title}.", f"You were given a task: {title}."),
                "due": (f"Đổi hạn việc: {title}.", f"New due date: {title}."),
                "gone": (f"Việc này không còn là của bạn: {title}.", f"This task is no longer yours: {title}."),
                "closed": (f"{who} đã đánh dấu xong: {title}.", f"{who} marked it done: {title}."),
                "reopen": (f"{who} mở lại việc: {title}.", f"{who} reopened: {title}."),
                "stuck": (f"{who} đang kẹt việc \"{title}\": {text}", f"{who} is stuck on \"{title}\": {text}"),
                "back": (f"{who} trả lại việc \"{title}\": {text}", f"{who} handed back \"{title}\": {text}"),
                "done": (f"{who} đã xong: {title}.", f"{who} finished: {title}."),
                "reply": (f"{who} viết về việc \"{title}\": {text}", f"{who} wrote about \"{title}\": {text}"),
            }[what]
            body = localefmt.chu(*line) + (due if what in ("given", "due") else "")
            res = self.deps.notify(to, _plain(body), f"mtask:{task['id']}:{what}:{int(time.time() * 10)}", ring)
            if asyncio.iscoroutine(res):
                await res

    async def _frame(self, team, uid, task) -> None:
        """`{"type": "team_task", "team_id", "refs": [[person, id]]}` to the owner's page and to the people of the team; of a
        task the chat has no message about, only to those who see it."""
        api = self.deps.team_api() if self.deps.team_api else None
        if api is None:
            return
        frame = {"type": "team_task", "team_id": team, "refs": [[uid, task["id"]]]}
        posted = bool((task.get("given") or {}).get("posted"))

        def to_whom():
            t = api.teams().get(team) if api.exists() else None
            return [p["user_id"] for p in api.teams().people(team) if api.may_enter(p["user_id"], t) and (
                posted or p["user_id"] == uid or self._sees(p["user_id"], uid, task))] if t else []
        try:
            people = await asyncio.to_thread(to_whom)
            api.runner()._publish(frame)
            for person in people:
                api.send_to_person(person, frame)
        except Exception as e:  # noqa: BLE001
            print(f"[member tasks] team frame: {type(e).__name__}: {e}", file=sys.stderr)

    async def _say(self, viewer, team, refs) -> None:
        """The one message a task given in a team chat leaves there (`meta.kind` "task", drawn as a card)."""
        api = self.deps.team_api() if self.deps.team_api else None
        if api is None:
            return

        def post():
            t = api.teams().get(team)
            if t:
                # No names in the words: the owner's AI coworkers read this row, and a name is somebody else's words.
                # The card says who gave what to whom.
                api.runner()._post(t, localefmt.chu("Có việc vừa được giao trong team.", "A task was given in the team."),
                                   author_kind="system", meta={"kind": "task", "task": {"by": viewer, "refs": refs}})
        try:
            await api.io(post)
        except Exception as e:  # noqa: BLE001 - the task is given either way
            print(f"[member tasks] team message: {type(e).__name__}: {e}", file=sys.stderr)

    # ---- what the routes call ----
    async def _run(self, fn, *args) -> dict:
        try:
            async with self.engine._io:
                res = await asyncio.to_thread(fn, *args)
        except Refused as e:
            return {"ok": False, "code": e.code, "status": e.status, "error": localefmt.chu(e.vi, e.en)}
        except KeyError as e:                             # the account went away meanwhile
            print(f"[member tasks] KeyError: {e}", file=sys.stderr)
            res = _not_found()
            return {"ok": False, "code": res.code, "status": res.status, "error": localefmt.chu(res.vi, res.en)}
        except OSError as e:
            print(f"[member tasks] {type(e).__name__}: {e}", file=sys.stderr)
            return {"ok": False, "code": "store", "status": 503, "error": localefmt.chu(
                "Chưa đọc được danh sách việc, thử lại sau giây lát.", "The task list could not be read. Try again shortly.")}
        if isinstance(res, tuple):
            res, events = res
            if events:
                self._later(events)
        return res

    def _later(self, events) -> None:
        """Tell the others after the answer went out: a push or a Telegram message may take a while."""
        job = asyncio.ensure_future(self._tell(events))
        self._telling.add(job)
        job.add_done_callback(self._telling.discard)

    async def own_list(self, uid, looking=False) -> dict:
        return await self._run(self.own_page, uid, looking)

    async def own_op(self, op, uid, p) -> dict:
        return await self._run(self.own, op, uid, p)

    async def board_for(self, viewer) -> dict:
        return await self._run(self.board, viewer)

    async def cards_for(self, viewer, team, refs) -> dict:
        return await self._run(self.cards, viewer, team, refs)

    async def board_op(self, op, viewer, p) -> dict:
        if not on():
            return {"ok": False, "code": "off", "status": 404, "error": localefmt.chu("Chưa có phần này.", "Not available.")}
        if op != "give":
            return await self._run(self.manage, op, viewer, p)
        res = await self._run(self.give, viewer, p)
        team = res.pop("say", "")
        if res.get("ok") and team:
            await self._say(viewer, team, res["refs"])
        return res

    # ---- reminders ----
    async def _remind(self, _chat, text, brain="", dedup="", source="", ngan="") -> None:
        if self.deps.notify:
            res = self.deps.notify(brain, _plain(text), f"{OWN_REMINDER}{dedup}", True)
            if asyncio.iscoroutine(res):
                await res

    async def tick(self) -> int:
        """The reminder pass of every account that has a list: the morning list, due times, habits (MyTasks.tick), in that
        account's own language. A locked account, or one without the right any more, hears nothing."""
        if not on() or not (Path(self.deps.state_dir()) / FOLDER).is_dir():
            return 0
        import accounts
        sent = 0
        for acc in await asyncio.to_thread(accounts.listed):
            uid = acc["id"]
            try:
                if not self.engine._path(uid).exists() or not has_own(uid):
                    continue
                self._keys = [uid]
                with self._words(uid):
                    sent += await self.engine.tick()
            except Exception as e:  # noqa: BLE001 - one person's list never stops the others' reminders
                print(f"[member tasks] reminders of {uid}: {type(e).__name__}: {e}", file=sys.stderr)
            finally:
                self._keys = []
        return sent


def forget(user_id, state_dir=None) -> None:
    """The lists of a removed account go with it (accounts._forget_everywhere)."""
    import config
    uid = identity.clean_user_id(user_id)
    base = Path(state_dir or config.STATE_DIR) / FOLDER
    if not uid or not base.is_dir():
        return
    for d in base.iterdir():
        if re.fullmatch(re.escape(uid) + r"-\d+", d.name) and d.is_dir() and not d.is_symlink():
            shutil.rmtree(d, ignore_errors=True)


_FEATURE: Optional[MemberTasks] = None


def current() -> Optional[MemberTasks]:
    return _FEATURE


def install(deps: MemberTasksDeps) -> MemberTasks:
    global _FEATURE
    _FEATURE = MemberTasks(deps)
    return _FEATURE
