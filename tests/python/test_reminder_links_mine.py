"""The task card under a reminder of "Mine" (2026-12-04): tick it or open it on the Tasks page from the reminder itself.

Expected:
  - a reminder carries one card link "[name](#mt=<h|t|a>:<id>@<today>@<brain>)" in the web chat and the bell;
  - h for a habit, t for a task, a for an appointment (the dashboard draws no tick box for an appointment);
  - brackets and line breaks in the name cannot end the link early;
  - Telegram and Zalo get the plain line (`ngan`), never the in-app card;
  - the card line is never the bell's headline, second line or push body;
  - an id that is not a plain slug gives no card at all;
  - the dashboard pattern matches what the server writes, and draws a tick box, the name and an open button;
  - a card drawn again later (another page and back, a reload) shows the tick the store holds, not an empty box.

Run:
    python tests/python/test_reminder_links_mine.py
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path (see tests/python/_paths.py)
import asyncio
import json
import re
import subprocess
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


# ---- chat_card ----
card = my_tasks.chat_card({"id": "m_abc123", "title": "Chạy bộ 3 buổi / tuần"}, "2026-12-04",
                          "path:/brains/My Bullet Journal", "habit")
check("CANARY: the card names kind, id, day and the encoded brain",
      card == "[Chạy bộ 3 buổi / tuần](#mt=h:m_abc123@2026-12-04@path%3A%2Fbrains%2FMy%20Bullet%20Journal)", card)
check("a task is kind t", "(#mt=t:m_t@" in my_tasks.chat_card({"id": "m_t", "title": "Pay"}, "2026-12-04", kind="task"))
check("an appointment is kind a", "(#mt=a:m_a@" in my_tasks.chat_card({"id": "m_a", "title": "Meet"}, "2026-12-04", kind="appt"))
odd = my_tasks.chat_card({"id": "m_o", "title": "Đọc [sách]\nhay"}, "2026-12-04")
check("brackets and line breaks leave the name", odd.startswith("[Đọc sách hay](#mt="), odd)
check("a strange id gives no card", my_tasks.chat_card({"id": "a b)", "title": "x"}, "2026-12-04") == "")
check("a bad day gives no card", my_tasks.chat_card({"id": "m_x", "title": "x"}, "today") == "")

# ---- the card line is never the headline, summary or push body ----
txt = "Nhắc thói quen: Chạy bộ. Làm hôm nay để bắt đầu chuỗi giữ lửa.\n\n" + card
check("headline stays the reminder line", notice_text.headline(txt).startswith("Nhắc thói quen: Chạy bộ"))
check("CANARY: the card line is not the second line", notice_text.summary(txt, notice_text.headline(txt)) == "",
      notice_text.summary(txt, notice_text.headline(txt)))
check("a normal line with a link inside still counts",
      notice_text.summary("Title\nĐã xong 3 việc, xem [ở đây](#task=k:1).", "Title") != "")

# ---- tick: full text with the card for the chat, plain line for outside channels ----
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
if hb:
    m = hb[0]
    check("CANARY: the chat copy carries the habit card for today",
          m["text"].endswith(f"[Run](#mt=h:m_run@{today}@path%3A%2Fbrains%2FWork)"), m["text"])
    check("outside channels get the plain line", m["ngan"] and "](#" not in m["ngan"] and "Run" in m["ngan"], m["ngan"])
else:
    check("the habit reminder went out", False, sent)

# ---- the dashboard reads what the server writes ----
render = (Path(ROOT) / "dashboard" / "chat-render.js").read_text(encoding="utf-8")
rx = re.search(r"var mt = /(.+?)/\.exec\(href\);", render)
check("chat-render has the #mt rule", bool(rx))
if rx:
    js = rx.group(1).replace("\\/", "/")
    check("CANARY: its pattern matches the server's card",
          bool(re.match(js, re.search(r"\((#mt=[^)]+)\)", card).group(1))), js)

# Draw it with the real renderer under node.
probe = r"""
const R = require(process.argv[1]);
const fn = R.mdToHtml;
process.stdout.write(JSON.stringify({ html: fn ? fn(process.argv[2]) : "", keys: Object.keys(R) }));
"""
try:
    out = subprocess.run(["node", "-e", probe, str(Path(ROOT) / "dashboard" / "chat-render.js"),
                          "Nhắc\n\n" + card + "\n\n" + my_tasks.chat_card({"id": "m_a", "title": "Họp"}, "2026-12-04", kind="appt")],
                         capture_output=True, text=True, timeout=60)
    res = json.loads(out.stdout or "{}")
except Exception as e:  # node missing: the pattern checks above still ran
    res = {"err": str(e)}
html = res.get("html", "")
if html:
    check("the habit card has a tick box, the name and an open button",
          'class="jv-mt k-h"' in html and 'class="jv-mt-ck"' in html and "Chạy bộ 3 buổi / tuần" in html
          and 'class="jv-task jv-mt-open" href="#task=m:m_abc123"' in html, html[:600])
    check("the appointment card has no tick box", html.count('class="jv-mt-ck"') == 1 and 'class="jv-mt k-a"' in html)
else:
    check("the renderer drew the cards", False, res)

# ---- a card drawn again shows the tick the store holds (2026-12-05: ticked, left the chat, came back unticked) ----
cards_js = (Path(ROOT) / "dashboard" / "mine-cards.js")
cards_src = cards_js.read_text(encoding="utf-8") if cards_js.exists() else ""
html_idx = (Path(ROOT) / "dashboard" / "index.html").read_text(encoding="utf-8")
check("CANARY: the cards ask the store for their real state",
      'fetch("/my-tasks?brain=" + encodeURIComponent(b))' in cards_src and ".jv-mt:not([data-st])" in cards_src
      and 'show(c, done(t, c.getAttribute("data-date")))' in cards_src)
check("a card that lands in the chat loads that code and runs it",
      ".jv-mt:not([data-st])" in render and 'mineDo("hydrate")' in render and 'mineDo("toggle", mk)' in render
      and '"theviec": [\n  "/static/mine-cards.js' in html_idx)
feat.save("brain", {"rev": 0, "projects": [], "agenda_sent": today, "tasks": [
    {"id": "m_run", "title": "Run", "date": "2026-12-01", "repeat": {"unit": "day", "n": 1},
     "habit": {"start": "2026-12-01", "remind": "time", "at": "00:00"}, "done_dates": {}},
    {"id": "m_pay", "title": "Pay", "date": "2026-12-04"},
    {"id": "m_open", "title": "Open", "date": "2026-12-04"},
]})
feat.check("brain", "m_run", "2026-12-04")
feat.check("brain", "m_pay", "2026-12-04")
tasks = feat.load("brain")["tasks"]
probe2 = r"""
const R = require(process.argv[1]);
const ts = JSON.parse(process.argv[2]);
const by = {}; ts.forEach(t => { by[t.id] = t; });
const f = R.done || (() => null);
process.stdout.write(JSON.stringify([f(by.m_run, "2026-12-04"), f(by.m_run, "2026-12-05"), f(by.m_pay, "2026-12-09"),
  f(by.m_open, "2026-12-04"), f(undefined, "2026-12-04")]));
"""
try:
    out2 = subprocess.run(["node", "-e", probe2, str(cards_js), json.dumps(tasks)],
                          capture_output=True, text=True, timeout=60)
    got = json.loads(out2.stdout or "null")
except Exception as e:  # node missing: the static check above still ran
    got = None
    print("skip node probe:", e)
if got is not None:
    check("CANARY: a habit ticked for the card's day shows ticked", got[0] is True, got)
    check("the same habit on another day stays open", got[1] is False, got)
    check("a one-off task done once shows ticked on any card", got[2] is True, got)
    check("an open task stays open, a missing one too", got[3] is False and got[4] is False, got)

if fails:
    raise SystemExit(f"{len(fails)} failed: {fails}")
print("all ok")
