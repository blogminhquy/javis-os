"""Messenger: customers' messages that never reach Javis while the checklist stays green (issue #2172).

    python tests/run.py messenger_inbound_check      (no network: Graph is faked, the inbox is a temp store)

Field report: two customer DMs showed in the Page inbox but never in Javis, and `messenger_check` passed. The
checklist only read settings; `DeliveryWatch` only sees the Page's own echoes. Guarded:

  1. `standby` events (another app or the Page inbox holds the chat) are no longer dropped: the customer's message is
     filed in the inbox with no bot turn, the Page's echo is recorded as staff, the card says why, and the Page and
     app webhook subscribe `standby` (optional, never at the cost of `messages`).
  2. A webhook delivered an hour or more after the customer wrote is filed, not answered. A message already in the
     inbox (Meta delivering it again after a restart) gets no second answer.
  3. `inbound_check` reads the Page's own inbox and turns red when it holds customer messages Javis never got; a
     message still on its way, one stored under its id, one a quiet wait filed with a later one, or a deleted chat is
     no miss. Repair files the missed ones in the inbox at their real time, unread, with no bot answer.
  4. Meta unreachable when the bot starts: it tries again instead of staying deaf until the next restart. Issue #2268:
     the same after a Meta error, for as long as the bot is on, and its Page's messages are filed in the meantime.
  5. A server clock hours fast no longer makes every customer message "late" (filed, never answered): the arrival time
     is moved onto Meta's clock, read from the `Date` header of Graph answers. A real redelivery hours later is still
     filed, and an offset past 5 minutes shows on the bot card and the delivery row, asking for time sync (NTP).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
import time
from datetime import datetime, timezone

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-messenger-inbound-")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import httpx  # noqa: E402

import conversations  # noqa: E402
import messenger_bot as mb  # noqa: E402
import messenger_setup  # noqa: E402

_fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    if not ok:
        _fails.append(name)


PAGE = "1234567890123"
ACC = "acc-inbound"
TOKEN = "EAA" + "x" * 60
CUST = ["24000000000301", "24000000000302", "24000000000303", "24000000000304", "24000000000305"]


def make_bot(account_id=ACC):
    answered, dispatched, staff = [], [], []

    async def answer(text, meta, progress):
        answered.append((text, dict(meta)))
        return {"text": "", "files": [], "im_lang": True}

    async def name(client, psid, instagram=False):
        return "Khách"

    async def post(client, path, payload):
        return {"ok": True}

    async def event_fn(kind, tt):
        staff.append((kind, tt))

    bot = mb.MessengerBot({"page_id": PAGE, "access_token": TOKEN, "app_secret": "a" * 32}, "", answer,
                          giau_trang_thai=True, event_fn=event_fn)
    bot.account_id = account_id
    bot._name_of, bot._post_json, bot._client = name, post, object()

    async def dispatch(client, chat, text, meta=None):
        dispatched.append((chat, text))
    bot._dispatch = dispatch
    return bot, answered, dispatched, staff


def msg_ev(psid, mid, text="alo shop", ts=None):
    return {"sender": {"id": psid}, "recipient": {"id": PAGE}, "timestamp": int((ts or time.time()) * 1000),
            "message": {"mid": mid, "text": text}}


async def settle(until):
    for _ in range(200):
        if until():
            return
        await asyncio.sleep(0.01)


# ============================================================
# 1. standby events
# ============================================================
async def standby_case():
    bot, answered, dispatched, staff = make_bot()
    mb._REGISTRY[PAGE] = bot
    try:
        echo = {"sender": {"id": PAGE}, "recipient": {"id": CUST[0]}, "timestamp": int(time.time() * 1000),
                "message": {"mid": "m.sb.echo", "is_echo": True, "text": "Dạ shop đây ạ"}}
        n = await mb.handle_webhook({"object": "page", "entry": [{"id": PAGE, "standby": [
            msg_ev(CUST[0], "m.sb.1", "cho em hỏi giá"), echo]}]})
        await settle(lambda: answered and staff)
        await asyncio.sleep(0.02)
    finally:
        mb._REGISTRY.pop(PAGE, None)
    return n, answered, dispatched, staff, bot.loi_danh_tinh

n, answered, dispatched, staff, card = asyncio.run(standby_case())
check("a standby message is handed over, not dropped", n == 2, n)
check("it is filed in the inbox with no bot turn",
      len(answered) == 1 and answered[0][1].get("log_only") is True and answered[0][0] == "cho em hỏi giá"
      and dispatched == [], (answered, dispatched))
check("the Page's standby echo is recorded as a staff message", [k for k, _t in staff] == ["staff_sent"], staff)
check("the bot card says another app holds some chats", "Tin nhắn nâng cao" in card or "Advanced messaging" in card,
      card)
check("no em dash or en dash in the card note", not any(ch in card for ch in (chr(0x2014), chr(0x2013))), card)


async def subscribe(refuse):
    asked = []

    def graph(req):
        f = dict(req.url.params).get("subscribed_fields", "")
        asked.append(f)
        if any(x in f.split(",") for x in refuse):
            return httpx.Response(200, json={"error": {"code": 100, "message": "invalid field"}})
        return httpx.Response(200, json={"success": True})
    async with httpx.AsyncClient(transport=httpx.MockTransport(graph)) as c:
        return await mb.subscribe_page(c, PAGE, TOKEN), asked

r, asked = asyncio.run(subscribe(()))
check("the Page subscribes standby", r.get("ok") and "standby" in asked[0].split(","), asked)
r, asked = asyncio.run(subscribe(("standby",)))
check("standby refused: messages, echoes and referrals are still subscribed",
      r.get("ok") and asked[-1] == "messages,messaging_postbacks,message_echoes,messaging_referrals", (r, asked))

# ============================================================
# 2. Late and repeated webhooks
# ============================================================


async def late_case():
    bot, answered, dispatched, _s = make_bot()
    await bot._on_event(msg_ev(CUST[1], "m.late.1", "còn hàng không", ts=time.time() - 3 * 3600))
    await bot._on_event(msg_ev(CUST[1], "m.fresh.1", "alo", ts=time.time() - 30))
    return answered, dispatched

answered, dispatched = asyncio.run(late_case())
check("a webhook 3 hours late is filed, not answered",
      [a[0] for a in answered] == ["còn hàng không"] and answered[0][1].get("log_only") is True, answered)
check("a fresh message is still answered", dispatched == [(CUST[1], "alo")], dispatched)


async def redelivered_case():
    conversations.ghi_su_kien({"channel": "messenger", "account_id": ACC, "external_chat_id": CUST[2],
                               "sender_type": "customer", "sender_id": CUST[2], "text": "ship về Huế bao lâu",
                               "external_message_id": "m.dup.1"})
    bot, answered, dispatched, _s = make_bot()        # a restart: `_seen` is empty
    await bot._on_event(msg_ev(CUST[2], "m.dup.1", "ship về Huế bao lâu"))
    return answered, dispatched

answered, dispatched = asyncio.run(redelivered_case())
check("a message already in the inbox gets no second answer after a restart", answered == [] and dispatched == [],
      (answered, dispatched))


async def owner_channel_case():
    bot, answered, dispatched, _s = make_bot(account_id="")
    await bot._on_event(msg_ev(CUST[3], "m.own.late", "cũ", ts=time.time() - 3 * 3600))
    await bot._on_event(msg_ev(CUST[3], "m.own.sb", "giữ", ts=time.time()), standby=True)
    return answered, dispatched

answered, dispatched = asyncio.run(owner_channel_case())
check("the owner's own channel still answers its owner late, and never answers a standby message",
      answered == [] and dispatched == [(CUST[3], "cũ")], (answered, dispatched))

# ============================================================
# 3. inbound_check: the Page's inbox against Javis's
# ============================================================
NOW = time.time()


def gtime(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")


def page_inbox(convs, error=None):
    calls = []

    def graph(req):
        calls.append((req.url.path, dict(req.url.params)))
        if req.url.path.endswith(f"/{PAGE}/conversations"):
            if error:
                return httpx.Response(200, json={"error": {"code": 10, "message": error}})
            return httpx.Response(200, json={"data": [
                {"id": f"t_{i}", "updated_time": gtime(max(m[2] for m in msgs)),
                 "messages": {"data": [{"id": mid, "created_time": gtime(at), "message": text,
                                        "from": {"id": who, "name": "Chị Lan" if who != PAGE else "Shop"}}
                                       for mid, who, at, text in msgs]}}
                for i, msgs in enumerate(convs)]})
        return httpx.Response(404, json={"error": {"message": "unexpected"}})
    return graph, calls


async def inbound(graph, repair=False):
    async with httpx.AsyncClient(transport=httpx.MockTransport(graph)) as c:
        return await messenger_setup.inbound_check(c, ACC, PAGE, TOKEN, "a" * 32, repair=repair, now=NOW)

# Stored in Javis's inbox: a message by id, and one gathered turn filed under its last message's id.
conversations.ghi_su_kien({"channel": "messenger", "account_id": ACC, "external_chat_id": CUST[3],
                           "sender_type": "customer", "sender_id": CUST[3], "text": "ok", "external_message_id": "m.k1",
                           "created_at": NOW - 5 * 3600})
conversations.ghi_su_kien({"channel": "messenger", "account_id": ACC, "external_chat_id": CUST[4],
                           "sender_type": "customer", "sender_id": CUST[4], "text": "a\nb", "external_message_id": "m.g2",
                           "created_at": NOW - 2 * 3600 + 20})
convs = [
    [("m.miss.1", CUST[0], NOW - 3 * 3600, "giá bao nhiêu ạ"), ("m.page.1", PAGE, NOW - 3 * 3600 + 60, "Dạ")],
    [("m.miss.2", CUST[1], NOW - 1 * 3600, "")],                     # a photo: no text in Graph
    [("m.k1", CUST[3], NOW - 5 * 3600, "ok")],                       # stored under its id
    [("m.g1", CUST[4], NOW - 2 * 3600, "a"), ("m.g2", CUST[4], NOW - 2 * 3600 + 10, "b")],   # one gathered turn
    [("m.new.1", CUST[2], NOW - 60, "vừa nhắn")],                    # still on its way
    [("m.old.1", "24000000000399", NOW - 30 * 3600, "hôm kia")],     # older than the window
]
graph, calls = page_inbox(convs)
res = asyncio.run(inbound(graph))
row = res["item"]
check("the check reads the Page's own Messenger inbox with the Page token",
      calls and calls[0][1].get("platform") == "messenger" and calls[0][1].get("access_token") == TOKEN
      and calls[0][1].get("appsecret_proof"), calls[:1])
check("two customer messages on the Page that never reached Javis turn the row red",
      row["id"] == "inbound" and row["ok"] is False and [m["id"] for m in res["missed"]] == ["m.miss.1", "m.miss.2"],
      (row, res["missed"]))
check("the row names how many, and the fix names Repair and the likely causes",
      row["detail"].startswith("2 ") and "pages_messaging" in row["fix"] and row["auto"] is True, row)
check("the Page's own message, one stored by id, a gathered turn, a fresh one and an old one are no miss",
      not {"m.page.1", "m.k1", "m.g1", "m.g2", "m.new.1", "m.old.1"} & {m["id"] for m in res["missed"]}, res["missed"])

seen_bot, *_ = make_bot()
seen_bot._seen.add("m.miss.2")
mb._REGISTRY[PAGE] = seen_bot
try:
    res = asyncio.run(inbound(page_inbox(convs)[0]))
finally:
    mb._REGISTRY.pop(PAGE, None)
check("a message the running bot already received (still in its queue) is no miss",
      [m["id"] for m in res["missed"]] == ["m.miss.1"], res["missed"])

res = asyncio.run(inbound(page_inbox(convs)[0], repair=True))
check("Repair files the missed messages in the inbox", res["caught_up"] == 2 and res["item"]["ok"] is None,
      (res["caught_up"], res["item"]))
got = conversations.tin_theo_id("messenger", ACC, CUST[0], "m.miss.1")
check("at the time the customer wrote, as a customer message",
      got.get("sender_type") == "customer" and abs(float(got.get("created_at") or 0) - (NOW - 3 * 3600)) < 2
      and got.get("text") == "giá bao nhiêu ạ", got)
photo = conversations.tin_theo_id("messenger", ACC, CUST[1], "m.miss.2")
check("a message with no text still gets a line", bool(photo.get("text")), photo)
res = asyncio.run(inbound(page_inbox(convs)[0]))
check("checked again: green, and the row shows the latest customer message Javis got",
      res["item"]["ok"] is True and res["missed"] == [] and ":" in res["item"]["detail"], res["item"])


async def caught_up_then_webhook():
    bot, answered, dispatched, _s = make_bot()
    await bot._on_event(msg_ev(CUST[0], "m.miss.1", "giá bao nhiêu ạ", ts=NOW - 3 * 3600))
    return answered, dispatched

answered, dispatched = asyncio.run(caught_up_then_webhook())
check("Meta delivering a caught-up message late gets no bot answer", answered == [] and dispatched == [],
      (answered, dispatched))

conversations.ghi_su_kien({"channel": "messenger", "account_id": ACC, "external_chat_id": "24000000000777",
                           "sender_type": "customer", "sender_id": "24000000000777", "text": "x",
                           "external_message_id": "m.del.0", "created_at": NOW - 9 * 3600})
cid = conversations.tin_theo_id("messenger", ACC, "24000000000777", "m.del.0")["conversation_id"]
conversations.delete_conversation(cid)
deleted = [[("m.del.1", "24000000000777", NOW - 8 * 3600, "x")]]
res = asyncio.run(inbound(page_inbox(deleted)[0]))
check("a chat the owner deleted is no miss", res["item"]["ok"] is True and res["missed"] == [], res)

res = asyncio.run(inbound(page_inbox(convs, error="Requires pages_messaging permission")[0]))
check("Graph refusing the read is a warning, never red", res["item"]["ok"] is None and res["missed"] == [], res)


async def broken_graph():
    def graph(req):
        raise httpx.ConnectError("no route")
    return await inbound(graph)

res = asyncio.run(broken_graph())
check("no network to Meta: a warning, never an exception", res["item"]["ok"] is None, res)

# ============================================================
# 4. Meta unreachable at start
# ============================================================


async def start_retry():
    calls = []

    async def whoami(c, page_id, token, secret=""):
        calls.append(1)
        if len(calls) == 1:
            return {"ok": False, "net": True, "error": "Could not reach Meta"}
        return {"ok": True, "username": PAGE, "bot_name": "Shop"}

    async def subscribe(c, page_id, token):
        return {"ok": True, "feed": True}

    real = mb.whoami, mb.subscribe_page, mb.START_RETRY_S
    mb.whoami, mb.subscribe_page, mb.START_RETRY_S = whoami, subscribe, (0,)
    bot, *_ = make_bot(account_id="")
    try:
        bot.start()
        await settle(lambda: PAGE in mb.registered())
        return len(calls), PAGE in mb.registered(), bot.status
    finally:
        bot.stop()
        mb.whoami, mb.subscribe_page, mb.START_RETRY_S = real

n_calls, listening, status = asyncio.run(start_retry())
check("Meta unreachable at start: the bot tries again and listens", n_calls == 2 and listening and status == "polling",
      (n_calls, listening, status))

# ============================================================
# 4b. Issue #2268: a Meta error at start no longer leaves the Page deaf
# ============================================================
# Field report: three Pages stopped getting customer messages from 01:20 one night while two others kept working, and
# the repair kept pulling the missed ones in. A start check that failed on a Meta error (not the network) used to end
# the bot for good: nothing registered for the Page, every webhook dropped with one log line, until the next restart.


async def start_after_meta_error():
    calls, waits = [], []

    async def whoami(c, page_id, token, secret=""):
        calls.append(1)
        if len(calls) <= 3:
            return {"ok": False, "error": "(4) Application request limit reached"}
        return {"ok": True, "username": PAGE, "bot_name": "Shop"}

    async def subscribe(c, page_id, token):
        return {"ok": True, "feed": True}

    real_sleep = asyncio.sleep

    async def no_wait(t):
        if t:
            waits.append(t)
        await real_sleep(0)

    real = mb.whoami, mb.subscribe_page, mb.START_RETRY_S, mb.asyncio.sleep
    mb.whoami, mb.subscribe_page, mb.START_RETRY_S = whoami, subscribe, (5, 7)
    bot, answered, dispatched, _staff = make_bot()
    waiting_seen = []
    try:
        mb.asyncio.sleep = no_wait
        bot.start()
        await settle(lambda: PAGE in mb.registered() or (waiting_seen.append(mb._WAITING.get(PAGE) is bot) and False))
        return len(calls), waits, PAGE in mb.registered(), bot.status, any(waiting_seen), PAGE in mb._WAITING
    finally:
        mb.asyncio.sleep = real[3]
        bot.stop()
        mb.whoami, mb.subscribe_page, mb.START_RETRY_S = real[:3]

n_calls, waits, listening, status, was_waiting, still_waiting = asyncio.run(start_after_meta_error())
check("#2268 a Meta error at start: the bot tries again and listens",
      n_calls == 4 and listening and status == "polling", (n_calls, listening, status))
check("#2268 past the last step it keeps trying at the longest one", [w for w in waits if w in (5, 7)] == [5, 7, 7],
      waits)
check("#2268 waiting while it tries, no longer waiting once it listens", was_waiting and not still_waiting,
      (was_waiting, still_waiting))


async def filed_while_waiting():
    bot, answered, dispatched, staff = make_bot()
    mb._WAITING[PAGE] = bot
    try:
        echo = {"sender": {"id": PAGE}, "recipient": {"id": CUST[4]}, "timestamp": int(time.time() * 1000),
                "message": {"mid": "m.wait.echo", "is_echo": True, "text": "Dạ shop nghe ạ"}}
        n = await mb.handle_webhook({"object": "page", "entry": [{"id": PAGE, "messaging": [
            msg_ev(CUST[4], "m.wait.1", "shop còn hàng không"), echo,
            {"sender": {"id": CUST[4]}, "recipient": {"id": PAGE}, "read": {"watermark": 1}}]}]})
        await settle(lambda: answered and staff)
        await asyncio.sleep(0.02)
    finally:
        mb._WAITING.pop(PAGE, None)
    return n, answered, dispatched, staff, bot.loi_danh_tinh

n, answered, dispatched, staff, card = asyncio.run(filed_while_waiting())
check("#2268 a message for a Page whose bot is still starting is handed over, not dropped", n == 2, n)
check("#2268 it is filed in the inbox with no bot turn",
      len(answered) == 1 and answered[0][1].get("log_only") is True and answered[0][0] == "shop còn hàng không"
      and dispatched == [], (answered, dispatched))
check("#2268 the Page's own send is still recorded as staff", [k for k, _t in staff] == ["staff_sent"], staff)
check("#2268 no 'another app holds the chat' note for it", "Advanced messaging" not in card and "nâng cao" not in card,
      card)


async def wrong_secret_does_not_loop():
    calls = []

    async def whoami(c, page_id, token, secret=""):
        calls.append(1)
        return {"ok": False, "config": True, "error": "App secret"}

    real = mb.whoami, mb.START_RETRY_S
    mb.whoami, mb.START_RETRY_S = whoami, (0,)
    bot, *_ = make_bot()
    try:
        bot.start()
        await settle(lambda: bot._task.done())
        return len(calls), bot._task.done(), PAGE in mb._WAITING
    finally:
        bot.stop()
        mb.whoami, mb.START_RETRY_S = real

n_calls, done, waiting = asyncio.run(wrong_secret_does_not_loop())
check("#2268 an App secret from another app stops at once (only the owner can fix it)",
      n_calls == 1 and done and not waiting, (n_calls, done, waiting))
stopped_bot, *_ = make_bot()
mb._WAITING[PAGE] = stopped_bot
stopped_bot.stop()
check("#2268 switching the bot off ends the wait", PAGE not in mb._WAITING)

# ============================================================
# 5. The server clock against Meta's
# ============================================================
from email.utils import formatdate  # noqa: E402

AHEAD = 2 * 3600


def reset_clock():
    clock = getattr(mb, "META_CLOCK", None)
    if clock is not None:
        clock.samples.clear()


def dated(meta_now, body):
    """A Graph answer stamped with Meta's clock at `meta_now`."""
    def graph(req):
        return httpx.Response(200, json=body, headers={"Date": formatdate(meta_now, usegmt=True)})
    return graph


