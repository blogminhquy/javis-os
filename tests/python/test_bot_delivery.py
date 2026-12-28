"""The inbox says whether a bot's answer reached the customer, on every channel (issue #2814).

    python tests/run.py bot_delivery      (no network: every provider is faked)

The answer is written in the inbox before the channel sends it, and a refusal was only printed. The customer kept
waiting while the inbox showed an ordinary answer. Guarded:
  1. The outcome of a turn: accepted, failed, partial, unknown; a send that never left is not "unknown".
  2. Messenger, end to end: refusal, half an answer, timeout, a photo that fails, a turn cut short. Meta's raw words are
     in the log, the token never is.
  3. The owner's bell: once per bot in a while, with how many more failed; not for a person who blocked the Page.
  4. Every core channel reports what it sent and what it could not.
  5. The inbox: only a pending answer is settled, once; a stuck one reads as unknown; both languages have the words.
  6. A channel that does not report (a Store pack) keeps its answers without a mark.
"""
from _paths import ROOT  # noqa: F401
import asyncio
import contextlib
import io
import json
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-bot-delivery-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import httpx  # noqa: E402

import bot_delivery  # noqa: E402
import bot_gateway  # noqa: E402
import chatbot_runtime as rt  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402
import messenger_bot  # noqa: E402

BRAIN = Path(tempfile.mkdtemp(prefix="brain-delivery-"))
(BRAIN / "menu.jpg").write_bytes(b"photo")
PAGE, TOKEN = "1234567890123", "EAABsecretpagetoken123"
REAL_CLIENT = httpx.AsyncClient
_fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{str(detail)[:400]}]"))
    if not ok:
        _fails.append(name)


# ---- 1. The outcome -----------------------------------------------------------------------------------------------
def outcome(*notes, interrupted=False):
    d = bot_delivery.Delivery()
    for ok, error in notes:
        d.note(ok, error)
    return d.state(interrupted)


check("everything taken: accepted", outcome((True, ""), (True, "")) == "accepted")
check("first message refused: failed", outcome((False, "code 10")) == "failed")
check("one out, one refused: partial", outcome((True, ""), (False, "code 10")) == "partial")
check("a timeout after the request left: unknown", outcome((False, "ReadTimeout: ")) == "unknown")
check("a connection that never opened: failed, nothing left", outcome((False, "ConnectError: no route")) == "failed")
check("cut short before anything went out: unknown", outcome(interrupted=True) == "unknown")
check("cut short after the first message: partial", outcome((True, ""), interrupted=True) == "partial")
check("a transport that reported nothing: no outcome", outcome() == "")
bot_delivery.note(False, "outside a turn")       # must not raise
check("outside a turn there is no delivery", bot_delivery.current() is None)


# ---- 2. Messenger, end to end --------------------------------------------------------------------------------------
ANSWER = {"text": "", "files": []}
BELLS = []
LINKS = []


async def engine(text, meta=None, progress=None, channel="telegram", bot=None):
    return dict(ANSWER)


rt.wire(answer=engine, brain_root=lambda b: str(BRAIN), read_agent=lambda b, s: ({"name": "Hoa"}, ""),
        notify=lambda text, channel="": (BELLS.append(text), LINKS.append(channel)))
BOT, _err = chatbot_store.create_bot({"name": "Shop bot", "agent_slug": "cskh", "brain": "b", "token": "1:delivery"})
REAL_ANSWER = rt._make_answer_fn(BOT)


def refusal(code, subcode=None, message="(#10) not allowed", status=400):
    return httpx.Response(status, json={"error": {"code": code, "error_subcode": subcode, "type": "OAuthException",
                                                  "message": message, "fbtrace_id": "TRACE9"}})


class Meta:
    """Graph: `plan` answers the messages of the turn in order ("ok", "hang", a Response or an exception)."""

    def __init__(self, *plan):
        self.plan, self.sent = list(plan), []

    async def __call__(self, req):
        body = req.content.decode("utf-8", "replace")
        if "sender_action" in body:
            return httpx.Response(200, json={"ok": True})
        step = self.plan.pop(0) if self.plan else "ok"
        if isinstance(step, Exception):
            raise step
        if step == "hang":
            await asyncio.sleep(60)
        if step != "ok":
            return step
        self.sent.append(body)
        return httpx.Response(200, json={"message_id": f"m{len(self.sent)}"})


