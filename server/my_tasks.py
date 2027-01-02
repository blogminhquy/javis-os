"""The owner's own tasks for the Tasks page, tab "Mine" (0.423.0). Spec: docs/dev/2026-10-nhiem-vu-spec.md 8.2.

One JSON store per brain at <brain>/Javis/my-tasks.json:

    {"tasks": [...], "projects": [...], "rev": n}

0.463.0: the page calls `projects` TAGS. A task carries `tags` (a list of tag ids, several allowed); the old single
`project` field is kept equal to the first tag so older readers still work, and a store written before 0.463.0 is
read with tags = [project]. `subs` is the task's subtask list [{t, done}], only for the owner's own tasks; a
repeating task starts each occurrence with its subtasks open again (the ticked ones are kept on that day's
`done_dates` entry so unticking the occurrence puts them back).

A repeating task is ONE record; each finished occurrence is a key of `done_dates` ("YYYY-MM-DD" ->
{"at": epoch, "by": "me" | "javis"}). The missed occurrence shown under Overdue, streaks and the like are
computed from the schedule and `done_dates` (the page does it, see dashboard/tasks.js), never stored.

Routes (all JSON bodies, `brain` like the other stores):
    GET  /my-tasks?brain                      -> {ok, tasks, projects, rev, coach, clean, done_total}
    POST /my-tasks                            create a task, -> {ok, task}
    POST /my-tasks/update   {id, ...fields}   -> {ok, task}
    POST /my-tasks/check    {id, date?, by?}  done (one occurrence of a repeating task when `date`)
    POST /my-tasks/uncheck  {id, date?}
    POST /my-tasks/delete   {id}
    POST /my-tasks/restore  {task}            put a deleted task back (undo)
    POST /my-tasks/move     {id, from_brain, to_brain, copy?}
    POST /my-tasks/project  {id?, name, color, pinned, order}   create or update a tag
    POST /my-tasks/project  {order_ids: [...]}                  put the tags in this order
    POST /my-tasks/project/delete {id}        its tasks keep living, without that tag
    GET  /my-tasks/calendar?brain&days        read-only Google Calendar events (0.427.0), see gcal_read.py
    POST /my-tasks/mark     {kind: "over_clear"}   count one clearing of every overdue task (badge)

2026-11-04 ("Nhịp hôm nay"): a task may carry `star` (a priority of its day, at most 3 a day, the page enforces it)
and a repeat `skip_dates` ({date: epoch}: times skipped on purpose, they count as handled but never as done). The store
keeps `clean` = {days: {date: "c"|"i"|"x"|"e"}, over_clears: n}, see `judge_clean_days`.

Habit coach (0.427.0): once a day the background model ("Javis Core") writes the habit lines the page and the
reminders use, into <brain>/Javis/habit-coach.json, and learns which style of nudge was followed by the habit
being done that day (see `coach_prompt`). No model, or a bad answer: the fixed lines stay.
"""
from __future__ import annotations

import asyncio
import calendar
import json
import json_store
import kept
import math
import re
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, Body, Query

import localefmt

STORE = "my-tasks.json"
MAX_TASKS = 2000
HABIT_DAYS = 1500                        # days a habit's chain is counted over, here and on the page (habitCalc)
MAX_DONE_DATES = 800            # per repeating task: a bit over two years of daily ticks
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^\d{2}:\d{2}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
KINDS = ("task", "appt")
UNITS = ("day", "week", "month", "year")
REMINDS = ("auto", "time", "off")
MAX_TAGS = 20                   # tags on one task
MAX_SUBS = 100                  # subtasks on one task
MAX_SKIPS = 400                 # skipped times kept on one repeating task
CLEAN_BACK = 60                 # how far back the first clean-day judge looks (days)
CLEAN_KEEP = 400                # judged days kept
# Reminders for everything in "Mine" (owner, 06/11/2026: "hãy thông báo tất cả những gì có ở trong phần của tôi").
APPT_REMIND_DEFAULT = 15        # an appointment with no reminder set: the page shows "15 minutes before", so do that
AGENDA_AT = "07:30"             # the morning list of today's tasks and appointments
AGENDA_UNTIL = "21:00"          # a server started late in the evening sends no morning list any more
AGENDA_MAX = 12                 # items named in the list; the rest are counted
LATE_GRACE_MIN = 60             # a timed reminder missed (server down) still goes out up to this late


@dataclass
class MyTasksDeps:
    brain_root: Callable[[str], str]
    atomic_write_text: Callable[[str, str], None]
    # Habit reminders (0.424.0): the brains the scheduler visits, how to reach the owner, and the local time zone.
    scheduler_brains: Optional[Callable[[], list]] = None
    notify: Optional[Callable[..., Any]] = None
    tz: Optional[Callable[[], Any]] = None
    # Habit coach (0.427.0): async ask(prompt) -> text from the background model, raises when none is ready.
    ask: Optional[Callable[[str], Any]] = None
    # Google Calendar (0.427.0): async events(brain, start_iso, end_iso) -> {ok, connected, events, error}.
    calendar: Optional[Callable[..., Any]] = None
    # Header countdown (2026-11-29): the dashboard's brain-picker value for a brain key, so a click switches to it.
    brain_ui: Optional[Callable[[str], str]] = None
    # 2026-12-31: False for the stores of member_tasks.py, whose reminders carry no task card (the card ticks the owner's).
    cards: bool = True


def _now() -> float:
    return time.time()


def _err(vi: str, en: str) -> dict:
    return {"ok": False, "error": localefmt.chu(vi, en)}


def _clean_date(v) -> Optional[str]:
    v = str(v or "").strip()
    try:
        return v if _DATE.match(v) and date.fromisoformat(v) else None
    except ValueError:                                     # Feb 30: the page and every pass over the list would fail on it
        return None


def _clean_time(v) -> str:
    v = str(v or "").strip()
    return v if _TIME.match(v) and int(v[:2]) < 24 and int(v[3:]) < 60 else ""


def clean_repeat(r) -> Optional[dict]:
    """{unit, n, days} or None. `days` are weekdays 0 (Sunday) .. 6, used by a weekly repeat."""
    if not isinstance(r, dict):
        return None
    unit = str(r.get("unit") or "")
    if unit not in UNITS:
        return None
    try:
        n = max(1, min(365, int(r.get("n") or 1)))
    except (TypeError, ValueError, OverflowError):
        n = 1
    out = {"unit": unit, "n": n}
    if unit == "week":
        got = r.get("days")
        days = sorted({int(d) for d in (got if isinstance(got, (list, tuple, set)) else []) if str(d) in "0 1 2 3 4 5 6".split()})
        out["days"] = days
    return out


def clean_habit(h) -> Optional[dict]:
    if not isinstance(h, dict):
        return None
    out = {"start": _clean_date(h.get("start")) or time.strftime("%Y-%m-%d"),
           "remind": h.get("remind") if h.get("remind") in REMINDS else "auto",
           "at": _clean_time(h.get("at")) or "21:00"}
    if h.get("off"):
        out["off"] = True
    return out


