"""When the Zalo label sync runs, and what it does around the merge (2026-12-27).

    python tests/python/test_zalo_label_sync_loop.py

`zalo_label_sync.sync` has its own test. Here: the read loop starts it when due and never twice at once, a tag edit in
Javis brings it forward, an account without full permission is left alone, a bot told to stay out of a label keeps
staying out after a rename, and the owner hears of edits Zalo keeps refusing once a day.
"""
import asyncio
import os
import tempfile
import time

from _paths import ROOT, SERVER  # noqa: F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-label-loop-")

import channel_accounts  # noqa: E402
import chatbot_store  # noqa: E402
import conversations as C  # noqa: E402
import mcp_store  # noqa: E402
import zalo_label_sync as S  # noqa: E402
import zalo_personal_channel as Z  # noqa: E402

fails = []


def check(name, cond, detail=None):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond or detail is None else f"  [{detail}]"))
    if not cond:
        fails.append(name)


CONN = {"id": "acc", "label": "Shop", "connector_id": "zalo", "perm": "full"}
labels = [{"id": 1, "name": "Family", "emoji": "", "color": "#d91b1b", "threads": [{"threadId": "u1", "threadType": 0}]}]
calls = []


async def fake_goi(conn, tool, args):
    calls.append(tool)
    if tool == "zalo_get_labels":
        return {"labels": [dict(x, threads=list(x["threads"])) for x in labels], "version": len(calls)}
    for o in args["ops"]:
        if o["op"] == "rename":
            labels[0]["name"] = o["name"]
    return {"changed": True, "results": [{"op": o["op"], "ok": True, "id": o.get("id")} for o in args["ops"]],
            "labels": labels, "version": len(calls)}


Z._goi = fake_goi
Z._cau_hinh = lambda: {"acc": True}
Z._registry_self = lambda cid: ("1000", "Shop")
mcp_store.list_connections = lambda: [{"id": "acc"}]
bot = {"id": "b1", "skip_labels": ["gia đình", "family"], "accounts": [{"id": "acc"}]}
patches = []
chatbot_store.bots_using_account = lambda aid: [bot] if aid in ("acc", "acc2") else []
chatbot_store.update_bot = lambda bid, patch: (patches.append((bid, patch)), bot.update(patch), (True, ""))[-1]
C.ghi_su_kien({"channel": "zalo_personal", "account_id": "acc", "chat_type": "private", "external_chat_id": "u1",
               "external_user_id": "u1", "sender_name": "Lan", "external_message_id": "1", "sender_type": "customer", "text": "hi"})
cid = C.conversation_id_of("zalo_personal", "acc", "u1")


def tag():
    return C.conversation_tags([cid])[cid][0]