def inbox(channel, chat, account=PAGE):
    cid = conversations.conversation_id_of(channel, account, chat)
    return conversations.tin_nhan(cid, limit=50) if cid else []


def messenger_turn(chat, text, *plan, cut=False, bot_cls=messenger_bot.MessengerBot):
    """One customer message answered with `text`: (receipt on the inbox row, what the log said, Graph)."""
    ANSWER["text"] = text
    graph, log = Meta(*plan), io.StringIO()
    bot = bot_cls({"page_id": PAGE, "access_token": TOKEN}, "", REAL_ANSWER, download_dir=BRAIN, giau_trang_thai=True)

    async def go():
        async with REAL_CLIENT(transport=httpx.MockTransport(graph)) as client:
            task = asyncio.create_task(bot._turn(client, chat, "Còn hàng không?", {
                "platform": "messenger", "_kenh": "messenger", "account_id": PAGE, "chat_id": chat,
                "chat_type": "private", "user_id": chat, "user_name": "Lan"}))
            if cut:
                while not graph.sent:
                    await asyncio.sleep(0.01)
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    real = httpx.AsyncClient
    httpx.AsyncClient = lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(graph), **kw)
    try:
        with contextlib.redirect_stderr(log):
            asyncio.run(go())
    finally:
        httpx.AsyncClient = real
    row = [m for m in inbox("messenger", chat) if m["sender_type"] == "ai"][-1]
    return row["metadata"].get("delivery"), log.getvalue(), graph


LONG = "Dạ còn ạ. " * 260       # two Messenger messages
got, _log, graph = messenger_turn("p1", "Dạ còn ạ")
check("a delivered answer: accepted, no error", got == {"state": "accepted", "error": "", "reason": ""}, got)
check("nothing rang", not BELLS, BELLS)

got, log, _g = messenger_turn("p2", "Dạ còn ạ", refusal(10, 2018300, f"(#10) another app; token {TOKEN}"))
check("a refused answer: failed, with the reason in words", got and got["state"] == "failed"
      and ("app khác" in got["error"] or "another app" in got["error"]), got)
check("the log has Meta's code, subcode, type, trace and words",
      all(x in log for x in ("code=10", "subcode=2018300", "type=OAuthException", "trace=TRACE9", "(#10) another app")), log)
check("the log never has the token", TOKEN not in log and "EAAB" not in log, log)
check("the owner's bell rang once, naming the customer", len(BELLS) == 1 and "Lan" in BELLS[0], BELLS)
check("a tap on it opens that chat", LINKS[-1].startswith("chatbot-chat:"), LINKS)


def in_list(chat):
    cid = conversations.conversation_id_of("messenger", PAGE, chat)
    return next(c for c in conversations.cho_tra_loi(hours=0) if c["id"] == cid) if any(
        c["id"] == cid for c in conversations.cho_tra_loi(hours=0)) else None


check("the chat counts as unanswered and the list shows the customer's words, not the answer that never left",
      (in_list("p2") or {}).get("last_message") == "Còn hàng không?" and in_list("p1") is None, (in_list("p2"), in_list("p1")))
held = conversations._conn().execute("SELECT SUM(unanswered) FROM inbox_counts").fetchone()[0]
check("the count beside the filter agrees", held == 1, held)

got, _log, graph = messenger_turn("p3", LONG, "ok", refusal(10, 2018278))
check("the second message refused: partial", got and got["state"] == "partial" and got["error"] and len(graph.sent) == 1, got)
got, _log, _g = messenger_turn("p4", "Dạ còn ạ", httpx.ReadTimeout("slow"))
check("no answer from Meta: unknown, never sent twice", got and got["state"] == "unknown", got)
check("an answer that may have arrived does not put the chat back", in_list("p4") is None)
got, _log, _g = messenger_turn("p8", "Dạ còn ạ", httpx.Response(504, text="<html>gateway timeout"))
check("a gateway that gave up waiting: unknown, not failed", got and got["state"] == "unknown", got)
got, log, _g = messenger_turn("p5", "Menu đây ạ\n\n![](menu.jpg)", "ok", refusal(100, 2018047, "upload failed"))
check("the words went out, the photo did not: partial, and the log says why",
      got and got["state"] == "partial" and "2018047" in log, (got, log))