def clean_tags(v) -> list:
    """A task's tag ids: strings, no duplicates, in the given order."""
    out = []
    for x in (v if isinstance(v, list) else []):
        x = str(x or "").strip()[:40]
        if x and x not in out:
            out.append(x)
    return out[:MAX_TAGS]


def task_tags(task: dict) -> list:
    """The tags of a task, reading a store from before 0.463.0 (one `project`) the same way."""
    if isinstance(task.get("tags"), list):
        return clean_tags(task["tags"])
    return [task["project"]] if task.get("project") else []


def _set_tags(task: dict, tags: list) -> None:
    task["tags"] = tags
    task["project"] = tags[0] if tags else ""


def _apply(task: dict, p: dict) -> None:
    """Copy the editable fields of payload `p` onto `task`, cleaned. Missing keys are left as they are."""
    if "title" in p:
        task["title"] = str(p.get("title") or "").strip()[:300]
    if "notes" in p:
        task["notes"] = str(p.get("notes") or "")[:5000]
    if "kind" in p and p.get("kind") in KINDS:
        task["kind"] = p["kind"]
    if "date" in p:
        task["date"] = _clean_date(p.get("date"))
    if "time" in p:
        task["time"] = _clean_time(p.get("time"))
    if "end" in p:
        task["end"] = _clean_time(p.get("end"))
    if "repeat" in p:
        task["repeat"] = clean_repeat(p.get("repeat"))
    if "tags" in p:
        _set_tags(task, clean_tags(p.get("tags")))
    elif "project" in p:
        pr = str(p.get("project") or "")[:40]
        _set_tags(task, [pr] if pr else [])
    if "remind" in p:
        task["remind"] = str(p.get("remind") or "")[:8]
    if "location" in p:
        task["location"] = str(p.get("location") or "")[:300]
    if "subs" in p and isinstance(p.get("subs"), list):
        task["subs"] = [{"t": str(x.get("t") or "").strip()[:300], "done": bool(x.get("done"))}
                        for x in p["subs"][:MAX_SUBS] if isinstance(x, dict) and str(x.get("t") or "").strip()]
    if "habit" in p:
        task["habit"] = clean_habit(p.get("habit"))
    if "from_javis" in p:
        task["from_javis"] = bool(p.get("from_javis"))
    if "prep" in p:
        task["prep"] = str(p.get("prep") or "")[:500]
    if "star" in p:
        task["star"] = bool(p.get("star"))
    if "skip_dates" in p:
        task["skip_dates"] = clean_skips(p.get("skip_dates"), task.get("skip_dates"))


def clean_skips(new, old=None) -> dict:
    """Times of a repeat the owner skipped on purpose: {"YYYY-MM-DD": epoch of the skip}. A date already skipped keeps
    its time (the clean-day judge reads it), a new one gets now, anything that is not a date is dropped."""
    old = old if isinstance(old, dict) else {}
    out = {}
    for k, v in (new.items() if isinstance(new, dict) else []):
        k = _clean_date(k)
        if not k or not v:
            continue
        # Infinity reads as a number, yet no answer can carry it.
        at = [x for x in (old.get(k), v) if isinstance(x, (int, float)) and math.isfinite(x) and x > 1]
        out[k] = at[0] if at else _now()
    return dict(sorted(out.items())[-MAX_SKIPS:])


# ---------------------------------------------------------------- clean days (2026-11-04)
# The streak on the Tasks page ("Nhịp hôm nay"). A day is CLEAN when every task due by then was handled (done, moved,
# skipped or deleted), nothing overdue was left and at least one task got done. The first unclean day freezes the
# chain ("i"), a second one in a row loses it ("x"); a day with nothing due and nothing done is empty ("e") and neither
# adds nor breaks. Each past day is judged once, from the done/skip times in the store, and kept, so a later edit
# never rewrites history. The page judges today live and only reads this for the days before.
def _local_day(ts: float, tz) -> str:
    return datetime.fromtimestamp(float(ts), tz).date().isoformat()


def _prev_occ(rep: dict, anchor: str, iso: str) -> Optional[str]:
    """The latest occurrence on or before `iso` (not before `anchor`), or None."""
    d = date.fromisoformat(iso)
    for _ in range(400):
        x = d.isoformat()
        if x < anchor:
            return None
        if occurs_on(rep, anchor, x):
            return x
        d -= timedelta(days=1)
    return None


def judge_day(tasks: list, day: str, tz=None) -> str:
    """"c" clean, "u" unclean, "e" empty for one past day, from what the store says about the end of that day."""
    end = datetime.combine(date.fromisoformat(day) + timedelta(days=1), datetime.min.time(), tz).timestamp()
    left = done = 0
    for t in tasks:
        if not isinstance(t, dict) or t.get("kind") == "appt" or ((t.get("habit") or {}) and not (t.get("habit") or {}).get("off")):
            continue
        if float(t.get("created_at") or 0) >= end:
            continue
        if t.get("repeat"):
            dd, sk = t.get("done_dates") or {}, t.get("skip_dates") or {}
            done += 1 if day in dd else 0
            anchor = t.get("date") or day
            o = _prev_occ(t["repeat"], anchor, day)
            if o:
                hit, skip = dd.get(o), sk.get(o)
                handled = (isinstance(hit, dict) and float(hit.get("at") or 0) < end) or (isinstance(skip, (int, float)) and skip < end)
                left += 0 if handled else 1
            continue
        da = float(t.get("done_at") or 0)
        if t.get("status") == "done" and da and _local_day(da, tz) == day:
            done += 1
        if t.get("date") and t["date"] <= day and not (t.get("status") == "done" and da and da < end):
            left += 1
    return "u" if left else "c" if done else "e"


def judge_clean_days(data: dict, today: str, tz=None, back: int = CLEAN_BACK) -> bool:
    """Judge the days not judged yet, up to yesterday, into data["clean"]["days"]. True when something was added."""
    cl = data.setdefault("clean", {})
    days = cl.setdefault("days", {})
    tasks = data.get("tasks") or []
    if not tasks:
        return False
    first = min((_local_day(t.get("created_at"), tz) for t in tasks if isinstance(t, dict) and t.get("created_at")), default=today)
    start = max(first, (date.fromisoformat(today) - timedelta(days=back)).isoformat())
    if days:
        start = max(start, (date.fromisoformat(max(days)) + timedelta(days=1)).isoformat())
    d, changed = date.fromisoformat(start), False
    while d.isoformat() < today:
        iso = d.isoformat()
        v = judge_day(tasks, iso, tz)
        if v == "u":
            prev = days.get((d - timedelta(days=1)).isoformat())
            v = "x" if prev in ("i", "x") else "i"
        days[iso] = v
        changed = True
        d += timedelta(days=1)
    if len(days) > CLEAN_KEEP:
        for k in sorted(days)[:len(days) - CLEAN_KEEP]:
            days.pop(k, None)
    return changed