async def skewed_case(ahead):
    """The server clock runs `ahead` seconds fast: Meta's clock reads `time.time() - ahead`."""
    reset_clock()
    meta_now = time.time() - ahead
    async with httpx.AsyncClient(transport=httpx.MockTransport(dated(meta_now, {"id": PAGE, "name": "Shop"}))) as c:
        who = await mb.whoami(c, PAGE, TOKEN, "a" * 32)        # the bot's own call at start
    bot, answered, dispatched, _s = make_bot()
    await bot._on_event(msg_ev(CUST[0], f"m.skew.{ahead}", "còn size M không", ts=meta_now - 30))
    bot._show_notes()
    return who, answered, dispatched, bot.loi_danh_tinh

who, answered, dispatched, card = asyncio.run(skewed_case(AHEAD))
check("server clock 2 hours fast: a fresh customer message is answered, not filed late",
      who.get("ok") and dispatched == [(CUST[0], "còn size M không")] and answered == [], (who, answered, dispatched))
check("the bot card says the server clock is about 2 hours off and asks for time sync",
      "NTP" in card and ("2 tiếng" in card or "2 hours" in card), card)
check("no em dash or en dash in the clock note", not any(ch in card for ch in (chr(0x2014), chr(0x2013))), card)
who, answered, dispatched, card = asyncio.run(skewed_case(-AHEAD))
check("server clock 2 hours slow: a fresh message is answered, and the card says so",
      dispatched == [(CUST[0], "còn size M không")] and "NTP" in card, (dispatched, card))


