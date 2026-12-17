"""Issue #2372: in a personal-Zalo group, what ONE member sends close together ends in ONE answer.

    python tests/run.py zalo_group_merge      (no network, fake MCP)

Real case (14/12/2026): a member sent three photos of export slips, then "@bot cập nhật phiếu xuất 985"; the bot
answered twice for one job. Groups never merged anything, because each message goes through tag detection and the reply
judge in order, across many people. Now, by default and with no setting:
  - a member's message that will be answered makes that member's answer still being written stale: it is not sent, and
    the new turn answers both (a note for the model, the photos shown again);
  - photos a member sends while their own call is still being answered join that call;
  - other members' messages are never merged into it and never make it stale;
  - a plain text that calls the bot, with nothing else pending, is answered at once (no wait added).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-group-merge-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_runtime as cr  # noqa: E402
import zalo_personal_channel as zc  # noqa: E402
import channels.zalo_personal as zp  # noqa: E402
from channels.zalo_personal import Transport  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:400]}]"))
    if not cond:
        fails.append(name)


zp.PHOTO_GATHER_S = 0.15
zp.PHOTO_FOLLOW_S = 0.1
zc.ket_noi_theo_id = lambda cid: {"id": cid, "label": "Bot"}
zc.nhan_dien_goi = lambda cid, ev, labels: (str(ev.get("text") or "").startswith("@bot"), False)


async def _no_labels(*a, **k):
    return []
zc.labels_of_chat = _no_labels


class _Policy:
    def __init__(self):
        self.kept = []

    def nho_anh(self, meta):
        self.kept.append(meta)

    def prepare(self, text, meta):
        return None

    def replied(self, meta, text):
        pass


TURNS = []      # (text, meta) each time the bot starts writing
SENT = []       # (thread, reply, user_id)
HOLD = {}       # text -> asyncio.Event the fake engine waits on before it finishes


async def _answer(text, meta, _p):
    """Like `chatbot_runtime._answer` where it matters: the stale check after composing."""
    TURNS.append((text, dict(meta)))
    ev = HOLD.get(text)
    if ev is not None:
        await ev.wait()
    if cr._luot_cu(meta):
        return {"text": "", "files": [], "im_lang": True, "khach_nhan_them": True, "photos": cr.turn_photo_links(meta)}
    return {"text": "Dạ: " + text[-40:], "files": []}


def make(mode):
    TURNS.clear()
    SENT.clear()
    HOLD.clear()
    zc._BO_DO.clear()
    def precheck(text, meta):
        # The bot's "speak when" rule, as `chatbot_runtime._ly_do_im` applies it: None = go on, {} = stay silent.
        return None if mode == "always" or meta.get("mentioned") or meta.get("reply_to_bot") else {}
    t = Transport("conn-g", [], _answer, policy=_Policy(), precheck_fn=precheck,
                  cfg_fn=lambda: {"reply_when": mode, "group_typing": False})
    zc._BOTS["conn-g"] = t

    async def _gui(thread, cau, chat_type="private", meta=None, receipt_row=0):
        SENT.append((thread, cau, (meta or {}).get("user_id")))
        return True
    t._gui = _gui
    return t


_n = [0]


def msg(text, sender="u7", **kw):
    _n[0] += 1
    ev = {"chat_type": "group", "message_type": "text", "text": text, "external_chat_id": "g1",
          "external_message_id": f"m{_n[0]}", "sender_id": sender, "sender_name": "Lan" if sender == "u7" else "Hoa",
          "sender_type": "customer", "account_id": "conn-g", "created_at": time.time(), "metadata": {}}
    ev.update(kw)
    return ev


def photo(n, sender="u7"):
    url = f"https://f21-zpc.zdn.vn/jpg/p{n}.jpg"
    return msg(url, sender, message_type="image", metadata={"image_url": url})


def spawn(t, ev):
    return asyncio.get_running_loop().create_task(t.xu_ly(ev))


async def settle(s=0.05):
    await asyncio.sleep(s)


# ---- 1. A call with nothing pending is answered at once, stamped for the stale check ----
async def s1():
    t = make("mention")
    t0 = time.monotonic()
    await t.xu_ly(msg("@bot cập nhật phiếu xuất 985"))
    return t, time.monotonic() - t0
t, took = asyncio.run(s1())
check("a call with nothing pending: answered once, no wait added", len(SENT) == 1 and took < 0.5, (SENT, took))
check("the turn carries seq_cuoi for the stale check", TURNS and TURNS[0][1].get("seq_cuoi") is not None, TURNS)
check("nothing is left in flight after the turn", getattr(t, "_member_turns", None) == {}, getattr(t, "_member_turns", None))


# ---- 2. "Mọi tin": photos, then the request while the photo turn is being written: ONE answer, with the photos ----
async def s2():
    t = make("always")
    HOLD["[3 ảnh, không kèm lời nhắn]"] = asyncio.Event()
    for i in (1, 2, 3):
        await t.xu_ly(photo(i))
    await asyncio.sleep(zp.PHOTO_GATHER_S + 0.1)       # the photo turn starts and is being written
    started = [x[0] for x in TURNS]
    task = spawn(t, msg("@bot cập nhật phiếu xuất 985"))
    await settle()
    HOLD["[3 ảnh, không kèm lời nhắn]"].set()
    await task
    await settle(0.2)
    return started
started = asyncio.run(s2())
check("always: the photo turn had started before the request came", started == ["[3 ảnh, không kèm lời nhắn]"], started)
check("always: exactly one answer goes out", len(SENT) == 1 and SENT[0][2] == "u7", SENT)
last = TURNS[-1][1] if TURNS else {}
check("always: the answer is the request's turn", TURNS and TURNS[-1][0] == "@bot cập nhật phiếu xuất 985", TURNS)
check("always: it carries the photo turn in a note for the model",
      "CHƯA" in (last.get("ghi_chu_dau") or "") and "[3 ảnh, không kèm lời nhắn]" in (last.get("ghi_chu_dau") or ""), last)
check("always: it shows the three photos",
      [x["url"][-6:] for x in last.get("_anh_cho_urls") or []] == ["p1.jpg", "p2.jpg", "p3.jpg"], last)


# ---- 3. "Được gọi tên": "@bot gửi dưới đây", then photos while that call is answered: ONE answer, with the photos --
async def s3():
    t = make("mention")
    HOLD["@bot em gửi phiếu dưới đây"] = asyncio.Event()
    task = spawn(t, msg("@bot em gửi phiếu dưới đây"))
    await settle()
    await t.xu_ly(photo(4))
    await t.xu_ly(photo(5))
    HOLD["@bot em gửi phiếu dưới đây"].set()
    await task
    await asyncio.sleep(zp.PHOTO_FOLLOW_S + 0.2)
    return t
t = asyncio.run(s3())
check("mention: photos during the call make the first answer stale; one answer in all", len(SENT) == 1, SENT)
last = TURNS[-1][1] if TURNS else {}
check("mention: the answer is the gathered photos' turn, answered like the call",
      TURNS and TURNS[-1][0] == "[2 ảnh, không kèm lời nhắn]" and last.get("mentioned") is True, TURNS)
check("mention: it carries the call's words in the note",
      "@bot em gửi phiếu dưới đây" in (last.get("ghi_chu_dau") or ""), last)
check("mention: it shows both photos",
      last.get("co_anh") and [x["url"][-6:] for x in last.get("more_images") or []] == ["p4.jpg"]
      and last.get("image_url", "").endswith("p5.jpg"), last)
check("mention: the reply tags the member who called", SENT and SENT[0][2] == "u7", SENT)


# ---- 3b. "@bot kiểm tra đơn", then "mã 985" with no tag while that call is answered: ONE answer to both ----
async def s3b():
    t = make("mention")
    HOLD["@bot kiểm tra đơn"] = asyncio.Event()
    task = spawn(t, msg("@bot kiểm tra đơn"))
    await settle()
    later = spawn(t, msg("mã 985"))
    await settle()
    HOLD["@bot kiểm tra đơn"].set()
    await asyncio.gather(task, later)
    return t
t = asyncio.run(s3b())
check("mention: an untagged follow-up during the call joins it: one answer", len(SENT) == 1, SENT)
last = TURNS[-1] if TURNS else ("", {})
check("mention: the answer is the follow-up's turn, with the call in the note",
      last[0] == "mã 985" and "@bot kiểm tra đơn" in (last[1].get("ghi_chu_dau") or "")
      and last[1].get("mentioned") is True, TURNS)


async def s3c():
    t = make("mention")
    await t.xu_ly(msg("@bot kiểm tra đơn"))
    await t.xu_ly(msg("cảm ơn em"))
    return t
t = asyncio.run(s3c())
check("mention: an untagged message after the answer went out is not a call (as before)",
      [x[0] for x in TURNS] == ["@bot kiểm tra đơn"] and len(SENT) == 1, TURNS)


# ---- 4. Photos from a member with no call being answered: only remembered, no turn (as before) ----
async def s4():
    t = make("mention")
    await t.xu_ly(photo(6))
    await asyncio.sleep(zp.PHOTO_FOLLOW_S + zp.PHOTO_GATHER_S + 0.1)
    return t
t = asyncio.run(s4())
check("mention: plain photos with nothing pending start no turn", TURNS == [] and t._photo_batch == {}, TURNS)
check("mention: they are still remembered for the next call", len(t.policy.kept) == 1)


# ---- 5. Another member writing meanwhile never makes the answer stale and is never merged into it ----
async def s5():
    t = make("mention")
    HOLD["@bot hỏi giá"] = asyncio.Event()
    a = spawn(t, msg("@bot hỏi giá"))
    await settle()
    b = spawn(t, msg("@bot còn hàng không", sender="u8"))
    await settle()
    await t.xu_ly(photo(7, sender="u8"))        # u8's photo while u8's call waits: joins u8's call, not u7's
    HOLD["@bot hỏi giá"].set()
    await a
    await b
    await asyncio.sleep(zp.PHOTO_FOLLOW_S + 0.2)
    return t
t = asyncio.run(s5())
who = [x[2] for x in SENT]
check("two members: each gets their own answer, in order", who[:1] == ["u7"] and set(who) == {"u7", "u8"}, SENT)
u7 = [x for x in TURNS if x[1].get("user_id") == "u7"]
check("two members: u7's turn has no note and no photo of u8",
      len(u7) == 1 and not u7[0][1].get("ghi_chu_dau") and not u7[0][1].get("co_anh"), u7)
u8 = [x for x in TURNS if x[1].get("user_id") == "u8"]
check("two members: u8's words and photo end in one answer to u8", who.count("u8") == 1
      and "@bot còn hàng không" in (u8[-1][1].get("ghi_chu_dau") or ""), TURNS)


# ---- 6. Two messages of one member queued behind another member's turn: the first is not even written ----
async def s6():
    t = make("mention")
    HOLD["@bot việc của Hoa"] = asyncio.Event()
    a = spawn(t, msg("@bot việc của Hoa", sender="u8"))
    await settle()
    b = spawn(t, msg("@bot cập nhật phiếu"))
    await settle()
    c = spawn(t, msg("@bot số 985"))
    await settle()
    HOLD["@bot việc của Hoa"].set()
    await asyncio.gather(a, b, c)
    return t
t = asyncio.run(s6())
u7 = [x for x in TURNS if x[1].get("user_id") == "u7"]
check("queued: the member's first message is not written, the second answers both",
      [x[0] for x in u7] == ["@bot số 985"] and "@bot cập nhật phiếu" in (u7[0][1].get("ghi_chu_dau") or ""), u7)
check("queued: one answer each", sorted(x[2] for x in SENT) == ["u7", "u8"], SENT)

# ---- 7. The stale check of a group turn counts the same member only ----
zc._SEQ.clear()
zc.group_turn_seq("c1", "g9", "u1")
m = {"chat_type": "group", "account_id": "c1", "chat_id": "g9", "user_id": "u1", "seq_cuoi": 1}
zc.group_turn_seq("c1", "g9", "u2")
check("group: another member's message does not make a turn stale", not cr._luot_cu(m))
zc.group_turn_seq("c1", "g9", "u1")
check("group: the same member's message does", cr._luot_cu(m))
check("group: a turn without a sender is never stale", not cr._luot_cu(dict(m, user_id="")))
check("private chats keep their own counter", not zc.co_tin_moi("c1", "g9", 0))

# ---- 8. Photos handed over by a dropped turn come first, without repeats, with the remembered ones ----
cr._ANH_CHO.clear()
cr._ANH_CHO[("bot1", "g1", "u7")] = [{"paths": [], "url": "https://x/p2.jpg", "msg": "m2", "ts": time.time()},
                                     {"paths": [], "url": "https://x/p3.jpg", "msg": "m3", "ts": time.time()}]
g = cr.gan_anh_cho("bot1", {"chat_id": "g1", "user_id": "u7", "_anh_cho_urls": [
    {"url": "https://x/p1.jpg", "msg": "m1"}, {"url": "https://x/p2.jpg", "msg": "m2"}]}, "@bot xem")
check("handed-over photos first, remembered after, no repeats",
      [x["url"][-6:] for x in g.get("_anh_cho_urls") or []] == ["p1.jpg", "p2.jpg", "p3.jpg"], g)
check("a turn that shows a photo reports it for the next turn",
      cr.turn_photo_links({"co_anh": True, "image_url": "https://x/a.jpg", "message_id": "m9",
                           "more_images": [{"url": "https://x/b.jpg", "msg": "m8"}]})
      == [{"url": "https://x/b.jpg", "msg": "m8"}, {"url": "https://x/a.jpg", "msg": "m9"}])

# ---- 9. Other channels (Telegram...): messages queued while a group's turn runs stay per member ----
import bot_gateway  # noqa: E402


class _GroupBot(bot_gateway.HangLuot):
    def __init__(self):
        self.command_fn, self.precheck_fn, self.giau_trang_thai = None, None, True
        self._current, self._cho, self._stop = {}, {}, False
        self.turns, self.gate = [], asyncio.Event()

    async def _send(self, client, chat, text, markup=None):
        pass

    async def _handle_turn(self, client, chat, text, meta=None):
        self.turns.append((text, (meta or {}).get("user_id")))
        await self.gate.wait()


def gmeta(user):
    return {"chat_type": "supergroup", "chat_id": "-100", "user_id": user}


async def s9():
    bot = _GroupBot()
    await bot._dispatch(None, "-100", "A hỏi giá", gmeta("a"))
    await settle(0.02)
    for text, user in (("B hỏi ship", "b"), ("A thêm: size M", "a"), ("C chào", "c"), ("B: về Hà Nội", "b")):
        await bot._dispatch(None, "-100", text, gmeta(user))
    bot.gate.set()
    for _ in range(20):
        await settle(0.02)
    return bot
bot = asyncio.run(s9())
check("queued group messages run one turn per member, in the order they came",
      bot.turns == [("A hỏi giá", "a"), ("B hỏi ship\nB: về Hà Nội", "b"), ("A thêm: size M", "a"), ("C chào", "c")],
      bot.turns)
check("nothing is left queued", bot._cho == {} and bot._queued_members == {}, (bot._cho, bot._queued_members))


async def s9b():
    bot = _GroupBot()
    await bot._dispatch(None, "u1", "chào", {"chat_type": "private", "user_id": "u1"})
    await settle(0.02)
    await bot._dispatch(None, "u1", "cho hỏi", {"chat_type": "private", "user_id": "u1"})
    await bot._dispatch(None, "u1", "giá bao nhiêu", {"chat_type": "private", "user_id": "u1"})
    bot.gate.set()
    for _ in range(10):
        await settle(0.02)
    return bot
bot = asyncio.run(s9b())
check("a private chat still merges what came meanwhile into one turn",
      [t for t, _ in bot.turns] == ["chào", "cho hỏi\ngiá bao nhiêu"], bot.turns)

print()
print("TẤT CẢ XANH" if not fails else "ĐỎ: " + ", ".join(fails))
sys.exit(1 if fails else 0)