def done_total(tasks: list) -> int:
    """How many of the owner's tasks were ever finished (one-off ticks and each finished time of a repeat; habits and
    appointments are not tasks here). The page celebrates 10, 25, 50, 100..."""
    n = 0
    for t in tasks:
        if not isinstance(t, dict) or t.get("kind") == "appt" or ((t.get("habit") or {}) and not (t.get("habit") or {}).get("off")):
            continue
        n += len(t.get("done_dates") or {}) if t.get("repeat") else (1 if t.get("status") == "done" else 0)
    return n


# ---------------------------------------------------------------- habits (0.424.0)
# Mirror of the page's habit maths (dashboard/tasks.js occursOn / habitCalc) for the server-side nudge.
def _dnum(iso: str) -> int:
    return date.fromisoformat(iso).toordinal()


def occurs_on(rep: Optional[dict], anchor: str, iso: str) -> bool:
    """Whether a repeat rule anchored on `anchor` falls on `iso` (weeks start on Monday, like the page)."""
    if not rep or not anchor or iso < anchor:
        return False
    n = max(1, int(rep.get("n") or 1))
    d0, d = _dnum(anchor), _dnum(iso)
    unit = rep.get("unit")
    if unit == "day":
        return (d - d0) % n == 0
    if unit == "week":
        days = rep.get("days") or [(date.fromisoformat(anchor).weekday() + 1) % 7]
        if (date.fromisoformat(iso).weekday() + 1) % 7 not in days:
            return False
        return ((d - date.fromisoformat(iso).weekday()) // 7 - (d0 - date.fromisoformat(anchor).weekday()) // 7) % n == 0
    s, x = date.fromisoformat(anchor), date.fromisoformat(iso)
    last = calendar.monthrange(x.year, x.month)[1]
    day_ok = s.day == x.day or (s.day > last and x.day == last)
    if unit == "month":
        return day_ok and ((x.year - s.year) * 12 + (x.month - s.month)) % n == 0
    if unit == "year":
        return s.month == x.month and day_ok and (x.year - s.year) % n == 0
    return False


def habit_state(task: dict, today: str) -> dict:
    """cur, frozen, done_today, rest for one habit (same rules as the page: scheduled days only, one miss freezes,
    two in a row lose the streak)."""
    rep, hb = task.get("repeat"), task.get("habit") or {}
    anchor = task.get("date") or hb.get("start") or today
    start = max(anchor, hb.get("start") or anchor)
    dd = task.get("done_dates") or {}
    cur, miss, prev, days = 0, 0, None, {}
    end = date.fromisoformat(today)
    # No more days than the page counts (habitCalc): a start centuries ago would keep the reminder pass walking for seconds.
    d = max(date.fromisoformat(start), end - timedelta(days=HABIT_DAYS - 1))
    while d <= end:
        iso = d.isoformat()
        if not occurs_on(rep, anchor, iso):
            days[iso] = "r"
        elif iso == today and iso not in dd:
            days[iso] = "todo"
            break
        elif iso in dd:
            cur, miss, days[iso] = cur + 1, 0, "f"
        else:
            miss += 1
            if miss == 1:
                days[iso] = "i"
            else:
                days[iso] = "x"
                if prev and days.get(prev) == "i":
                    days[prev] = "x"
                cur = 0
        if days[iso] != "r":
            prev = iso
        d += timedelta(days=1)
    last = prev if prev and prev != today else None
    rest = days.get(today) == "r"
    return {"cur": cur, "rest": rest, "done_today": days.get(today) == "f",
            "frozen": bool(last and days.get(last) == "i" and (days.get(today) == "todo" or rest)), "days": days}


def usual_time(task: dict, tz=None) -> str:
    """Median time of the last 30 ticks, "" with fewer than 3."""
    dd = task.get("done_dates") or {}
    mins = sorted(
        (lambda t: t.hour * 60 + t.minute)(datetime.fromtimestamp(float(v.get("at") or 0), tz))
        for k, v in sorted(dd.items())[-30:] if isinstance(v, dict) and float(v.get("at") or 0) > 0)
    if len(mins) < 3:
        return ""
    m = mins[len(mins) // 2]
    return f"{m // 60:02d}:{m % 60:02d}"


def nudge_time(task: dict, state: dict, tz=None) -> str:
    """When today's reminder goes out: the set time, or for "Javis reminds" half an hour after the usual time
    (earlier while frozen, so there is room to thaw it)."""
    hb = task.get("habit") or {}
    if hb.get("remind") == "time":
        return hb.get("at") or "21:00"
    base = usual_time(task, tz) or task.get("time") or hb.get("at") or "21:00"
    m = int(base[:2]) * 60 + int(base[3:5])
    m = max(6 * 60, m - 30) if state.get("frozen") else min(23 * 60, m + 30)
    return f"{m // 60:02d}:{m % 60:02d}"


def _hm_min(hm: str) -> int:
    return int(hm[:2]) * 60 + int(hm[3:5])


def is_habit(t: dict) -> bool:
    hb = t.get("habit") or {}
    return bool(hb) and not hb.get("off")


def open_on(t: dict, day: str) -> bool:
    """A task or appointment that falls on `day` and is not done or skipped for it."""
    rep = t.get("repeat")
    if rep:
        if not occurs_on(rep, t.get("date") or day, day):
            return False
        return day not in (t.get("done_dates") or {}) and day not in (t.get("skip_dates") or {})
    return t.get("date") == day and t.get("status") != "done"


def remind_minutes(t: dict) -> Optional[int]:
    """Minutes before the start a timed item is reminded, None for no reminder. "0" is "no reminder" (the page's
    choice); an appointment left empty gets the page's default, a task left empty is reminded at its time."""
    r = str(t.get("remind") or "").strip()
    if r in ("0", "off"):
        return None
    if re.fullmatch(r"[0-9]+", r):                         # isdigit() also takes digits int() cannot read
        return int(r)
    return APPT_REMIND_DEFAULT if t.get("kind") == "appt" else 0


def timed_due(t: dict, day: str, hm: str) -> bool:
    """A timed task or appointment whose reminder is due now: from N minutes before its start until a little after
    (a server that was down at the time still reminds), once a day (`reminded`). Habits have their own nudge."""
    if not isinstance(t, dict) or is_habit(t) or not _TIME.match(str(t.get("time") or "")) or t.get("reminded") == day:
        return False
    mins = remind_minutes(t)
    if mins is None or not open_on(t, day):
        return False
    start, now_m = _hm_min(t["time"]), _hm_min(hm)
    return start - mins <= now_m < start + LATE_GRACE_MIN


def countdown(tasks: list, day: str, hm: str) -> list:
    """Appointments of `day` inside their reminder window right now: from the reminder (N minutes before, 15 when
    unset) until they start. The header status line counts these down (owner, 2026-11-29). Soonest first."""
    out = []
    now_m = _hm_min(hm)
    for t in tasks or []:
        if not isinstance(t, dict) or t.get("kind") != "appt" or not _TIME.match(str(t.get("time") or "")):
            continue
        mins = remind_minutes(t)
        if mins is None or not open_on(t, day):
            continue
        start = _hm_min(t["time"])
        if start - max(mins, 1) <= now_m < start:
            out.append(t)
    out.sort(key=lambda t: t["time"])
    return out


def timed_text(t: dict, hm: str) -> str:
    if t.get("kind") == "appt":
        return appt_text(t)
    title, at = t.get("title") or "", t.get("time") or ""
    if _hm_min(hm) < _hm_min(at):
        return localefmt.chu(f"Sắp tới giờ: {title} lúc {at}.", f"Coming up: {title} at {at}.")
    return localefmt.chu(f"Đến giờ: {title} ({at}).", f"Time for: {title} ({at}).")


def agenda(tasks: list, day: str) -> tuple:
    """(today's open tasks and appointments, timed ones first by time, untimed after; overdue one-off tasks count).
    Habits are left out: they have their own daily nudge."""
    today, over = [], 0
    for t in tasks:
        if not isinstance(t, dict) or is_habit(t):
            continue
        if open_on(t, day):
            today.append(t)
        elif not t.get("repeat") and t.get("kind") != "appt" and t.get("status") != "done" and t.get("date") and t["date"] < day:
            over += 1
    today.sort(key=lambda t: (0, t["time"]) if _TIME.match(str(t.get("time") or "")) else (1, str(t.get("title") or "")))
    return today, over


def agenda_text(items: list, over: int) -> str:
    """The morning message: what is on today, then how many tasks are overdue. "" when there is nothing at all."""
    if not items and not over:
        return ""
    lines = []
    for t in items[:AGENDA_MAX]:
        at = t.get("time") if _TIME.match(str(t.get("time") or "")) else ""
        lines.append("- " + (at + " " if at else "") + str(t.get("title") or "").strip())
    more = len(items) - AGENDA_MAX
    vi = [f"Hôm nay bạn có {len(items)} việc:" if items else "Hôm nay chưa có việc nào trong Việc của tôi."] + lines
    en = [f"Today you have {len(items)} item(s):" if items else "Nothing is on today in Mine."] + lines
    if more > 0:
        vi.append(f"... và {more} việc nữa.")
        en.append(f"... and {more} more.")
    if over:
        vi.append(f"Còn {over} việc quá hạn chưa xong.")
        en.append(f"{over} overdue task(s) still open.")
    return localefmt.chu("\n".join(vi), "\n".join(en))


def appt_text(task: dict) -> str:
    where = task.get("location") or ""
    return localefmt.chu(
        f"Sắp tới giờ hẹn: {task.get('title')} lúc {task.get('time')}" + (f" tại {where}" if where else "") + ".",
        f"Coming up: {task.get('title')} at {task.get('time')}" + (f", {where}" if where else "") + ".")


def nudge_text(task: dict, state: dict) -> str:
    title = task.get("title") or ""
    if state.get("frozen"):
        return localefmt.chu(
            f"Nhắc giữ lửa: {title}. Lần trước bạn đã bỏ, làm hôm nay là gỡ băng, bỏ nữa là mất chuỗi {state['cur']} ngày.",
            f"Habit reminder: {title}. You skipped last time; do it today to thaw it, skip again and the {state['cur']}-day streak is gone.")
    if state.get("cur"):
        return localefmt.chu(f"Nhắc giữ lửa: {title}. Chuỗi đang {state['cur']} ngày, làm nốt hôm nay nhé.",
                             f"Habit reminder: {title}. The streak is at {state['cur']} days, do today's one.")
    return localefmt.chu(f"Nhắc thói quen: {title}. Làm hôm nay để bắt đầu chuỗi giữ lửa.",
                         f"Habit reminder: {title}. Do it today to start the streak.")


# The task card under a reminder of "Mine" (2026-12-04): the same row as on the Tasks page (tick box, name, open
# button), so the owner ticks it or opens it from the reminder itself. One markdown link "[name](#mt=<h|t|a>:<id>@<day>
# @<brain>)" that the dashboard draws as that row (chat-render.js); the web chat and the bell get it, the outside
# channels (Telegram, Zalo) get the plain line, where an in-app link means nothing. h = habit, t = task, a = appointment
# (no tick box: an appointment is not ticked done).
def chat_card(task: dict, day: str, brain_ui: str = "brain", kind: str = "task") -> str:
    from urllib.parse import quote
    tid = str(task.get("id") or "")
    if not re.fullmatch(r"[\w.-]{1,80}", tid) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(day or "")):
        return ""
    k = {"habit": "h", "appt": "a"}.get(kind, "t")
    # The name is the link text: brackets and line breaks would end the link early.
    name = re.sub(r"\s+", " ", re.sub(r"[\[\]]", "", str(task.get("title") or ""))).strip()[:120] or tid
    b = quote(str(brain_ui or "brain"), safe="")
    return f"[{name}](#mt={k}:{tid}@{day}@{b})"


# ---- habit coach (0.427.0) ----
COACH = "habit-coach.json"
STYLES = ("cheer", "sulk", "challenge", "why")
HEAD_KEYS = ("all", "part", "mile", "rest", "week", "start")
# Which {placeholders} each line may use; the page and nudge_text fill them with today's numbers.
_SLOTS = {"all": {"n"}, "part": {"done", "due", "left"}, "mile": {"left", "name", "n"}, "rest": {"names"},
          "week": {"n"}, "start": set(), "frozen": {"name", "n"}, "nudge": {"name", "n"}}
_LINE_MAX = 160
COACH_LOG_MAX = 300


def _clean_line(v, key: str) -> str:
    """One model-written line: short, single line, no long dashes, only the placeholders its key may use."""
    t = re.sub(r"\s+", " ", str(v or "")).strip().strip('"')
    t = re.sub(r"\s*\u2014\s*", ", ", t).replace("\u2013", "-")
    if not t or len(t) > _LINE_MAX:
        return ""
    if not set(re.findall(r"\{(\w+)\}", t)) <= _SLOTS.get(key, set()):
        return ""
    return t


def style_stats(log: list) -> dict:
    """Per nudge style: how many went out, and how many were followed by the habit being done that day."""
    out = {s: {"sent": 0, "done": 0} for s in STYLES}
    for e in log or []:
        st = out.get(e.get("style"))
        if st is not None and e.get("sent"):
            st["sent"] += 1
            st["done"] += 1 if e.get("done") else 0
    return out


def coach_prompt(habits: list, stats: dict, vi: bool) -> str:
    """habits: [{id, title, cur, frozen, done_today, rest, usual, last14}] (last14 from oldest: f done, i frozen,
    x missed, r rest day, t today)."""
    rows = "\n".join(
        f"- id={h['id']} | {h['title']} | streak {h['cur']} | frozen={str(h['frozen']).lower()} | "
        f"done_today={str(h['done_today']).lower()} | rest_today={str(h['rest']).lower()} | usual_time={h['usual'] or '-'} | "
        f"last14={h['last14']}" for h in habits)
    rates = "\n".join(f"- {s}: sent {v['sent']}, done after {v['done']}" for s, v in stats.items())
    lang = "Vietnamese, addressing the user as \"bạn\" and yourself as \"mình\"" if vi else "English"
    return f"""You are Javis, a small star mascot coaching the user's daily habits. Write today's short lines in {lang}.

Habits today:
{rows}

How each nudge style worked so far (a nudge "worked" when the habit was done later that day):
{rates}

Styles: cheer (warm encouragement), sulk (playful sulking that you are left waiting), challenge (dare them to keep the
streak), why (remind what the habit gives them). For each habit's "nudge", pick the style with the best done rate; while a
style has fewer than 5 sends, try it now and then so you learn. Be specific to the habit, never generic.

Rules: each line at most 120 characters, one sentence or two, plain text, no emoji, never the long dash. Use ONLY these
placeholders, the page fills them with today's numbers: all {{n}} (habits done); part {{done}} {{due}} {{left}};
mile {{left}} (days to the next milestone) {{name}} {{n}} (the milestone); rest {{names}}; week {{n}} (percent this week);
start (none); frozen {{name}} {{n}} (streak at stake); nudge {{name}} {{n}} (streak).

Answer with JSON only, no prose:
{{"head": {{"all": "...", "part": "...", "mile": "...", "rest": "...", "week": "...", "start": "..."}},
 "habits": {{"<id>": {{"frozen": "...", "nudge": "...", "style": "cheer|sulk|challenge|why"}}}}}}"""


def parse_coach(text: str, ids: set) -> Optional[dict]:
    m = re.search(r"\{[\s\S]*\}", str(text or ""))
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    head = {k: _clean_line((d.get("head") or {}).get(k), k) for k in HEAD_KEYS}
    head = {k: v for k, v in head.items() if v}
    habits = {}
    for hid, h in (d.get("habits") or {}).items():
        if hid not in ids or not isinstance(h, dict):
            continue
        row = {k: _clean_line(h.get(k), k) for k in ("frozen", "nudge")}
        row = {k: v for k, v in row.items() if v}
        if row.get("nudge"):
            row["style"] = h.get("style") if h.get("style") in STYLES else "cheer"
        if row:
            habits[hid] = row
    return {"head": head, "habits": habits} if head or habits else None


def fill(line: str, **v) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(v.get(m.group(1), m.group(0))), line)


