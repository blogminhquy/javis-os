"""Links under a reminder of "Mine" (2026-12-04): mark it done or open it on the Tasks page from the reminder itself.

Expected:
  - a habit reminder carries "#mtdone=<id>@<today>@<brain>" and "#task=m:<id>" links in the web chat and the bell;
  - Telegram and Zalo get the plain line (`ngan`), never the in-app links;
  - an appointment gets only the "open" link (there is nothing to tick);
  - the row of links is never the bell's headline, second line or push body;
  - an id that is not a plain slug gives no link at all.

Run:
    python tests/python/test_reminder_links_mine.py
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path (see tests/python/_paths.py)
import asyncio
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import my_tasks  # noqa: E402
import notice_text  # noqa: E402

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  {extra!r}"))
    if not cond:
        fails.append(name)


# ---- chat_links ----
links = my_tasks.chat_links({"id": "m_abc123"}, "2026-12-04", "path:/brains/My Bullet Journal")
check("CANARY: mark-done link names id, day and the encoded brain",
      "(#mtdone=m_abc123@2026-12-04@path%3A%2Fbrains%2FMy%20Bullet%20Journal)" in links, links)
check("open link points at the item of Mine", "(#task=m:m_abc123)" in links, links)
appt = my_tasks.chat_links({"id": "m_x"}, "2026-12-04", "brain", done=False)
check("an appointment has only the open link", "#mtdone=" not in appt and "#task=m:m_x" in appt, appt)
check("a strange id gives no link", my_tasks.chat_links({"id": "a b)"}, "2026-12-04") == "")

# ---- the row is never the headline, summary or push body ----
txt = "Nhắc thói quen: Chạy bộ. Làm hôm nay để bắt đầu chuỗi giữ lửa.\n\n" + links
check("headline stays the reminder line", notice_text.headline(txt).startswith("Nhắc thói quen: Chạy bộ"))
check("CANARY: the row of links is not the second line", notice_text.summary(txt, notice_text.headline(txt)) == "",
      notice_text.summary(txt, notice_text.headline(txt)))
check("a normal line with a link inside still counts",
      notice_text.summary("Title\nĐã xong 3 việc, xem [ở đây](#task=k:1).", "Title") != "")

# ---- tick: full text with links for the chat, plain line for outside channels ----
brain = Path(tempfile.mkdtemp(prefix="javis-links-"))
sent = []


def atomic_write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


async def notify(chat_id, text, brain="", dedup="", source="habit", ngan=""):
    sent.append({"text": text, "ngan": ngan, "dedup": dedup})
    return True, ""


feat = my_tasks.MyTasks(my_tasks.MyTasksDeps(brain_root=lambda b: str(brain), atomic_write_text=atomic_write,
                                             scheduler_brains=lambda: [], notify=notify, tz=lambda: timezone.utc,
                                             brain_ui=lambda b: "path:/brains/Work"))
today = datetime.now(timezone.utc).date().isoformat()
feat.save("brain", {"rev": 0, "projects": [], "agenda_sent": today, "tasks": [
    {"id": "m_run", "title": "Run", "date": today, "repeat": {"unit": "day", "n": 1},
     "habit": {"start": today, "remind": "time", "at": "00:00"}, "done_dates": {}},
]})
asyncio.run(feat.tick())
hb = [m for m in sent if m["dedup"].startswith("habit:")]
if datetime.now(timezone.utc).strftime("%H:%M") >= "00:00" and hb:
    m = hb[0]
    check("CANARY: the chat copy carries the mark-done link for today",
          f"#mtdone=m_run@{today}@path%3A%2FWork" in m["text"].replace("%2Fbrains", ""), m["text"])
    check("the chat copy carries the open link", "#task=m:m_run" in m["text"])
    check("outside channels get the plain line", m["ngan"] and "](#" not in m["ngan"] and "Run" in m["ngan"], m["ngan"])
else:
    check("the habit reminder went out", False, sent)

# ---- the dashboard reads what the server writes ----
render = (Path(ROOT) / "dashboard" / "chat-render.js").read_text(encoding="utf-8")
rx = re.search(r"var md = /(.+?)/\.exec\(href\);", render)
check("chat-render has the #mtdone rule", bool(rx))
if rx:
    js = rx.group(1).replace("\\/", "/")
    check("CANARY: its pattern matches the server's link",
          bool(re.match(js, re.search(r"\((#mtdone=[^)]+)\)", links).group(1))), js)

if fails:
    raise SystemExit(f"{len(fails)} failed: {fails}")
print("all ok")
