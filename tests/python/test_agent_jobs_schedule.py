"""Reminders and loops that run as an assistant show in that assistant's Jobs tab.

    python tests/run.py agent_jobs_schedule

Owner report of 2026-12-02: a recurring job ("javisos.com - Viết và đăng bài ngày", hourly 04:00-16:00) ran on the
Tasks page under the website assistant's name, with its badge and "Đang chạy", while the assistant's own Jobs tab
("Công việc") listed only finished self-runs. The tab never read the reminder store or the loops. It now has a
"Việc định kỳ" source with the same views the Tasks page lists, matched on the same `agent` slug.

Through the real route of main with the real reminder store and loop files; no model is called.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-agent-jobs-sched-")
BR = Path(tempfile.mkdtemp(prefix="javis-agent-jobs-sched-brain-")).resolve()
(BR / "agents").mkdir()
for slug, name in (("khoi", "Khôi - Quản gia website"), ("lan", "Lan")):
    (BR / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Thành viên\n---\nBạn là {name}.\n",
                                              encoding="utf-8", newline="\n")

import main  # noqa: E402
import agent_jobs  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:600]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


client = TestClient(main.app, base_url="http://127.0.0.1:8080")
B = str(BR)
rems = main.reminders_feature


def jobs(slug, **params):
    r = client.get(f"/agents/{slug}/jobs", params=dict(params, brain=B))
    return r.json()


def by_id(j, jid):
    return next((x for x in j.get("jobs", []) if x["id"] == jid), None)


def make(text, agent, **kw):
    out = rems._create(B, text, mode="task", allow_no_channel=True, agent=agent, **kw)
    rem = out.get("reminder") if isinstance(out, dict) and "reminder" in out else out
    return rem["id"]


hourly = make("Viết và đăng một bài lên javisos.com", "khoi", cron="0 4-16 * * *",
              label="javisos.com - Viết và đăng bài ngày")
javis_only = make("Tóm tắt hộp thư", "", cron="30 7 * * *")
lan_once = make("Gọi lại cho chị Hoa", "lan", delay_min=90)

loops = BR / "Javis" / "loops"
loops.mkdir(parents=True)
(loops / "kiem-tra-sitemap.md").write_text(
    "---\nname: Kiểm tra sitemap\nenabled: false\nmode: full\ninterval_min: 120\nagent: khoi\n---\n\nXem sitemap.\n",
    encoding="utf-8", newline="\n")

# 1. The assistant's tab lists its reminder and its loop, under their own source.
j = jobs("khoi")
check("the route answers", j.get("ok") is True, j)
card = by_id(j, f"reminder:{hourly}")
check("the recurring job of the website assistant is in its tab", card is not None, [x["id"] for x in j.get("jobs", [])])
card = card or {}
check("under the Scheduled source, waiting for its time, never Done",
      card.get("source") == "schedule" and card.get("bucket") == "waiting" and card.get("kind") == "schedule", card)
check("titled with its label", card.get("title") == "javisos.com - Viết và đăng bài ngày", card)
check("says when it runs next", (card.get("next") or {}).get("code") == "sched_next"
      and float((card.get("next") or {}).get("at") or 0) > 0, card.get("next"))
check("says how it repeats, in the Tasks page's words", bool((card.get("repeat") or {}).get("text")), card.get("repeat"))
check("Open leads to the Tasks page; no fake cancel or Done button", card.get("open") == {"kind": "tasks"}
      and card.get("cancel") is None, card)
loop = by_id(j, "loop:kiem-tra-sitemap") or {}
check("a loop running as the assistant is there too, switched off", loop.get("source") == "schedule"
      and loop.get("bucket") == "waiting" and (loop.get("next") or {}).get("code") == "loop_off"
      and loop.get("repeat") == {"every_min": 120}, loop)
check("the source has its own count", j["source_counts"].get("schedule") == 2, j["source_counts"])
check("filtering by the source keeps only them", {x["source"] for x in jobs("khoi", source="schedule")["jobs"]}
      == {"schedule"})

# 2. Each assistant sees its own; a job that runs as Javis is in nobody's tab.
lj = jobs("lan")
check("another assistant sees only its own reminder", [x["id"] for x in lj["jobs"]] == [f"reminder:{lan_once}"], lj["jobs"])
check("a one-off reminder has no repeat line", by_id(lj, f"reminder:{lan_once}").get("repeat") is None)
check("a reminder running as Javis shows in no assistant's tab",
      not by_id(j, f"reminder:{javis_only}") and not by_id(lj, f"reminder:{javis_only}"))

# 3. Running now: In progress, and the blue dot on the assistant's card. Waiting alone lights no dot.
counts = client.get("/agents/jobs/counts", params={"brain": B}).json()["counts"]
check("a job waiting for its time puts no dot on the card", "khoi" not in counts, counts)
rems._dang_chay.add(hourly)
try:
    card = by_id(jobs("khoi"), f"reminder:{hourly}") or {}
    check("while it runs it is In progress", card.get("bucket") == "running" and card.get("next") is None, card)
    counts = client.get("/agents/jobs/counts", params={"brain": B}).json()["counts"]
    check("and the card shows it working", (counts.get("khoi") or {}).get("running") == 1, counts)
finally:
    rems._dang_chay.discard(hourly)

# 4. Paused, failed, stopped by itself.
rems.pause(B, hourly, True)
card = by_id(jobs("khoi"), f"reminder:{hourly}") or {}
check("a paused reminder says so", (card.get("next") or {}).get("code") == "sched_paused", card)
rems.pause(B, hourly, False)
main.loop_feature.toggle(B, "kiem-tra-sitemap")
main.loop_feature._update_state(B, "kiem-tra-sitemap", auto_paused_reason="3 lần lỗi liên tiếp")
loop = by_id(jobs("khoi"), "loop:kiem-tra-sitemap") or {}
check("a loop that stopped itself after errors needs you, with why", loop.get("bucket") == "needs_you"
      and (loop.get("next") or {}).get("code") == "loop_paused" and "3 lần lỗi" in loop.get("last_error", ""), loop)

# 5. Unit: a read error is named, not silent; other sources keep working.
def boom():
    raise OSError("reminders.json unreadable")


out = agent_jobs.collect("", "khoi", B, schedules=boom)
check("a store that cannot be read is reported under its source",
      [e for e in out["errors"] if e["source"] == "schedule" and "unreadable" in e["error"]], out["errors"])
out = agent_jobs.collect("", "khoi", B, schedules={"reminders": [{"id": "r1", "agent": "khoi", "status": "pending",
                                                                  "text": "x", "error": "Timeout"}], "loops": []})
check("a last run that failed is said on the card, the job still waits for its next run",
      out["jobs"][0]["bucket"] == "waiting" and out["jobs"][0]["last_error"] == "Timeout"
      and not out["jobs"][0]["failed"], out["jobs"])

if fails:
    print(f"\nFAIL - test_agent_jobs_schedule: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_agent_jobs_schedule: all pass")
