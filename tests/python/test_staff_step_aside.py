"""The bot steps aside for a while after a staff member answers from the channel's own app (issue #1693).

    python tests/run.py staff_step_aside      (no network)

A message a staff member writes in the Zalo OA app or the Page inbox was recorded, but the chat stayed with the bot, so
the customer's next message was answered by the bot over the staff member. Now the bot stays out of that chat for its
"step aside after you type" time (`nhuong_tay_phut`), counted from the staff member's last message, and answers again
by itself afterwards. The chat stays in "ai" mode. Off unless the owner sets a number: blank or 0 = never (owner,
2026-11-22).

What the channel sends by itself (a welcome message, an automatic reply seconds after the customer's message) must not
count, or the bot would go quiet for every new customer.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-staff-aside-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import bot_gateway  # noqa: E402
import chatbot_log  # noqa: E402
import chatbot_runtime as rt  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402

fails = []


def check(name, cond, more=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(more)[:300] + "]") if more and not cond else ""))
    if not cond:
        fails.append(name)


def run(coro):
    return asyncio.run(coro)


BRAIN = Path(tempfile.mkdtemp(prefix="javis-staff-aside-brain-"))
ENGINE_CALLS = []
WHILE_COMPOSING = []      # coroutines run while the fake engine "composes" (a staff member writing meanwhile)


async def engine(text, meta=None, progress=None, channel="telegram", bot=None):
    ENGINE_CALLS.append(text)
    while WHILE_COMPOSING:
        await WHILE_COMPOSING.pop(0)
    return {"text": "Dạ em chào chị ạ", "files": []}


rt.wire(answer=engine, brain_root=lambda b: str(BRAIN), read_agent=lambda b, s: ({"name": "Hoa"}, ""))
bot_id, _err = chatbot_store.create_bot({"name": "Shop bot", "agent_slug": "cskh", "brain": "b", "token": "1:staff",
                                         "nhuong_tay_phut": "10"})
answer = rt._make_answer_fn(bot_id)
CFG = chatbot_store.get_bot(bot_id)
T0 = time.time()


def meta_of(chat, **more):
    return dict({"chat_id": chat, "chat_type": "private", "user_name": "Lan", "user_id": chat}, **more)


def staff(chat, text="Em gửi chị báo giá ạ", mid="", ts=None, files=None):
    return run(rt.record_staff_message(bot_id, {
        "chat_id": chat, "account_id": "", "message_id": mid, "text": text, "platform": "zalo_oa",
        "files": files or [], "ts": T0 if ts is None else ts}))


def customer_row(chat, text, at, mid):
    ev = rt._bot_event(CFG, meta_of(chat), sender_type="customer", sender_name="Lan", text=text,
                         external_message_id=mid)
    ev["created_at"] = at
    return conversations.ghi_su_kien(ev)


def turn(chat, text, **more):
    before = len(ENGINE_CALLS)
    out = run(answer(text, meta_of(chat, **more)))
    return out, len(ENGINE_CALLS) - before


def mode_of(chat):
    aid, kenh = rt._tai_khoan_cua(CFG, meta_of(chat))
    return conversations.che_do(kenh, aid, chat)


# ============================================================
# 1. The step-aside time comes from the bot's own setting
# ============================================================
check("blank setting: the bot never steps aside for staff (owner's default)",
      rt.staff_yield_seconds({}) == 0 and rt.staff_yield_seconds({"nhuong_tay_phut": ""}) == 0
      and rt.staff_yield_seconds({"nhuong_tay_phut": None}) == 0)
check("a number of minutes is used", rt.staff_yield_seconds({"nhuong_tay_phut": 3}) == 180
      and rt.staff_yield_seconds({"nhuong_tay_phut": "5"}) == 300)
check("0 = never step aside", rt.staff_yield_seconds({"nhuong_tay_phut": 0}) == 0)

# ============================================================
# 2. A staff member answers: the bot stays out, the chat stays "ai", the customer's message is kept
# ============================================================
A = "chat-a"
customer_row(A, "Cho em xin báo giá", T0 - 120, "a1")
n = staff(A, mid="oa-1")
check("the staff message is recorded", n == 1, n)
out, calls = turn(A, "Còn hàng không shop?", received_at=T0 + 30)
check("the bot stays quiet for the customer's next message", out.get("im_lang") is True and not out.get("text") and calls == 0,
      (out, calls))
rows = conversations.tin_gan_day(*reversed(rt._tai_khoan_cua(CFG, meta_of(A))), A, 10)
check("the customer's message is still in the inbox", any(r["text"] == "Còn hàng không shop?" for r in rows), rows)
check("the chat stays in ai mode: nothing to hand back", mode_of(A) == "ai", mode_of(A))

# The window passed: the bot answers again by itself.
rt._STAFF_AT[rt._staff_key(CFG, meta_of(A))] = time.time() - 601
out, calls = turn(A, "Shop ơi?")
check("after the step-aside time the bot answers again", calls == 1 and out.get("text"), (out, calls))
check("and the mark is gone", rt._staff_key(CFG, meta_of(A)) not in rt._STAFF_AT)

# The same staff message delivered twice does not start the time again.
again = staff(A, mid="oa-1", ts=time.time())
check("a repeated message id is not recorded and does not step aside again",
      again == 0 and rt._staff_key(CFG, meta_of(A)) not in rt._STAFF_AT, again)

# ============================================================
# 3. What the channel sends by itself is not a staff member
# ============================================================
B = "chat-b"
n = staff(B, text="Cảm ơn bạn đã quan tâm OA!", mid="oa-w")
out, calls = turn(B, "Chào shop", received_at=T0 + 60)
check("a welcome message (the customer never wrote) is recorded but the bot still answers",
      n == 1 and calls == 1 and out.get("text"), (n, out, calls))

C = "chat-c"
customer_row(C, "user_submit_info", T0 - 3, "c1")
n = staff(C, text="Hãy bấm QUAN TÂM để nhận tin", mid="oa-auto")
out, calls = turn(C, "Shop có ship không?", received_at=T0 + 60)
check("an automatic reply 3 seconds after the customer's message does not silence the bot",
      n == 1 and calls == 1, (n, out, calls))

# The automatic reply can be recorded BEFORE the customer's own turn reaches the runtime (the turn waits for a name
# lookup or a download). The customer's message arrived within seconds of it: still automatic, and forgotten.
D = "chat-d"
customer_row(D, "Hôm qua em có hỏi", T0 - 86400, "d1")
n = staff(D, text="Shop sẽ trả lời bạn sớm nhất", mid="oa-auto2", ts=T0)
check("the automatic reply was taken for a person at first", rt._staff_key(CFG, meta_of(D)) in rt._STAFF_AT)
out, calls = turn(D, "Cho em hỏi giá", received_at=T0 - 2)
check("the message that triggered it is answered", calls == 1 and out.get("text"), (out, calls))
out, calls = turn(D, "Em cần gấp ạ", received_at=T0 + 40)
check("and so is the next one: the mark was dropped", calls == 1, (out, calls))

E = "chat-e"
customer_row(E, "Cho em hỏi", T0 - 90, "e1")
n = staff(E, text="Dạ chị cần gì ạ?", mid="oa-p")
out, calls = turn(E, "Em muốn đặt 2 chai", received_at=T0 + 20)
check("a person answering 90 seconds later does make the bot step aside", n == 1 and calls == 0 and out.get("im_lang"),
      (n, out, calls))

# Issue #2132: the automatic-reply test looked both ways (`abs()`), so a staff member's answer that the customer
# replied to within 10 seconds was taken for an automatic reply, and the bot answered over the staff member.
I = "chat-i"
customer_row(I, "Cho em hỏi size", T0 - 90, "i1")
n = staff(I, text="Dạ chị mặc size M nhé", mid="oa-i", ts=T0)
out, calls = turn(I, "Vậy lấy M ạ", received_at=T0 + 6.9)
check("#2132: the customer answers a staff member 6.9 s later, and the bot stays out",
      n == 1 and calls == 0 and out.get("im_lang") is True, (n, out, calls))
check("#2132: and the step-aside mark is kept for the rest of the time",
      rt._staff_key(CFG, meta_of(I)) in rt._STAFF_AT)

check("#2132: a staff message stamped up to 2 s before the customer's (webhooks out of order) is still automatic",
      rt.is_auto_reply(T0 - 1.5, T0) is True and rt.is_auto_reply(T0 + 3, T0) is True)
check("#2132: 3 s or more before the customer's message it is a person",
      rt.is_auto_reply(T0 - 3, T0) is False and rt.is_auto_reply(T0 - 6.9, T0) is False)
check("#2132: a message 10 s or more after the customer's is a person, as before",
      rt.is_auto_reply(T0 + 10, T0) is False and rt.is_auto_reply(T0 + 90, T0) is False)

# The customer's message can be stored between the staff message's arrival and its recording: the newest customer
# message is then a few seconds AFTER the staff message, and the staff message is still a person's.
check("#2132: a staff message 5 s before the newest stored customer message is remembered",
      rt.note_staff_message(CFG, meta_of("chat-j"), T0, T0 + 5) is True
      and rt._staff_key(CFG, meta_of("chat-j")) in rt._STAFF_AT)
check("#2132: one 2 s after it is still taken for an automatic reply",
      rt.note_staff_message(CFG, meta_of("chat-k"), T0 + 2, T0) is False
      and rt._staff_key(CFG, meta_of("chat-k")) not in rt._STAFF_AT)

# A turn that gathered several messages (the quiet wait, or messages queued while the bot was busy) carries the meta of
# the LAST one. The channel's automatic reply answers the FIRST, so with only the last arrival a customer who wrote
# twice within the quiet wait was taken to be answering a person, and the bot stayed silent for the whole time.
L = "chat-l"
customer_row(L, "Hôm qua em có hỏi", T0 - 86400, "l1")
staff(L, text="Cảm ơn bạn đã nhắn tin, shop sẽ trả lời sớm", mid="oa-auto-l", ts=T0 + 1)
merged = bot_gateway.merge_meta(meta_of(L, received_at=T0, message_id="l2"), meta_of(L, received_at=T0 + 4, message_id="l3"))
check("#2132: a gathered turn keeps when each message arrived", merged.get("received_times") == [T0, T0 + 4],
      merged.get("received_times"))
before = len(ENGINE_CALLS)
out = run(answer("Shop ơi\nCòn hàng không", merged))
check("#2132: an automatic reply to the first of two gathered messages does not silence the bot",
      len(ENGINE_CALLS) - before == 1 and out.get("text"), out)
check("#2132: and its mark is dropped", rt._staff_key(CFG, meta_of(L)) not in rt._STAFF_AT)

M = "chat-m"
customer_row(M, "Cho em hỏi size", T0 - 90, "m1")
staff(M, text="Dạ chị mặc size M nhé", mid="oa-m", ts=T0)
merged = bot_gateway.merge_meta(meta_of(M, received_at=T0 + 3), meta_of(M, received_at=T0 + 6))
before = len(ENGINE_CALLS)
out = run(answer("Vậy lấy M\nShip luôn nhé", merged))
check("#2132: two gathered messages answering a staff member still keep the bot out",
      len(ENGINE_CALLS) == before and out.get("im_lang") is True, out)

many = {}
for i in range(bot_gateway.RECEIVED_TIMES_MAX + 10):
    many = bot_gateway.merge_meta(many or meta_of("x", received_at=T0), meta_of("x", received_at=T0 + i + 1))
kept = many.get("received_times") or []
check("the arrival list is capped and keeps the first arrival",
      len(kept) == bot_gateway.RECEIVED_TIMES_MAX and kept[0] == T0 and kept[-1] == T0 + bot_gateway.RECEIVED_TIMES_MAX + 10,
      (len(kept), kept[:2], kept[-1:]))

# ============================================================
# 3b. Issue #2524: the staff message reaches Javis before the customer's message it answers
# ============================================================
# Pancake (TikTok): the customer wrote at 11:09:02 on the channel, staff answered at 11:09:25, but the poller handed
# the staff message over first. The inbox had no customer message yet, so the staff message was taken for a welcome
# message and the bot answered over the staff member. It is now held and judged when the customer's turn arrives,
# against the time the channel gives for that message (`received_at`, the channel clock the staff "ts" uses too).
N = "chat-n"
n = staff(N, text="Dạ full size chị nhé", mid="pk-n1", ts=T0 + 23)
check("#2524: a staff message with no customer message yet sets no mark at once",
      n == 1 and rt._staff_key(CFG, meta_of(N)) not in rt._STAFF_AT and rt._staff_key(CFG, meta_of(N)) in rt._STAFF_HELD)
out, calls = turn(N, "full ạ", received_at=T0)
check("#2524: the customer's earlier message arrives later: the bot stays out",
      calls == 0 and out.get("im_lang") is True, (out, calls))
check("#2524: and the staff message now counts for the step-aside time",
      rt._staff_key(CFG, meta_of(N)) in rt._STAFF_AT and rt._staff_key(CFG, meta_of(N)) not in rt._STAFF_HELD)
out, calls = turn(N, "còn màu đen không", received_at=T0 + 60)
check("#2524: the customer's next message waits for the staff member too", calls == 0 and out.get("im_lang"), (out, calls))

# The welcome protection still holds: a held message written BEFORE the customer's first message is the page's own.
O = "chat-o"
staff(O, text="Chào mừng bạn đến với shop!", mid="pk-o1", ts=T0 - 30)
out, calls = turn(O, "Shop ơi", received_at=T0)
check("#2524: a held message written before the customer's first message is a welcome: the bot answers",
      calls == 1 and out.get("text") and rt._staff_key(CFG, meta_of(O)) not in rt._STAFF_AT, (out, calls))
check("#2524: and nothing stays held", rt._staff_key(CFG, meta_of(O)) not in rt._STAFF_HELD)

# A held automatic reply written seconds after the customer's message is still the channel's, not a person.
P = "chat-p"
staff(P, text="Shop sẽ phản hồi bạn sớm", mid="pk-p1", ts=T0 + 3)
out, calls = turn(P, "Cho em hỏi giá", received_at=T0)
check("#2524: a held automatic reply 3 s after the customer's message does not silence the bot",
      calls == 1 and out.get("text") and rt._staff_key(CFG, meta_of(P)) not in rt._STAFF_AT, (out, calls))

# A channel that does not say when its message was written: the turn's arrival is "now", so a held message is older
# and treated as a welcome, as before this fix.
Q = "chat-q"
staff(Q, text="Xin chào", mid="pk-q1", ts=time.time() - 5)
out, calls = turn(Q, "Alo shop")
check("#2524: no channel time on the turn: a held message is still a welcome", calls == 1 and out.get("text"),
      (out, calls))

# ============================================================
# 3c. Issue #2524: a staff member writes WHILE the bot composes, and the bot has no wait left to make
# ============================================================
# The person check ran only after the random reply wait, and composing that took longer than the wait skipped both:
# the bot sent its answer right after a staff member's. The check now runs before every send.
R = "chat-r"
customer_row(R, "Cho em hỏi", T0 - 300, "r0")
n_ai_before = sum(1 for m in conversations.tin_gan_day(*reversed(rt._tai_khoan_cua(CFG, meta_of(R))), R, 50)
                  if m.get("sender_type") == "ai")
WHILE_COMPOSING.append(rt.record_staff_message(bot_id, {
    "chat_id": R, "account_id": "", "message_id": "pk-r1", "text": "Dạ em báo giá chị nhé", "platform": "pancake",
    "files": [], "ts": time.time() + 30}))
out, calls = turn(R, "Giá sao shop?", received_at=time.time())
check("#2524: staff answers during composing (no wait configured): the reply is not sent",
      calls == 1 and out.get("im_lang") is True and not out.get("text"), (out, calls))
last = (chatbot_log.doc(bot_id, 1) or [{}])[-1]
check("#2524: the bot log says a person took the chat", last.get("bo_qua") == "taken_over_while_waiting", last)
n_ai_after = sum(1 for m in conversations.tin_gan_day(*reversed(rt._tai_khoan_cua(CFG, meta_of(R))), R, 50)
                 if m.get("sender_type") == "ai")
check("#2524: and the dropped reply is not written as the bot's words", n_ai_after == n_ai_before, (n_ai_before, n_ai_after))

S = "chat-s"
customer_row(S, "Cho em hỏi", T0 - 300, "s0")
WHILE_COMPOSING.append(asyncio.sleep(0))
out, calls = turn(S, "Giá sao shop?", received_at=time.time())
check("#2524: nobody wrote during composing: the reply goes out as before", calls == 1 and out.get("text"), (out, calls))

src = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
check("#2524: the person check is no longer behind the random wait",
      "and await _pace_reply(" not in src and "taken = _person_took_over(" in src)

# ============================================================
# 4. Events with nothing in them, bots set to 0, groups
# ============================================================
F = "chat-f"
customer_row(F, "Alo", T0 - 90, "f1")
check("an empty event is not recorded and does not step aside",
      staff(F, text="", mid="oa-empty") == 0 and rt._staff_key(CFG, meta_of(F)) not in rt._STAFF_AT)

G = "chat-g"
customer_row(G, "Alo", T0 - 90, "g1")
staff(G, mid="oa-g")
real_get = chatbot_store.get_bot
chatbot_store.get_bot = lambda bid: dict(real_get(bid) or {}, nhuong_tay_phut=0) if bid == bot_id else real_get(bid)
try:
    out, calls = turn(G, "Còn hàng không?", received_at=T0 + 30)
finally:
    chatbot_store.get_bot = real_get
check("a bot set to 0 minutes never steps aside", calls == 1 and out.get("text"), (out, calls))

H = "chat-h"
customer_row(H, "Alo", T0 - 90, "h1")
staff(H, mid="oa-h")
chatbot_store.get_bot = lambda bid: dict(real_get(bid) or {}, nhuong_tay_phut=None) if bid == bot_id else real_get(bid)
try:
    out, calls = turn(H, "Còn hàng không?", received_at=T0 + 30)
finally:
    chatbot_store.get_bot = real_get
check("a bot with the setting left blank never steps aside either (the default)", calls == 1 and out.get("text"),
      (out, calls))

check("a group chat is never held back by a staff mark",
      rt.staff_yielding(CFG, dict(meta_of(E), chat_type="group"), T0 + 20) is False
      and rt.staff_yielding(CFG, meta_of(E, received_at=T0 + 20), T0 + 20) is True)

# Confirmed staff has a reliable author. Automated events stay in history without setting any mark.
event = rt._make_event_fn(bot_id)
page = {"chat_id": "pzl_g_123", "chat_type": "group", "platform": "pancake", "ts": T0,
        "customer_name": "Shop", "network": "zalo"}
run(event("automatic_sent", dict(page, message_id="ad", text="Welcome")))
key = rt._staff_key(CFG, page)
rows = conversations.tin_gan_day(*key)
check("automatic context reaches history without a handoff",
      len(rows) == 1 and rows[0]["sender_type"] == "ai" and "automatic" in rows[0]["metadata_json"]
      and key not in rt._STAFF_HELD and not rt.staff_yielding(CFG, page, T0 + 1), rows)
rt.record_bot_message(CFG, page, "Good morning")
run(event("staff_sent", dict(page, message_id="echo", text="Good morning", confirmed_staff=False, ts=time.time())))
check("a repeated bot text is not another staff row", len(conversations.tin_gan_day(*key)) == 2
      and not rt.staff_yielding(CFG, page, T0 + 1))
run(event("staff_sent", dict(page, message_id="real", text="I can help", confirmed_staff=True, sender_name="Lan")))
check("an identified group member triggers handoff even without prior customer history",
      rt.staff_yielding(CFG, page, T0 + 1) and not rt.staff_yielding(CFG, page, T0 + 601))
check("the inbox keeps the staff member's name", conversations.tin_gan_day(*key)[-1]["sender_name"] == "Lan")

# ============================================================
# A restart in the middle of a staff member's chat (issue #2832): the marks are in memory, the inbox is not
# ============================================================
def restart():
    for store in (rt._STAFF_AT, rt._STAFF_HELD, rt._CONFIRMED_STAFF, rt._STAFF_RESTORED):
        store.clear()
    rt._STARTED_AT = time.time()


NOW = time.time()
customer_row("r-staff", "Cho em xin báo giá", NOW - 200, "r1")
staff("r-staff", mid="r-oa1", ts=NOW - 100)
staff("r-welcome", text="Cảm ơn bạn đã quan tâm OA!", mid="r-oa2", ts=NOW - 100)
staff("r-old", mid="r-oa3", ts=NOW - 700)
customer_row("r-auto", "Chào shop", NOW - 100, "r4")
staff("r-auto", text="Shop sẽ trả lời ngay ạ", mid="r-oa4", ts=NOW - 98)
customer_row("r-both", "Chào shop", NOW - 300, "r5")
staff("r-both", mid="r-oa5", ts=NOW - 200)
customer_row("r-both", "Dạ vâng", NOW - 100, "r6")
staff("r-both", text="Shop sẽ trả lời ngay ạ", mid="r-oa6", ts=NOW - 98)
# A returning customer writes, the Page's instant reply lands 1 second later, the turn runs after the quiet wait: the
# customer's row is written last. The bot answered, so that reply was no person; nor is it after the restart.
for chat, answered in (("r-instant", True), ("r-instant-cut", False)):
    customer_row(chat, "Hôm trước em có hỏi", NOW - 5000, chat)
    staff(chat, text="Shop sẽ trả lời ngay ạ", mid=chat + "-auto", ts=NOW - 11)
    if answered:
        check("the live turn is not silenced by the instant reply", turn(chat, "Cho em xin giá", received_at=NOW - 12)[1] == 1)
    else:       # the server stopped before the bot answered
        rt.record_customer_message(CFG, dict(meta_of(chat), message_id=chat + "-q", received_at=NOW - 12), "Cho em xin giá")
page_busy = dict(page, chat_id="pzl_g_busy")
run(rt._make_event_fn(bot_id)("staff_sent", dict(page_busy, ts=NOW - 60, message_id="busy", text="Để mình hỗ trợ", confirmed_staff=True)))
for i in range(40):
    conversations.ghi_su_kien(rt._bot_event(CFG, page_busy, sender_type="customer", sender_name="M", text=f"m{i}",
                                            external_message_id=f"busy{i}"))
time.sleep(0.01)
restart()
out, calls = turn("r-staff", "Còn hàng không shop?")
check("after a restart the bot still stays out of the chat a staff member was in", out.get("im_lang") is True and calls == 0,
      (out, calls))
check("the mark is back with the time the staff member wrote, not the time of the restart",
      abs(rt._STAFF_AT.get(rt._staff_key(CFG, meta_of("r-staff")), 0) - (NOW - 100)) < 1)
for chat, why in (("r-welcome", "a welcome message"), ("r-old", "a staff message older than the step-aside time"),
                  ("r-auto", "the channel's automatic reply")):
    check(f"after a restart {why} does not silence the bot", turn(chat, "Shop ơi")[1] == 1)
check("after a restart the instant reply to a returning customer does not silence the bot", turn("r-instant", "Shop ơi")[1] == 1)
check("not even when the restart came before the bot's answer", turn("r-instant-cut", "Shop ơi")[1] == 1)
check("a staff member in a busy group is found again", rt.staff_yielding(CFG, page_busy))
check("an automatic reply after a person's message does not hide the person", turn("r-both", "Shop ơi")[1] == 0)
check("a confirmed staff member in a group is remembered too", rt.staff_yielding(CFG, page, T0 + 5)
      and not rt.staff_yielding(CFG, page, T0 + 601))

reads = []
real_read = conversations.tin_gan_day
conversations.tin_gan_day = lambda *a, **k: reads.append(a) or real_read(*a, **k)
try:
    rt.staff_yielding(CFG, meta_of("r-staff"), NOW)
    rt.staff_yielding(dict(CFG, nhuong_tay_phut=""), meta_of("r-new"), NOW)
    rt.staff_yielding(CFG, meta_of("r-new"), rt._STARTED_AT + 601)
    check("the inbox is asked once per chat, never for a bot that does not step aside, nor once the time has passed",
          reads == [], reads)
finally:
    conversations.tin_gan_day = real_read
restart()

# The store of marks cannot grow without end.
for i in range(rt._STAFF_AT_MAX + 50):
    rt.note_staff_message(CFG, meta_of(f"many-{i}"), T0 + i, T0 - 100)
check("old marks are dropped when there are too many", len(rt._STAFF_AT) <= rt._STAFF_AT_MAX, len(rt._STAFF_AT))
for i in range(rt._STAFF_AT_MAX + 50):
    rt.note_staff_message(CFG, meta_of(f"held-{i}"), T0 + i, None)
check("held marks are capped too", len(rt._STAFF_HELD) <= rt._STAFF_AT_MAX, len(rt._STAFF_HELD))

print()
if fails:
    print(f"{len(fails)} FAILED:")
    for f in fails:
        print("  - " + f)
    sys.exit(1)
print("OK - test_staff_step_aside: all pass")
