"""A plain reminder goes to the bell (and Telegram), not into the web chat; a job's result still lands in the chat.

    python tests/run.py plain_reminder_bell_only

Owner, 2026-12-02: with a few schedules a day the chat kept growing. A job's result (a written post, a revenue
report) stays in the chat, folded to a strip, because the assistant reads it when the owner asks a follow-up there.
A plain reminder ("drink water") has nothing to talk over afterwards, so it goes to the bell, the phone push and the
outside channels only. One that rings the dashboard as a call or reads itself aloud keeps its chat copy, since the
call and the voice player live there.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-plain-reminder-"))

import main  # noqa: E402
import reminders  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# 1. The reminder store asks for no chat copy for a plain reminder only.
brain = Path(tempfile.mkdtemp(prefix="javis-plain-reminder-brain-"))
sent = []


async def send(chat_id, text, viec=None, web=None, **kw):
    sent.append(dict(kw, chat_id=chat_id, text=text))
    return True, ""


def atomic(p, t):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(t, encoding="utf-8")


feat = reminders.RemindersFeature(reminders.RemindersDeps(
    brain_root=lambda _b: str(brain), atomic_write_text=atomic, send_telegram=send,
    build_system_prompt=lambda _b: "", aux_model=lambda: None, safe_tools=[], readonly_tools=[],
    scheduler_brains=lambda: [str(brain)]))


async def fire_store():
    plain = feat._create(str(brain), "drink water", delay_min=1, mode="notify", allow_no_channel=True)
    await feat._fire(str(brain), dict(plain, chat_id="web:s1"))
    check("a plain reminder asks for no chat copy", sent[-1].get("in_chat") is False, sent[-1])
    call = feat._create(str(brain), "standup", delay_min=1, mode="notify", call=True, allow_no_channel=True)
    await feat._fire(str(brain), dict(call, chat_id="web:s1"))
    check("one that rings the dashboard keeps its chat copy", "in_chat" not in sent[-1], sent[-1])

asyncio.run(fire_store())

# 2. The notification router: the bell and the push yes, the web chat no.
SID = "sid_plain_reminder"
store = main.get_store()
store.get_or_create(SID, brain="brain", engine="cli", model="x")
pushed = []


async def writer(obj):
    pushed.append(obj)

main._CHAT_RUNTIME.add_client("plain-reminder-test", writer)


async def route():
    before = len(store.get_messages(SID))
    ok, err = await main._bao_nhac_hen(main.WEB_CHAT_PREFIX + SID, "Reminder: drink water",
                                       viec={"kind": "reminder", "status": "done", "title": "drink water"},
                                       brain="brain", dedup="plain:1",
                                       notice={"title": "Reminder: drink water", "group": "reminder"}, in_chat=False)
    check("delivered (the bell counts as delivered)", ok is True and err == "", (ok, err))
    check("nothing written into the chat", len(store.get_messages(SID)) == before, store.get_messages(SID)[-1:])
    check("nothing pushed into the open chat", not [p for p in pushed if p.get("type") == "push"
                                                    and p.get("session_id") == SID], pushed)
    items = main.inbox.danh_sach(limit=50, include_hidden=True)
    check("it is in the bell", any("drink water" in (str(x.get("text") or "") + str(x.get("title") or "")) for x in items),
          items[:3])

    before = len(store.get_messages(SID))
    ok, err = await main._bao_nhac_hen(main.WEB_CHAT_PREFIX + SID, "Posted 10 articles.",
                                       viec={"kind": "reminder", "status": "done", "title": "javisos.com"},
                                       brain="brain", dedup="job:1")
    msgs = store.get_messages(SID)
    check("a job's result still lands in the chat", ok is True and len(msgs) == before + 1
          and "Posted 10 articles." in msgs[-1]["content"], msgs[-1:])

asyncio.run(route())

if fails:
    print(f"\nFAIL - test_plain_reminder_bell_only: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_plain_reminder_bell_only: all pass")