def _last14(task: dict, today: str) -> str:
    st = habit_state(task, today)
    days = st.get("days") or {}
    d0 = date.fromisoformat(today) - timedelta(days=13)
    out = ""
    for i in range(14):
        iso = (d0 + timedelta(days=i)).isoformat()
        out += {"f": "f", "i": "i", "x": "x", "r": "r", "todo": "t"}.get(days.get(iso), "-")
    return out


class MyTasks:
    def __init__(self, deps: MyTasksDeps):
        self.deps = deps
        self._io = asyncio.Lock()
        self._coach_tried: dict = {}     # brain root -> the day its coach was last asked (one try a day)
        self._cal_cache: dict = {}       # (brain, start, end) -> (epoch, result)
        self.router = self._make_router()

    # ---- habit coach ----
    def _coach_path(self, brain: str) -> Path:
        return Path(self.deps.brain_root(brain)) / "Javis" / COACH

    def load_coach(self, brain: str) -> dict:
        try:
            d = json.loads(self._coach_path(brain).read_text(encoding="utf-8"))
            if isinstance(d, dict):
                d.setdefault("log", [])
                return d
        except Exception:
            pass
        return {"date": "", "head": {}, "habits": {}, "log": []}

    def save_coach(self, brain: str, d: dict) -> None:
        d["log"] = (d.get("log") or [])[-COACH_LOG_MAX:]
        p = self._coach_path(brain)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.deps.atomic_write_text(str(p), json.dumps(d, ensure_ascii=False, indent=1))

    async def refresh_coach(self, brain: str, today: str) -> bool:
        """Ask the background model for today's lines. True when new lines were saved."""
        if not self.deps.ask:
            return False
        async with self._io:
            data = self.load(brain)
            coach = self.load_coach(brain)
        tz = self.deps.tz() if self.deps.tz else None
        habits = []
        for t in data.get("tasks", []):
            hb = t.get("habit") or {}
            if not t.get("repeat") or not hb or hb.get("off"):
                continue
            st = habit_state(t, today)
            habits.append({"id": t["id"], "title": t.get("title") or "", "cur": st["cur"], "frozen": st["frozen"],
                           "done_today": st["done_today"], "rest": st["rest"], "usual": usual_time(t, tz),
                           "last14": _last14(t, today)})
        if not habits:
            return False
        vi = localefmt.chu("vi", "en") == "vi"
        try:
            text = await self.deps.ask(coach_prompt(habits, style_stats(coach.get("log")), vi))
        except Exception as e:
            print(f"[my-tasks] habit coach: no model answer ({type(e).__name__}: {str(e)[:120]})")
            return False
        got = parse_coach(text, {h["id"] for h in habits})
        if not got:
            print("[my-tasks] habit coach: the answer was not usable, keeping the fixed lines")
            return False
        async with self._io:
            coach = self.load_coach(brain)
            coach.update({"date": today, "head": got["head"], "habits": got["habits"], "at": _now()})
            self.save_coach(brain, coach)
        return True

    async def _coach_safe(self, brain: str, today: str) -> None:
        try:
            await self.refresh_coach(brain, today)
        except Exception as e:
            print(f"[my-tasks] habit coach failed: {type(e).__name__}: {e}")

    def _coach_done(self, brain: str, tid: str, day: str) -> None:
        """A habit ticked on a day it was nudged: that nudge's style worked (call under self._io)."""
        coach = self.load_coach(brain)
        hit = next((e for e in reversed(coach.get("log") or []) if e.get("id") == tid and e.get("d") == day and not e.get("done")), None)
        if hit:
            hit["done"] = _now()
            self.save_coach(brain, coach)

    # ---- store ----
    def _path(self, brain: str) -> Path:
        return Path(self.deps.brain_root(brain)) / "Javis" / STORE

    def load(self, brain: str) -> dict:
        # A file that is not JSON is kept aside, never silently overwritten. A read error (EMFILE...) keeps the file
        # and hands back the last good copy, or an empty store `save` refuses to write (json_store, #2512).
        p = self._path(brain)
        d = json_store.load(p, empty=lambda: {"tasks": [], "projects": [], "rev": 0})
        if not isinstance(d, dict):
            return {"tasks": [], "projects": [], "rev": 0}
        if not isinstance(d.get("tasks", []), list):   # JSON, but not a task store: keep it aside as well
            json_store.quarantine(p)
            return {"tasks": [], "projects": [], "rev": 0}
        d.setdefault("tasks", [])
        d.setdefault("projects", [])
        d.setdefault("rev", 0)
        for t in d["tasks"]:
            if isinstance(t, dict) and not isinstance(t.get("tags"), list):
                t["tags"] = task_tags(t)
        return d

    def save(self, brain: str, data: dict) -> None:
        p = self._path(brain)
        json_store.guard(data, p)
        data["rev"] = int(data.get("rev") or 0) + 1
        data["tasks"] = data.get("tasks", [])[-MAX_TASKS:]
        p.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, ensure_ascii=False, indent=1)
        self.deps.atomic_write_text(str(p), text)
        json_store.remember(p, text)

    @staticmethod
    def _find(data: dict, tid: str) -> Optional[dict]:
        return next((t for t in data.get("tasks", []) if t.get("id") == tid), None)

    # ---- operations (sync, call under self._io) ----
    def page(self, brain: str, visit: bool = True) -> dict:
        """What the Tasks page reads of one store (GET /my-tasks, and GET /me/tasks for an account, member_tasks.py).
        `visit`: the person of this list is the one looking, so the days since the last visit are judged."""
        tz = self.deps.tz() if self.deps.tz else None
        today = datetime.now(tz).date().isoformat()
        d = self.load(brain)
        c = self.load_coach(brain)
        # Clean days (2026-11-04): the days since the last visit are judged once, here, and kept.
        if visit and judge_clean_days(d, today, tz):
            self.save(brain, d)
        coach = {"date": c.get("date") or "", "head": c.get("head") or {},
                 "habits": {k: {"frozen": v.get("frozen", "")} for k, v in (c.get("habits") or {}).items() if v.get("frozen")}}
        cl = d.get("clean") or {}
        recent = (date.fromisoformat(today) - timedelta(days=CLEAN_BACK)).isoformat()
        clean = {"days": {k: v for k, v in (cl.get("days") or {}).items() if k >= recent},
                 "over_clears": int(cl.get("over_clears") or 0)}
        return {"ok": True, "tasks": d["tasks"], "projects": d["projects"], "rev": d["rev"], "coach": coach,
                "clean": clean, "done_total": done_total(d["tasks"])}

    def over_clear(self, brain: str) -> dict:
        d = self.load(brain)
        cl = d.setdefault("clean", {})
        cl["over_clears"] = int(cl.get("over_clears") or 0) + 1
        self.save(brain, d)
        return {"ok": True, "over_clears": cl["over_clears"]}

    def create(self, brain: str, p: dict) -> dict:
        title = str(p.get("title") or "").strip()
        if not title:
            return _err("thiếu tên việc", "the task needs a title")
        now = _now()
        task = {"id": "m_" + uuid.uuid4().hex[:10], "kind": "task", "title": title, "notes": "", "date": None,
                "time": "", "end": "", "repeat": None, "project": "", "tags": [], "status": "open", "done_at": 0,
                "done_dates": {}, "subs": [], "remind": "", "location": "", "habit": None,
                "created_at": now, "updated_at": now}
        _apply(task, p)
        if task.get("habit") and not task.get("repeat"):
            task["repeat"] = {"unit": "day", "n": 1}
        data = self.load(brain)
        # One checklist row, one task per brain. The route holds _io across lookup and insert.
        # A retry must never overwrite a later edit or tick on the Tasks page.
        key = str(p.get("chat_key") or "")
        if re.fullmatch(r"[a-f0-9]{32}", key) and not task.get("repeat") and task["kind"] == "task":
            existing = next((t for t in data["tasks"] if t.get("chat_key") == key), None)
            if existing:
                return {"ok": True, "task": existing, "rev": data["rev"]}
            task["chat_key"] = key
            if p.get("chat_done") is True:
                task.update(status="done", done_at=now, done_by="me")
        data["tasks"].append(task)
        self.save(brain, data)
        return {"ok": True, "task": task, "rev": data["rev"]}

    def update(self, brain: str, p: dict) -> dict:
        data = self.load(brain)
        task = self._find(data, str(p.get("id") or ""))
        if task is None:
            return _err("không thấy việc này", "task not found")
        old_date = task.get("date")
        _apply(task, p)
        # 0.428.0: a one-off task pushed to a later day counts as moved (stats: "tasks you keep moving").
        if old_date and task.get("date") and task["date"] > old_date and not task.get("repeat") and task.get("status") != "done":
            task["moves"] = int(task.get("moves") or 0) + 1
        if not task.get("title"):
            return _err("thiếu tên việc", "the task needs a title")
        task["updated_at"] = _now()
        self.save(brain, data)
        return {"ok": True, "task": task, "rev": data["rev"]}

    def check(self, brain: str, tid: str, date: str = "", by: str = "me", done: bool = True) -> dict:
        data = self.load(brain)
        task = self._find(data, tid)
        if task is None:
            return _err("không thấy việc này", "task not found")
        by = "javis" if by == "javis" else "me"
        if task.get("repeat"):
            d = _clean_date(date) or time.strftime("%Y-%m-%d")
            dd = task.setdefault("done_dates", {})
            if done:
                dd[d] = {"at": _now(), "by": by}
                # Each occurrence starts with its subtasks open; the ticked ones stay on this day's entry.
                subs = task.get("subs") or []
                if any(x.get("done") for x in subs):
                    dd[d]["subs"] = [dict(x) for x in subs]
                    task["subs"] = [{"t": x.get("t") or "", "done": False} for x in subs]
                if task.get("habit"):
                    try:
                        self._coach_done(brain, tid, d)
                    except Exception as e:
                        print(f"[my-tasks] habit coach log: {type(e).__name__}: {e}")
                if len(dd) > MAX_DONE_DATES:
                    for k in sorted(dd)[:len(dd) - MAX_DONE_DATES]:
                        dd.pop(k, None)
            else:
                gone = dd.pop(d, None)
                if isinstance(gone, dict) and isinstance(gone.get("subs"), list) and not any(
                        x.get("done") for x in task.get("subs") or []):
                    task["subs"] = gone["subs"]
        else:
            task["status"] = "done" if done else "open"
            task["done_at"] = _now() if done else 0
            if done:
                task["done_by"] = by
        task["updated_at"] = _now()
        self.save(brain, data)
        return {"ok": True, "task": task, "rev": data["rev"]}

    def delete(self, brain: str, tid: str, handoff: bool = False) -> dict:
        data = self.load(brain)
        task = self._find(data, tid)
        if task is None:
            return _err("không thấy việc này", "task not found")
        data["tasks"] = [t for t in data["tasks"] if t.get("id") != tid]
        if handoff:
            # "Give to Javis" (0.428.0): the stats count how many tasks the owner handed over.
            log = data.setdefault("log", {})
            log["handoffs"] = (list(log.get("handoffs") or []) + [_now()])[-2000:]
        self.save(brain, data)
        return {"ok": True, "task": task, "rev": data["rev"]}

    def restore(self, brain: str, task: dict) -> dict:
        if not isinstance(task, dict) or not str(task.get("id") or "").startswith("m_"):
            return _err("dữ liệu việc không hợp lệ", "invalid task data")
        data = self.load(brain)
        if self._find(data, task["id"]) is None:
            if task.get("chat_key") and any(t.get("chat_key") == task["chat_key"] for t in data["tasks"]):
                task.pop("chat_key")
            data["tasks"].append(task)
            self.save(brain, data)
        return {"ok": True, "rev": data["rev"]}

    def move(self, from_brain: str, to_brain: str, tid: str, copy: bool = False) -> dict:
        try:
            if Path(self.deps.brain_root(from_brain)).resolve() == Path(self.deps.brain_root(to_brain)).resolve():
                return _err("brain nguồn và đích trùng nhau", "source and target brain are the same")
        except Exception:
            return _err("brain không hợp lệ", "invalid brain")
        src = self.load(from_brain)
        task = self._find(src, tid)
        if task is None:
            return _err("không thấy việc này", "task not found")
        item = json.loads(json.dumps(task))
        if copy:
            item["id"] = "m_" + uuid.uuid4().hex[:10]
            item["created_at"] = item["updated_at"] = _now()
        item.pop("chat_key", None)  # The original conversation stays in its brain.
        _set_tags(item, [])   # tags belong to a brain
        dst = self.load(to_brain)
        dst["tasks"].append(item)
        self.save(to_brain, dst)          # target first: a crash in between leaves a duplicate, not a loss
        if not copy:
            src["tasks"] = [t for t in src["tasks"] if t.get("id") != tid]
            self.save(from_brain, src)
        return {"ok": True, "task": item}

    def project(self, brain: str, p: dict) -> dict:
        data = self.load(brain)
        if isinstance(p.get("order_ids"), list):
            # Drag or "move up/down" on the page: the tags in this order, any not listed keep their place after.
            ids = [str(x) for x in p["order_ids"]]
            rank = {x: i for i, x in enumerate(ids)}
            data["projects"].sort(key=lambda x: (rank.get(x.get("id"), len(ids)), int(x.get("order") or 0)))
            for i, x in enumerate(data["projects"]):
                x["order"] = i
            self.save(brain, data)
            return {"ok": True, "projects": data["projects"], "rev": data["rev"]}
        pid = str(p.get("id") or "")
        cur = next((x for x in data["projects"] if x.get("id") == pid), None) if pid else None
        if cur is None:
            name = str(p.get("name") or "").strip()
            if not name:
                return _err("thiếu tên tag", "the tag needs a name")
            cur = {"id": "p_" + uuid.uuid4().hex[:8], "name": name[:80], "color": "#3b82f6", "pinned": False,
                   "order": len(data["projects"])}
            data["projects"].append(cur)
        if str(p.get("name") or "").strip():
            cur["name"] = str(p["name"]).strip()[:80]
        if _COLOR.match(str(p.get("color") or "")):
            cur["color"] = str(p["color"]).lower()
        if "pinned" in p:
            cur["pinned"] = bool(p.get("pinned"))
        if "order" in p:
            try:
                cur["order"] = int(p.get("order"))
            except (TypeError, ValueError):
                pass
        self.save(brain, data)
        return {"ok": True, "project": cur, "rev": data["rev"]}

    def project_delete(self, brain: str, pid: str) -> dict:
        data = self.load(brain)
        cur = next((x for x in data["projects"] if x.get("id") == pid), None)
        if cur is None:
            return _err("không thấy tag này", "tag not found")
        data["projects"] = [x for x in data["projects"] if x.get("id") != pid]
        moved = [t["id"] for t in data["tasks"] if pid in task_tags(t)]
        for t in data["tasks"]:
            if pid in task_tags(t):
                _set_tags(t, [x for x in task_tags(t) if x != pid])
        self.save(brain, data)
        return {"ok": True, "project": cur, "tasks": moved, "rev": data["rev"]}

    async def upcoming(self, now: Optional[datetime] = None) -> list:
        """`countdown` over the brains the scheduler visits, each item with its brain and the epoch it starts at."""
        tz = self.deps.tz() if self.deps.tz else None
        now = now or datetime.now(tz)
        today, hm = now.date().isoformat(), now.strftime("%H:%M")
        try:
            brains = list(self.deps.scheduler_brains() or []) if self.deps.scheduler_brains else []
        except Exception:
            brains = []
        items, seen = [], set()
        for brain in brains + (["brain"] if self.deps.cards else []):   # accounts have no such fallback
            try:
                root = kept.resolved(self.deps.brain_root(brain))
            except Exception:
                continue
            if root in seen or not self._path(brain).exists():
                continue
            seen.add(root)
            async with self._io:
                tasks = list(self.load(brain).get("tasks", []))
            for t in countdown(tasks, today, hm):
                hh, mm = (int(x) for x in t["time"].split(":"))
                start = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                ui = brain
                if self.deps.brain_ui:
                    try:
                        ui = self.deps.brain_ui(brain)
                    except Exception:
                        ui = brain
                items.append({"id": t.get("id"), "title": str(t.get("title") or "")[:160], "time": t["time"],
                              "start_ts": start.timestamp(), "brain": brain, "brain_ui": ui})
        items.sort(key=lambda x: x["start_ts"])
        return items

    # ---- habit reminders (0.424.0) ----
    async def tick(self) -> int:
        """Send what is due in "Mine": the morning list of today (once a day from AGENDA_AT), a timed task or
        appointment N minutes before or at its time (`timed_due`), and habit reminders (once a day per habit, only on a
        scheduled day not done yet, at the set time or half an hour after the usual time). Returns how many went out."""
        if not self.deps.notify:
            return 0
        tz = self.deps.tz() if self.deps.tz else None
        now = datetime.now(tz)
        today, hm = now.date().isoformat(), now.strftime("%H:%M")
        try:
            brains = list(self.deps.scheduler_brains() or []) if self.deps.scheduler_brains else []
        except Exception:
            brains = []
        sent, seen = 0, set()
        for brain in brains + (["brain"] if self.deps.cards else []):   # accounts have no such fallback
            try:
                root = kept.resolved(self.deps.brain_root(brain))   # from memory on the event loop (kept.py)
            except Exception:
                continue
            if root in seen or not self._path(brain).exists():
                continue
            seen.add(root)
            due = []
            if self.deps.ask and hm >= "05:00" and self._coach_tried.get(root) != today:
                self._coach_tried[root] = today
                if self.load_coach(brain).get("date") != today:
                    asyncio.create_task(self._coach_safe(brain, today))
            agenda_msg = ""
            async with self._io:
                data = self.load(brain)
                # Owner, 06/11/2026: everything in "Mine" reaches the bell (and Telegram, push), not only habits and the
                # appointments that had a reminder set. Once a day, the morning list of today.
                # Opt out of the standalone 07:30 agenda per brain when a
                # separate morning brief already covers the owner's tasks.
                # This never disables timed task, appointment or habit nudges.
                if (data.get("agenda_enabled") is not False
                        and AGENDA_AT <= hm < AGENDA_UNTIL and data.get("agenda_sent") != today):
                    data["agenda_sent"] = today
                    agenda_msg = agenda_text(*agenda(data.get("tasks", []), today))
                    due_save = True
                else:
                    due_save = False
                for t in data.get("tasks", []):
                    if not isinstance(t, dict):
                        continue
                    if timed_due(t, today, hm):
                        # A timed task or appointment: N minutes before (appointments, 15 when unset) or at its time.
                        t["reminded"] = today
                        due.append((t, None))
                        continue
                    if t.get("kind") == "appt":
                        continue
                    hb = t.get("habit") or {}
                    if not t.get("repeat") or not hb or hb.get("off") or hb.get("remind") == "off" or hb.get("nudged") == today:
                        continue
                    st = await asyncio.to_thread(habit_state, t, today)     # a long list of habits never holds up a chat
                    if st["rest"] or st["done_today"] or hm < nudge_time(t, st, tz):
                        continue
                    hb["nudged"] = today
                    due.append((t, st))
                if due or due_save:
                    self.save(brain, data)
            if agenda_msg:
                try:
                    await self.deps.notify("", agenda_msg, brain=brain, dedup=f"agenda:{today}", source="mytask")
                    sent += 1
                except Exception as e:
                    print(f"[my-tasks] morning list not sent: {type(e).__name__}: {e}")
            coach = self.load_coach(brain) if any(st is not None for _, st in due) else {}
            for t, st in due:
                try:
                    line = ((coach.get("habits") or {}).get(t.get("id")) or {}) if st is not None and coach.get("date") == today else {}
                    if st is None:
                        text = timed_text(t, hm)
                    elif line.get("nudge"):
                        text = fill(line["nudge"], name=t.get("title") or "", n=st["cur"])
                    else:
                        text = nudge_text(t, st)
                    if st is not None:
                        async with self._io:
                            c2 = self.load_coach(brain)
                            c2.setdefault("log", []).append({"d": today, "id": t.get("id"), "style": line.get("style") or "fixed",
                                                             "sent": _now(), "done": 0})
                            self.save_coach(brain, c2)
                    kind = "habit" if st is not None else "appt" if t.get("kind") == "appt" else "task"
                    ui = "brain"
                    if self.deps.brain_ui:
                        try:
                            ui = self.deps.brain_ui(brain) or "brain"
                        except Exception:
                            ui = "brain"
                    card = chat_card(t, today, ui, kind) if self.deps.cards else ""
                    full = (text + "\n\n" + card) if card else text
                    if st is None:
                        await self.deps.notify("", full, brain=brain, dedup=f"{kind}:{t.get('id')}:{today}", source="mytask",
                                               ngan=text)
                    else:
                        await self.deps.notify("", full, brain=brain, dedup=f"{kind}:{t.get('id')}:{today}", ngan=text)
                    sent += 1
                except Exception as e:
                    print(f"[my-tasks] habit reminder not sent: {type(e).__name__}: {e}")
        return sent

    # ---- routes ----
    def _make_router(self) -> APIRouter:
        router = APIRouter()

        @router.get("/my-tasks")
        async def my_tasks_list(brain: str = Query("brain")):
            async with self._io:
                return self.page(brain)

        @router.get("/my-tasks/next")
        async def my_tasks_next():
            """Appointments about to start, in every brain the reminders visit (`countdown`). The header status line
            asks once a minute; reading the stores is cheap and changes nothing."""
            return {"ok": True, "items": await self.upcoming()}

        @router.post("/my-tasks/mark")
        async def my_tasks_mark(payload: dict = Body(None)):
            """A moment the page celebrates and the store counts. Only {kind: "over_clear"} for now: the owner just
            cleared every overdue task (the badge counts how many times)."""
            p = payload or {}
            if p.get("kind") != "over_clear":
                return _err("không rõ sự kiện", "unknown event")
            brain = str(p.get("brain") or "brain")
            async with self._io:
                return self.over_clear(brain)

        @router.get("/my-tasks/calendar")
        async def my_tasks_calendar(brain: str = Query("brain"), days: int = Query(14)):
            """Read-only events from a connected calendar MCP, today 00:00 for `days` days (cached 5 minutes)."""
            if not self.deps.calendar:
                return {"ok": True, "connected": False, "events": []}
            tz = self.deps.tz() if self.deps.tz else None
            d0 = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
            if d0.tzinfo is None:
                d0 = d0.astimezone()
            start, end = d0.isoformat(), (d0 + timedelta(days=max(1, min(int(days or 14), 62)))).isoformat()
            key = (brain, start, end)
            hit = self._cal_cache.get(key)
            if hit and _now() - hit[0] < 300:
                return hit[1]
            try:
                res = await self.deps.calendar(brain, start, end)
            except Exception as e:
                res = {"ok": False, "connected": True, "events": [], "error": f"{type(e).__name__}: {str(e)[:200]}"}
            if len(self._cal_cache) > 50:
                self._cal_cache.clear()
            self._cal_cache[key] = (_now(), res)
            return res

        @router.post("/my-tasks")
        async def my_tasks_create(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.create(str(p.get("brain") or "brain"), p)

        @router.post("/my-tasks/update")
        async def my_tasks_update(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.update(str(p.get("brain") or "brain"), p)

        @router.post("/my-tasks/check")
        async def my_tasks_check(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.check(str(p.get("brain") or "brain"), str(p.get("id") or ""), str(p.get("date") or ""),
                                  str(p.get("by") or "me"), True)

        @router.post("/my-tasks/uncheck")
        async def my_tasks_uncheck(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.check(str(p.get("brain") or "brain"), str(p.get("id") or ""), str(p.get("date") or ""),
                                  "me", False)

        @router.post("/my-tasks/delete")
        async def my_tasks_delete(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.delete(str(p.get("brain") or "brain"), str(p.get("id") or ""), bool(p.get("handoff")))

        @router.post("/my-tasks/restore")
        async def my_tasks_restore(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.restore(str(p.get("brain") or "brain"), p.get("task"))

        @router.post("/my-tasks/move")
        async def my_tasks_move(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.move(str(p.get("from_brain") or "brain"), str(p.get("to_brain") or ""),
                                 str(p.get("id") or ""), bool(p.get("copy")))

        @router.post("/my-tasks/project")
        async def my_tasks_project(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.project(str(p.get("brain") or "brain"), p)

        @router.post("/my-tasks/project/delete")
        async def my_tasks_project_delete(payload: dict = Body(None)):
            p = payload or {}
            async with self._io:
                return self.project_delete(str(p.get("brain") or "brain"), str(p.get("id") or ""))

        return router


# The running store, for the bundled plugin javis-mine (in-process, like tasks.current()).
_FEATURE: Optional["MyTasks"] = None


def current() -> Optional["MyTasks"]:
    return _FEATURE


def register(app, deps: MyTasksDeps) -> MyTasks:
    global _FEATURE
    feat = MyTasks(deps)
    app.include_router(feat.router)
    _FEATURE = feat
    return feat
