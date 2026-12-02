"""A schedule's text is kept whole, and one too long is refused with its length instead of being cut.

    python tests/run.py schedule_text_whole

Issues 2058 and 2060 (2026-12-02): reminders.py cut a schedule's text at 2,000 characters on create and on edit
without a word, so a long job lost its last steps (a result card said steps 3 and 4 did not run). Up to TEXT_MAX the
text is now stored as given; past it, create and edit are refused with the length, so the caller shortens it or
splits it. Also here: the card block of a pushed result carries when it came, for the folded reminder card.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-sched-text-")
BR = Path(tempfile.mkdtemp(prefix="javis-sched-text-brain-")).resolve()

import main  # noqa: E402
import reminders  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


B = str(BR)
rems = main.reminders_feature
client = TestClient(main.app, base_url="http://127.0.0.1:8080")


def stored(rid):
    return next(r for r in rems._load(B)["reminders"] if r["id"] == rid)


steps = "".join(f"Step {i}: do part {i} of the job and write it down.\n" for i in range(1, 120))
check("the sample job is well past the old 2,000 character cut", len(steps) > 5000, len(steps))

rem = rems._create(B, steps, mode="task", allow_no_channel=True, delay_min=30)
check("a long job is stored whole, last step included", stored(rem["id"])["text"] == steps.strip()
      and "Step 119" in stored(rem["id"])["text"])

out = rems.update(B, rem["id"], text=steps + "Step 120: report.")
check("an edit keeps the whole text too", out["ok"] and stored(rem["id"])["text"].endswith("Step 120: report."), out)

too_long = "x" * (reminders.TEXT_MAX + 1)
try:
    rems._create(B, too_long, mode="task", allow_no_channel=True, delay_min=30)
    refused = ""
except ValueError as e:
    refused = str(e)
check("over the limit: create is refused, saying the length and the limit",
      str(reminders.TEXT_MAX + 1) in refused and str(reminders.TEXT_MAX) in refused, refused)
check("and nothing half-written is stored", not any(r["text"] == too_long[:2000] or r["text"] == too_long
                                                     for r in rems._load(B)["reminders"]))
before = stored(rem["id"])["text"]
out = rems.update(B, rem["id"], text=too_long)
check("over the limit: an edit is refused and the old text stays", not out["ok"] and stored(rem["id"])["text"] == before
      and str(reminders.TEXT_MAX) in out["error"], out)

r = client.post("/reminders", json={"brain": B, "text": too_long, "mode": "task", "delay_min": 30,
                                    "allow_no_channel": True})
check("the route the javis_schedule tool uses answers with the reason", r.json().get("ok") is False
      and str(reminders.TEXT_MAX) in r.json().get("error", ""), r.json())
check("exactly at the limit is fine", rems._create(B, "y" * reminders.TEXT_MAX, mode="task", allow_no_channel=True,
                                                   delay_min=30)["text"] == "y" * reminders.TEXT_MAX)

# The card block carries when the result came (folded reminder cards show it).
blk = main.khoi_viec({"kind": "reminder", "status": "done", "title": "javisos.com", "at": 1764662400})
check("the card block carries the run time", '"at": "1764662400"' in blk, blk)
check("a block without a time stays as before", '"at"' not in main.khoi_viec({"kind": "task", "status": "done"}))

if fails:
    print(f"\nFAIL - test_schedule_text_whole: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_schedule_text_whole: all pass")
