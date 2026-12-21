"""Offline weekly-hours and unanswered-burst coverage, including both staff reply paths."""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
from datetime import datetime, timezone
import os
import tempfile
from unittest.mock import patch

state = tempfile.mkdtemp(prefix="javis-weekly-wait-")
os.environ["JAVIS_STATE_DIR"] = state

import chatbot_runtime as rt  # noqa: E402
import chatbot_store as store  # noqa: E402
import conversations as inbox  # noqa: E402
import localefmt  # noqa: E402

weekday = {"tu": "17:15", "den": "07:45"}
hours = {"week": [weekday] * 5 + [{}, {}], "wait_minutes": 5, "tz": "Asia/Ho_Chi_Minh"}
assert store.parse_gio_truc(hours) == (hours, "")
for bad in [dict(hours, week=[{}] * 6), dict(hours, week=[{"tu": "11:12"}] * 7),
            dict(hours, week=[{"week": []}] * 7), dict(hours, wait_minutes=-1), dict(hours, wait_minutes=1.5)]:
    assert store.parse_gio_truc(bad)[1], bad
for day, hour, minute, on in [(21, 7, 44, True), (21, 7, 45, False), (25, 17, 14, False),
                              (25, 17, 15, True), (26, 13, 0, True), (27, 15, 0, True)]:
    assert store.trong_gio_truc(hours, datetime(2026, 12, day, hour, minute)) is on
assert store.trong_gio_truc(hours, datetime(2026, 12, 25, 19, tzinfo=timezone.utc))
assert not store.trong_gio_truc(hours, datetime(2026, 12, 21, 1, tzinfo=timezone.utc))

bid, err = store.create_bot({"name": "Shop", "brain": "b", "agent_slug": "lan", "gio_truc": hours})
assert not err
cfg = dict(store.get_bot(bid), enabled=True, accounts=[{"id": "page", "channel": "messenger"}], channel="messenger")
assert cfg["gio_truc"] == hours
calls, sends, delays = [], [], []


class Poller:
    async def send_text(self, chat, text):
        sends.append((chat, text))
        return True, ""

    def stop(self):
        pass


async def engine(text, meta=None, progress=None, channel=None, bot=None):
    calls.append(text)
    if "race" in text:
        await staff("race")
    return {"text": "Hello", "files": []}


async def staff(chat):
    assert await rt.record_staff_message(bid, {"chat_id": chat, "account_id": "page", "platform": "messenger",
                                               "message_id": "staff", "text": "Handled"}) == 1


async def sleep(seconds):
    delays.append(seconds)


async def exercise():
    rt.wire(answer=engine, brain_root=lambda b: state, read_agent=lambda *args: ({"name": "Lan"}, ""))
    rt._RUNNING[bid] = {"pollers": {"page": Poller()}, "answered": 0}
    precheck = rt._make_precheck_fn(bid)

    def incoming(chat, text, **kw):
        assert precheck(text, dict(chat_id=chat, user_id=chat, chat_type="private", message_id=text,
                                   account_id="page", **kw)) == {}

    incoming("one", "first")
    assert await rt.record_staff_message(bid, {"chat_id": "one", "account_id": "page", "platform": "messenger",
                                               "message_id": "auto", "text": "Welcome"}, automatic=True) == 1
    incoming("one", "second")
    incoming("one", "second")
    incoming("two", "from channel")
    await staff("two")
    incoming("three", "from inbox")
    inbox.ghi_su_kien(rt._bot_event(cfg, {"chat_id": "three", "account_id": "page"},
                                    sender_type="human", text="Already handled"))
    incoming("four", "taken over")
    inbox.dat_che_do(inbox.conversation_id_of("messenger", "page", "four"), "human")
    incoming("race", "race")
    incoming("comment", "public", comment=True)
    assert len(rt._OFFHOURS) == 5 and not calls
    await asyncio.gather(*(p["task"] for p in rt._OFFHOURS.values()))
    assert delays.count(300) == 5, delays
    assert sends == [("one", "Hello")], (sends, calls)
    assert len(calls) == 2 and any("first\nsecond" in c for c in calls), calls
    rows = inbox.tin_gan_day("messenger", "page", "one")
    assert [row["text"] for row in rows] == ["first", "Welcome", "second", "Hello"], rows
    incoming("stale", "settings changed")
    cfg["gio_truc"] = {}
    await asyncio.gather(*(p["task"] for p in rt._OFFHOURS.values()))
    assert len(calls) == 2
    cfg["gio_truc"] = hours
    incoming("stop", "bot stopped")
    rt.stop_bot(bid)
    assert not rt._OFFHOURS and len(calls) == 2


with patch.object(store, "get_bot", return_value=cfg), patch.object(rt, "_pace_reply", return_value=False), \
        patch.object(asyncio, "sleep", sleep), patch.object(localefmt, "now", return_value=datetime(2026, 12, 21, 12)):
    asyncio.run(exercise())
print("PASS weekly shifts and unanswered messages")