async def main():
    tt = Z._TT.setdefault("acc", {})
    now = time.time()
    # ---- when ----
    Z._start_label_turn(CONN, tt, now)
    check("the first sync waits a little after start-up", "label_task" not in tt and tt["labels_due"] > now + 5)
    check("the loop wakes for it", 0 < Z._label_wait(tt, now)[0] <= Z.LABEL_SYNC_FIRST)
    due = now + Z.LABEL_SYNC_FIRST + 1
    Z._start_label_turn(CONN, tt, due)
    first = tt["label_task"]
    Z._start_label_turn(CONN, tt, due + 1)
    check("one sync at a time", tt["label_task"] is first)
    check("the loop does not tick while one runs", Z._label_wait(tt, due) == [])
    await first
    check("the label became a tag on its chat", tag()["name"] == "Family")
    check("the bot's label cache is fresh too", (await Z.labels_of_chat("acc", "u1")) == ["Family"] and calls == ["zalo_get_labels"], calls)
    check("nobody looks at the inbox: the next one in five minutes", 290 < tt["labels_due"] - time.time() <= 300)
    Z.inbox_open()
    check("the inbox opens: the next one now", tt["labels_due"] <= time.time() + 0.1)
    Z._start_label_turn(CONN, tt, time.time() + 1)
    await tt["label_task"]
    check("while it is open: every minute", 50 < tt["labels_due"] - time.time() <= 60)
    before = tt["labels_due"]
    Z.inbox_open()
    check("the page's own refreshes do not bring it forward", tt["labels_due"] == before)

    # ---- an edit in Javis ----
    C.TAG_LISTENERS.append(Z.sync_labels_soon)
    C.update_tag(tag()["id"], name="Relatives")
    check("a tag edit in Javis brings the sync forward", 0 < tt["labels_due"] - time.time() <= Z.LABEL_SYNC_SOON)
    Z._start_label_turn(CONN, tt, time.time() + 2)
    await tt["label_task"]
    check("and the label follows", labels[0]["name"] == "Relatives")
    check("a bot told to stay out of that label still is", bot["skip_labels"] == ["gia đình", "Relatives"] and len(patches) == 1, bot)
    labels[0]["name"] = "Home"
    await Z._label_turn(CONN, tt)
    check("also when the owner renames it in the Zalo app", bot["skip_labels"] == ["gia đình", "Home"] and tag()["name"] == "Home", bot)

    # ---- while a sync still has edits to send, or cannot send one ----
    C.update_tag(tag()["id"], name="Relatives")
    C.create_tag("Bad")
    C.ghi_su_kien({"channel": "zalo_personal", "account_id": "acc", "chat_type": "private", "external_chat_id": "u2",
                   "external_user_id": "u2", "sender_name": "Mai", "external_message_id": "2", "sender_type": "customer", "text": "hi"})
    C.set_conversation_tag(C.conversation_id_of("zalo_personal", "acc", "u2"), next(t["id"] for t in C.list_tags() if t["name"] == "Bad"), True)

    async def refusing(conn, tool, args):
        if any(o["op"] == "create" for o in args.get("ops") or []):
            raise RuntimeError("Zalo refused the name")
        return await fake_goi(conn, tool, args)
    Z._goi = refusing
    await Z._label_turn(CONN, tt)
    check("a rename that got through beside a refused edit: the bot stays out at once", tt["labels_failed"] == 1 and
          chatbot_store.skips_by_label(bot, await Z.labels_of_chat("acc", "u1")) == "Relatives", (bot, Z._LABELS))
    Z._goi = fake_goi
    C.delete_tag(next(t["id"] for t in C.list_tags() if t["name"] == "Bad"))
    C.update_tag(tag()["id"], name="Home")
    await Z._label_turn(CONN, tt)

    # ---- names swapped, and a bot on two accounts ----
    bot["skip_labels"] = ["A"]
    Z._keep_skip_labels("acc", {"A": "B", "B": "A"})
    check("two names swapped: the bot stays out of the same label", bot["skip_labels"] == ["B"], bot)
    bot["skip_labels"] = ["A", "B"]
    Z._keep_skip_labels("acc", {"A": "B", "B": "C"})
    check("a chain of names moves the whole list", bot["skip_labels"] == ["B", "C"], bot)
    bot.update(skip_labels=["Friends"], accounts=[{"id": "acc"}, {"id": "acc2"}])
    Z._keep_skip_labels("acc", {"Friends": "Pals"})
    check("a second account whose labels nobody knows: the old name stays too", bot["skip_labels"] == ["Friends", "Pals"], bot)
    channel_accounts.get_account = lambda aid: {"id": aid, "channel": "messenger" if aid == "page" else "zalo_personal"}
    bot.update(skip_labels=["Friends"], accounts=[{"id": "acc"}, {"id": "page"}])
    Z._keep_skip_labels("acc", {"Friends": "Pals"})
    check("a Messenger page has no Zalo labels: no old name is kept for it", bot["skip_labels"] == ["Pals"], bot)
    bot["accounts"] = [{"id": "acc"}, {"id": "acc2"}]
    second = {"labels": [{"id": 1, "name": "Friends", "color": "#d91b1b", "threads": []}], "version": 1}

    async def acc2(tool, args):
        return second
    await S.sync("acc2", acc2)
    bot["skip_labels"] = ["Friends"]
    Z._keep_skip_labels("acc", {"Friends": "Pals"})
    check("a second account that has the old name: it stays too", bot["skip_labels"] == ["Friends", "Pals"], bot)
    second["labels"][0]["name"], second["version"] = "Pals", 2
    await S.sync("acc2", acc2, on_rename=lambda names, _now: Z._keep_skip_labels("acc2", names))
    check("one name is left when both accounts have the new one", bot["skip_labels"] == ["Pals"], bot)
    bot.update(skip_labels=["Home"], accounts=[{"id": "acc"}])

    # ---- an edit while a sync runs is not lost ----
    real = S.sync

    async def slow(*a, **k):
        out = await real(*a, **k)
        Z.sync_labels_soon()
        return out
    S.sync = slow
    await Z._label_turn(CONN, tt)
    S.sync = real
    check("an edit made while a sync runs gets its own sync soon", tt["labels_due"] - time.time() <= Z.LABEL_SYNC_SOON)

    # ---- permission ----
    ro = {}
    Z._start_label_turn(dict(CONN, perm="readonly"), ro, now)
    Z._start_label_turn(dict(CONN, perm="safe"), ro, now)
    check("an account without full permission is never synced", ro == {})
    for tool in ("zalo_get_labels", "zalo_edit_labels"):
        Z._start_label_turn(dict(CONN, deny_tools=[tool]), ro, now)
    check("nor one whose label tools are blocked on the Apps page", ro == {})

    # ---- the inbox switched off and on again while a sync runs ----
    Z._ket_noi, Z.start = lambda: [CONN], lambda: None
    hold = asyncio.Event()

    async def held(*a, **k):
        await hold.wait()
        return await real(*a, **k)
    S.sync = held
    tt["labels_due"] = 0
    Z._start_label_turn(CONN, tt, time.time())
    running = tt["label_task"]
    Z.bat("acc", False)
    Z.bat("acc", True)
    tt = Z._TT["acc"]
    Z._start_label_turn(CONN, tt, time.time())
    Z._start_label_turn(CONN, tt, time.time() + Z.LABEL_SYNC_FIRST + 1)
    check("no second sync beside one that is still running", tt["label_task"] is running and not running.done())
    hold.set()
    await running
    S.sync = real
    Z._start_label_turn(CONN, tt, time.time() + Z.LABEL_SYNC_FIRST + 1)
    check("and the next one starts when it is done", tt["label_task"] is not running)
    await tt["label_task"]

    # ---- failures ----
    said = []

    async def notify(chat, text, **kw):
        said.append(text)
    Z.NOTIFY_OWNER = notify

    async def refused(*a, **k):
        raise S.LabelSyncError("rename: too long")
    S.sync = refused
    waits = []
    for _ in range(5):
        await Z._label_turn(CONN, tt)
        waits.append(round(tt["labels_due"] - time.time()))
    await asyncio.sleep(0)
    check("a failing sync is tried less and less often", waits == sorted(waits) and waits[0] == 60 and waits[-1] == 900, waits)
    check("the owner hears of it once", len(said) == 1 and "Shop" in said[0], said)

    async def offline(*a, **k):
        raise RuntimeError("Not logged in")
    S.sync = offline
    C.ghi_trang_thai("zalo_label_bell:acc", "0")
    await Z._label_turn(CONN, tt)
    await asyncio.sleep(0)
    check("an account that is offline has its own notices", len(said) == 1)
    S.sync = real
    await Z._label_turn(CONN, tt)
    check("and is back to normal after one good sync", tt["labels_failed"] == 0 and tt["labels_due"] - time.time() <= 60)

    # ---- the loop's sleep ----
    Z.push_active = lambda c: True
    tt["labels_due"] = now + 40
    check("a pushing account sleeps until its next sync", abs(Z._loop_wait([CONN], {"acc"}, now) - 40) < 0.1)
    tt["nghi_toi"] = now + 90
    check("a resting account is not woken for labels", abs(Z._loop_wait([CONN], {"acc"}, now) - 90) < 0.1)

asyncio.run(main())
print()
if fails:
    print(f"FAIL - test_zalo_label_sync_loop: {len(fails)}")
    raise SystemExit(1)
print("OK - test_zalo_label_sync_loop: all pass")