got, _log, _g = messenger_turn("p6", LONG, "ok", "hang", cut=True)
check("a turn cut short mid-answer: partial, no invented error", got and got["state"] == "partial"
      and got["reason"] == "interrupted" and not got["error"], got)

# ---- 3. The bell ---------------------------------------------------------------------------------------------------
check("the failures after the first did not ring again", len(BELLS) == 1, len(BELLS))
cfg = chatbot_store.get_bot(BOT)
at = rt._NOT_DELIVERED[BOT][0] + rt.NOT_DELIVERED_BELL_S + 1
check("after the pause it rings again, saying how many more failed",
      rt._bell_not_delivered(BOT, cfg, {"user_name": "Mai"}, "x", "failed", now=at) and "Mai" in BELLS[-1]
      and "4" in BELLS[-1].split("Lỗi")[-1].split("Error")[-1], BELLS[-1])
rt._NOT_DELIVERED.clear()
n = len(BELLS)
got, _log, _g = messenger_turn("p7", "Dạ còn ạ", refusal(551, 1545041, "This person isn't available"))
check("a person who blocked the Page: marked in the inbox, no bell", got and got["state"] == "failed" and len(BELLS) == n, got)

got, _log, _g = messenger_turn("p9", "Menu đây ạ\n\n![](menu.jpg)", refusal(551, 1545041, "gone"), refusal(551, 1545041, "gone"))
check("the photo after the refused text does not ring either", got and got["state"] == "failed" and len(BELLS) == n, (got, BELLS[n:]))

# ---- 4. Every core channel reports ---------------------------------------------------------------------------------
import discord_bot  # noqa: E402
import lark_bot  # noqa: E402
import slack_bot  # noqa: E402
import telegram_bot  # noqa: E402
import threads_bot  # noqa: E402
import wechat_bot  # noqa: E402
import whatsapp_bot  # noqa: E402
import zalo_bot  # noqa: E402
import zalo_oa_bot  # noqa: E402


def answering(*results):
    left = list(results)

    async def fake(*_a, **_k):
        return left.pop(0) if len(left) > 1 else left[0]
    return fake


def tg(status, body):
    return types.SimpleNamespace(status_code=status, text=json.dumps(body), json=lambda: body)


DICT_OK, DICT_BAD = {"ok": True}, {"ok": False, "error": "refused"}
CHANNELS = {
    "whatsapp": (whatsapp_bot.WhatsAppBot, "_send_one", DICT_OK, DICT_BAD),
    "wechat": (wechat_bot.WeChatBot, "_send_one", DICT_OK, DICT_BAD),
    "zalo_oa": (zalo_oa_bot.ZaloOABot, "_send_one", DICT_OK, DICT_BAD),
    "threads": (threads_bot.ThreadsBot, "_reply", DICT_OK, DICT_BAD),
    "slack": (slack_bot.SlackBot, "_post", DICT_OK, DICT_BAD),
    "zalo": (zalo_bot.ZaloBot, "_api", {"ok": True}, {"ok": False, "description": "refused"}),
    "lark": (lark_bot.LarkBot, "_post", {"code": 0}, {"code": 99, "msg": "refused"}),
    "discord": (discord_bot.DiscordBot, "_post_message", (200, {"id": "1"}), (403, {"message": "refused"})),
    "telegram": (telegram_bot.TelegramBot, "_post", tg(200, {"ok": True}),
                 tg(400, {"ok": False, "description": "refused"})),
}


def send_with(cls, method, result):
    bot = object.__new__(cls)
    bot.__dict__.update(giau_trang_thai=True, last_error="", _reply_to={}, _thread={}, _threads_joined=set(),
                        _topics={}, chat_ids=[])
    bot._topic_of = lambda chat: None
    setattr(bot, method, answering(result))

    async def go():
        d, token = bot_delivery.begin()
        try:
            await bot._send(None, "c1", "hello")
        finally:
            bot_delivery.end(token)
        return d
    with contextlib.redirect_stderr(io.StringIO()):
        return asyncio.run(go())


for name, (cls, method, good, bad) in CHANNELS.items():
    d = send_with(cls, method, good)
    e = send_with(cls, method, bad)
    check(f"{name}: says so when it went out and when it did not", cls.REPORTS_DELIVERY and d.state() == "accepted"
          and e.state() == "failed" and "refused" in e.error, (d.state(), e.state(), e.error))