async def true_redelivery():
    """A correct clock (Meta's `Date` matches it) and a message Meta delivers 2 hours after it was written."""
    reset_clock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(dated(time.time(), {"id": PAGE, "name": "Shop"}))) as c:
        await mb.whoami(c, PAGE, TOKEN, "a" * 32)
    bot, answered, dispatched, _s = make_bot()
    await bot._on_event(msg_ev(CUST[1], "m.redeliver.1", "shop ơi", ts=time.time() - AHEAD))
    bot._show_notes()
    return answered, dispatched, bot.loi_danh_tinh

answered, dispatched, card = asyncio.run(true_redelivery())
check("a correct clock and a real redelivery 2 hours late: still filed, not answered",
      [a[0] for a in answered] == ["shop ơi"] and answered[0][1].get("log_only") is True and dispatched == [],
      (answered, dispatched))
check("a correct clock shows no clock note", "NTP" not in card, card)


async def stale_reading():
    """No recent reading, and the server clock was set 2 hours fast since: a message that looks late takes a reading
    from Graph before it is judged."""
    reset_clock()
    meta_now = time.time() - AHEAD
    bot, answered, dispatched, _s = make_bot()
    reads = []

    def graph(req):
        reads.append(req.url.path)
        return dated(meta_now, {"id": PAGE})(req)
    bot._client = httpx.AsyncClient(transport=httpx.MockTransport(graph))
    try:
        await bot._on_event(msg_ev(CUST[2], "m.stale.1", "alo", ts=meta_now - 30))
        await bot._on_event(msg_ev(CUST[2], "m.stale.2", "alo nữa", ts=meta_now - 20))
    finally:
        await bot._client.aclose()
    return reads, answered, dispatched

reads, answered, dispatched = asyncio.run(stale_reading())
check("no recent reading: one Graph read sets the clock, and both messages are answered",
      reads == [f"/{mb.GRAPH_VERSION}/{PAGE}"] and [d[1] for d in dispatched] == ["alo", "alo nữa"] and answered == [],
      (reads, answered, dispatched))


async def inbound_with_skew(ahead):
    reset_clock()
    meta_now = NOW - ahead
    async with httpx.AsyncClient(transport=httpx.MockTransport(dated(meta_now, {"data": []}))) as c:
        return await messenger_setup.inbound_check(c, ACC, PAGE, TOKEN, "a" * 32, now=NOW)

row = asyncio.run(inbound_with_skew(AHEAD))["item"]
check("the delivery check reads the clock from the Page inbox answer and warns about it",
      row["ok"] is None and "NTP" in row["detail"] and "NTP" in row["fix"], row)
row = asyncio.run(inbound_with_skew(2))["item"]
check("a clock a few seconds off is no warning", row["ok"] is True and "NTP" not in row["detail"], row)
reset_clock()

print()
print("ALL OK" if not _fails else f"{len(_fails)} FAILED: {_fails}")
sys.exit(1 if _fails else 0)
