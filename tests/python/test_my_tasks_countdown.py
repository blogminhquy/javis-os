"""The header countdown for an appointment about to start (2026-11-29).

Owner: "giữ đếm ngược". From the appointment's reminder (N minutes before, 15 when unset) until it starts, the header
status line counts it down. `my_tasks.countdown` picks those appointments; GET /my-tasks/next lists them over every
brain the reminders visit, with the epoch each one starts at and the brain-picker value of its brain.

Run:
    python tests/python/test_my_tasks_countdown.py
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path (see tests/python/_paths.py)
import asyncio
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

import my_tasks  # noqa: E402

fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


DAY = "2026-11-29"
appt = {"id": "m_a", "kind": "appt", "title": "K9 team call", "date": DAY, "time": "19:30", "remind": ""}
early = {"id": "m_b", "kind": "appt", "title": "Supplier", "date": DAY, "time": "19:20", "remind": "30"}
no_rem = {"id": "m_c", "kind": "appt", "title": "No reminder", "date": DAY, "time": "19:25", "remind": "0"}
task = {"id": "m_d", "kind": "task", "title": "A timed task", "date": DAY, "time": "19:28"}
weekly = {"id": "m_e", "kind": "appt", "title": "Weekly", "date": "2026-11-22", "time": "19:40",
          "repeat": {"unit": "week", "n": 1}, "remind": "20"}
skipped = dict(weekly, id="m_f", title="Skipped today", skip_dates={DAY: 1})
other_day = dict(appt, id="m_g", date="2026-11-30")
tasks = [appt, early, no_rem, task, weekly, skipped, other_day]

ids = lambda hm: [t["id"] for t in my_tasks.countdown(tasks, DAY, hm)]
check("nothing before any reminder window", ids("18:40") == [])
check("30 minutes ahead opens the window of an appointment reminded 30 minutes before", ids("18:50") == ["m_b"])
check("the default 15 minutes applies when the reminder is unset", "m_a" in ids("19:15") and "m_a" not in ids("19:14"))
check("a repeating appointment counts on its day", "m_e" in ids("19:21"))
check("a time skipped on purpose does not count", "m_f" not in ids("19:21"))
check("an appointment with no reminder never counts down", "m_c" not in ids("19:24"))
check("a timed task is not an appointment", "m_d" not in ids("19:27"))
check("another day's appointment does not count", "m_g" not in ids("19:20"))
check("soonest first", ids("19:16") == ["m_b", "m_a"])
check("the countdown ends when the appointment starts", "m_a" not in ids("19:30") and "m_b" not in ids("19:20"))

# GET /my-tasks/next over two brains.
roots = {"brain": Path(tempfile.mkdtemp(prefix="javis-cd-a-")), "work": Path(tempfile.mkdtemp(prefix="javis-cd-b-"))}


def atomic_write(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


TZ = timezone(timedelta(hours=7))
feat = my_tasks.MyTasks(my_tasks.MyTasksDeps(
    brain_root=lambda b: str(roots.get(b, roots["brain"])), atomic_write_text=atomic_write,
    scheduler_brains=lambda: ["work"], tz=lambda: TZ, brain_ui=lambda b: "brain" if b == "brain" else "path:" + b))
feat.create("brain", {"title": "Call with Lan", "kind": "appt", "date": DAY, "time": "19:30"})
feat.create("work", {"title": "Wholesale review", "kind": "appt", "date": DAY, "time": "19:20", "remind": "30"})
feat.create("work", {"title": "Plain task", "date": DAY, "time": "19:22"})

now = datetime(2026, 11, 29, 19, 18, tzinfo=TZ)
items = asyncio.run(feat.upcoming(now))
check("both brains are visited", [x["title"] for x in items] == ["Wholesale review", "Call with Lan"])
check("each item carries the epoch it starts at",
      items[0]["start_ts"] == datetime(2026, 11, 29, 19, 20, tzinfo=TZ).timestamp())
check("each item names its brain the way the brain picker does",
      items[0]["brain_ui"] == "path:work" and items[1]["brain_ui"] == "brain")
check("ids are the store's own, for #task=m:<id>", all(str(x["id"]).startswith("m_") for x in items))

app = FastAPI()
app.include_router(feat.router)
r = TestClient(app).get("/my-tasks/next").json()
check("GET /my-tasks/next answers ok with a list", r.get("ok") is True and isinstance(r.get("items"), list))

print(f"\n{len(fails)} failed" if fails else "\nall passed")
raise SystemExit(1 if fails else 0)