for name, method, body in (("telegram", "_post", tg(502, {"ok": False, "description": "Bad Gateway"})),):
    d = send_with(CHANNELS[name][0], method, body)
    check(f"{name}: a 5xx may have gone through", d.state() == "unknown", d.state())


class Hangs:
    async def post(self, *_a, **_k):
        raise httpx.ReadTimeout("slow")


async def before_the_message(bot, chat):
    d, token = bot_delivery.begin()
    try:
        await bot._send(Hangs(), chat, "hello")
    finally:
        bot_delivery.end(token)
    return d.state()
with contextlib.redirect_stderr(io.StringIO()):
    lark = asyncio.run(before_the_message(lark_bot.LarkBot({"app_id": "a", "app_secret": "b"}, "", None, giau_trang_thai=True), "oc_1"))
    threads = asyncio.run(before_the_message(threads_bot.ThreadsBot({"user_id": "1", "access_token": "t"}, "", None, giau_trang_thai=True), "p"))
check("a timeout on the call before the message (Lark's token, Threads' container): failed, nothing went out",
      (lark, threads) == ("failed", "failed"), (lark, threads))
src = {n: (ROOT / "server" / f"{n}_bot.py").read_text(encoding="utf-8") for n in list(CHANNELS) + ["messenger"]}
check("no channel sends the files of an answer without reporting them", all(
    s.count("ok, err = await self.send_file(") == s.count("bot_delivery.note(ok, err)\n") - (n == "messenger")
    for n, s in src.items()), {n: s.count("bot_delivery.note(ok, err)\n") for n, s in src.items()})
for name in ("whatsapp", "wechat", "zalo_oa"):
    check(f"{name}: a file that fails leaves a line in the log of a customer bot too",
          f"[{name} send file]" in src[name])

# ---- 5. The inbox --------------------------------------------------------------------------------------------------
CFG = {"id": "b1", "name": "Bot", "channel": "whatsapp"}
META = {"_kenh": "whatsapp", "account_id": "wa", "chat_id": "w1", "chat_type": "private"}


def last():
    return inbox("whatsapp", "w1", "wa")[-1]["metadata"].get("delivery")


rid = rt.record_bot_message(CFG, META, "one", sending=True)
check("written before the send: sending", last() == {"state": "sending"}, last())
check("an unknown state is refused", not conversations.set_delivery(rid, "read_by_customer"))
check("settled once", conversations.set_delivery(rid, "failed", "why") and last()["error"] == "why"
      and not conversations.set_delivery(rid, "accepted") and last()["state"] == "failed", last())
rid = rt.record_bot_message(CFG, META, "two", sending=True)
check("nothing reported: the mark goes away", conversations.set_delivery(rid, "") and last() is None, last())
rid = rt.record_bot_message(CFG, META, "three")
check("an answer without a pending receipt is never settled", not conversations.set_delivery(rid, "failed") and last() is None)
rid = rt.record_bot_message(CFG, META, "four", sending=True)
with conversations._lock:
    conversations._conn().execute("UPDATE messages SET created_at=created_at-? WHERE id=?",
                                  (conversations.ZALO_SENDING_STALE + 5, rid))
    conversations._conn().commit()
check("left on sending for too long: unknown", last() == {"state": "unknown", "error": "", "reason": "stale"}, last())
js = (ROOT / "dashboard" / "conversations.js").read_text(encoding="utf-8")
for lang in ("vi", "en"):
    words = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    for state in ("sending", "failed", "partial", "unknown"):
        check(f"{lang}: the inbox has words for {state}", bool(words.get(f"ht.reply_{state}")) and f"ht.reply_{state}" in js)


# ---- 6. A channel that does not report -----------------------------------------------------------------------------
class PackBot(messenger_bot.MessengerBot):
    REPORTS_DELIVERY = False


got, _log, _g = messenger_turn("p8", "Dạ còn ạ", refusal(10), bot_cls=PackBot)
check("a channel that does not report keeps its answers unmarked", got is None, got)
check("reporting is something a channel opts into", bot_gateway.HangLuot.REPORTS_DELIVERY is False)

print()
if _fails:
    print(f"{len(_fails)} failed: " + "; ".join(_fails))
    sys.exit(1)
print("ALL PASS")
