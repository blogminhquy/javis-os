"""A message the bot stays silent on still lands in the inbox (issues #2237 and #2515, 2026-12-17).

    python tests/run.py bot_silent_inbox      (no network)

Default behaviour, no new setting: the bot does not answer, staff read and answer by hand from the inbox.
What this file guards:

  1. PRECHECK. AI switched off in the chat (`blocked`), group talk that does not call the bot, a person the bot does
     not answer, outside active hours: silent, no model, but filed in the inbox under the chat or GROUP (title kept).
     A group the owner never let in is NOT filed (it waits on the Chatbot page; anyone can drop a bot into a group).
  2. NO BELL. Filing rings nothing; a group never counts as "needs you" just because people talk in it.
  3. BOUNDED. A group keeps its last GIU_TIN_NHOM messages, as before.
  4. FILES. A photo from a group is filed in that group's conversation, and saved in that chat's own folder.
  5. COMMANDS. In a chat where the AI is off, /start, /id and the rest get no answer either; they are filed.
  6. AUTO MODE. Group talk the bot weighs and leaves alone is filed too, without a model turn.
  7. BOT OFF. A channel that can (a transport with FILES_WHILE_OFF) keeps filing a switched-off bot's messages, no AI;
     Telegram never does (one reader per token).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-silent-inbox-")
os.environ["JAVIS_STATE_DIR"] = _STATE
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import bot_paths  # noqa: E402
import chatbot_runtime  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402

_fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them) + "]") if them and not cond else ""))
    if not cond:
        _fails.append(name)


if _STATE not in str(chatbot_store.STORE_PATH):
    print(f"FAIL store is not in the temp folder: {chatbot_store.STORE_PATH}. STOP.")
    sys.exit(1)

BELLS = []


async def _engine_cam(*a, **k):
    raise AssertionError("the model must not run for a message the bot stays silent on")


chatbot_runtime.wire(answer=_engine_cam, brain_root=lambda b: _STATE, read_agent=lambda br, slug: ({}, ""),
                     notify=lambda text, channel="": BELLS.append(text))


def rows(cfg, meta, chat):
    aid, kenh = chatbot_runtime._tai_khoan_cua(cfg, meta)
    return conversations.tin_gan_day(kenh, aid, chat, limit=50)


def conv_of(cfg, meta, chat):
    got = conversations.danh_sach(limit=200)
    for c in (got.get("items") or got.get("conversations") or []) if isinstance(got, dict) else got:
        if c.get("external_chat_id") == chat:
            return c
    return {}


bid, loi = chatbot_store.create_bot({"name": "Bot ke toan", "agent_slug": "tro-ly", "brain": "b"})
assert not loi, loi
ok, err = chatbot_store.update_bot(bid, {"groups": "-1001,-1002", "reply_when": "mention", "blocked": "-1001"})
assert ok, err
cfg = chatbot_store.get_bot(bid)
chan = chatbot_runtime._make_precheck_fn(bid)

# ============================================================
# 1. Precheck: silent, filed with the group
# ============================================================
g1 = {"platform": "telegram", "chat_type": "group", "chat_id": "-1001", "chat_title": "Ke toan cua hang 1",
      "user_id": "u1", "user_name": "Lan"}
r = chan("Chi oi hoa don thang 12 em gui roi nha", dict(g1, message_id=11))
check("AI off in this group: silent ({} = blocked, nothing sent)", r == {}, r)
t = rows(cfg, g1, "-1001")
check("... and the group talk is in the inbox", any("hoa don thang 12" in (x.get("text") or "") for x in t), t)
c1 = conv_of(cfg, g1, "-1001")
check("... in a GROUP conversation named after the group",
      c1.get("chat_type") == "group" and c1.get("title") == "Ke toan cua hang 1", c1)
check("... with the sender's name on the message", any(x.get("sender_name") == "Lan" for x in t), t)
chan("Chi oi hoa don thang 12 em gui roi nha", dict(g1, message_id=11))
check("the same message seen twice is filed once", len(rows(cfg, g1, "-1001")) == len(t))

g2 = {"platform": "telegram", "chat_type": "group", "chat_id": "-1002", "chat_title": "Cua hang 2",
      "user_id": "u2", "user_name": "Minh"}
r = chan("mai ai mo cua", dict(g2, message_id=21))
check("allowed group, nobody calls the bot: silent", r == {}, r)
check("... and filed under its group (code khong_goi_ten)",
      chatbot_runtime._ly_do_im(cfg, g2) == "khong_goi_ten"
      and any("mo cua" in (x.get("text") or "") for x in rows(cfg, g2, "-1002")))

la = {"platform": "telegram", "chat_type": "group", "chat_id": "-1009", "chat_title": "Nhom la", "user_id": "u9"}
chan("spam spam", dict(la, message_id=91))
check("a group the owner never let in is NOT filed (it waits on the Chatbot page)", not rows(cfg, la, "-1009"))

ok, err = chatbot_store.update_bot(bid, {"audience": "chon", "people": "p-ok"})
assert ok, err
cfg = chatbot_store.get_bot(bid)
nguoi = {"platform": "telegram", "chat_type": "private", "chat_id": "p-la", "user_id": "p-la", "user_name": "Khach la"}
r = chan("shop con hang khong", dict(nguoi, message_id=31))
check("bot answers chosen people only, a stranger writes: silent", r == {}, r)
check("... the stranger's message is in the inbox as a normal chat",
      any("con hang" in (x.get("text") or "") for x in rows(cfg, nguoi, "p-la")))
check("... and the stranger still waits on the approval list",
      "p-la" in chatbot_runtime._NHOM_CHO.get(bid, {}), chatbot_runtime._NHOM_CHO.get(bid))
check("every code the precheck files is a real silence code",
      set(chatbot_runtime.FILED_SILENCES) == {"chat_tat", "ngoai_gio_truc", "nguoi_chua_chon", "khong_goi_ten",
                                          "tag_bo_qua"}
      and "nhom_chua_bat" not in chatbot_runtime.FILED_SILENCES)

# ============================================================
# 2. No bell, groups never "need you" by chatter
# ============================================================
check("filing silent messages rang no bell", BELLS == [], BELLS)
c2 = conv_of(cfg, g2, "-1002")
check("a group with unanswered chatter is not 'needs you'",
      c2 and not conversations.khach_dang_cho(c2) and not conversations.can_tra_loi(c2), c2)

# ============================================================
# 3. Bounded
# ============================================================
check("a group still keeps a bounded number of messages", 100 <= conversations.GIU_TIN_NHOM <= 5000,
      conversations.GIU_TIN_NHOM)

# ============================================================
# 4. Files: filed in the group, saved in the chat's own folder
# ============================================================
d1 = chatbot_runtime._inbox_dir(cfg)("-1001")
d2 = chatbot_runtime._inbox_dir(cfg)("-1002")
check("two groups save their files in two folders", d1 != d2, (d1, d2))
check("... each under inbox/khach, named after the chat",
      Path(d1).parent == Path(_STATE) / "inbox" / "khach" and Path(d1).name == "-1001", d1)
for bad, want in (("../../etc", "_.._etc"), ("a/b", "a_b"), ("", "chat"), ("..", "chat"), (".", "chat")):
    got = bot_paths.chat_folder(bad)
    check(f"chat folder of {bad!r} stays one safe name", got == want and "/" not in got and got not in (".", ".."),
          got)
anh = f"[Người dùng gửi ảnh qua Telegram, gateway đã tải về: {d1}/photo_12.jpg]\nhoa don"
chan(anh, dict(g1, message_id=12))
t = rows(cfg, g1, "-1001")
check("a photo from the group is filed in that group's conversation as a photo",
      any(x.get("message_type") == "image" and "photo_12.jpg" in (x.get("text") or "") for x in t), t)

# ============================================================
# 5. Commands in a chat where the AI is off
# ============================================================
cmd = chatbot_runtime._make_command_fn(cfg)
r = asyncio.run(cmd("id", "", "-1001", dict(g1, message_id=13)))
check("/id in a group with the AI off gets an empty reply (a customer bot sends nothing)",
      r == {"reply": ""}, r)
r = asyncio.run(cmd("start", "", "-1001", dict(g1, message_id=14)))
check("/start there too", r == {"reply": ""}, r)
check("... and both commands are filed", sum(1 for x in rows(cfg, g1, "-1001")
                                             if (x.get("text") or "").startswith("/")) == 2)
r = asyncio.run(cmd("id", "", "-1002", dict(g2, message_id=22)))
check("/id in a group where the AI is on still answers", "-1002" in str((r or {}).get("reply") or ""), r)

# ============================================================
# 6. Auto mode: group talk the bot leaves alone is filed, no model turn
# ============================================================
ok, err = chatbot_store.update_bot(bid, {"reply_when": "auto", "audience": "nhom", "blocked": ""})
assert ok, err
cfg = chatbot_store.get_bot(bid)
ans = chatbot_runtime._make_answer_fn(bid)
r = asyncio.run(ans("ca nha ngu ngon", dict(g2, message_id=23), None))
check("auto mode, chatter: silent turn", isinstance(r, dict) and r.get("im_lang") and not r.get("text"), r)
check("... and filed in the inbox", any("ngu ngon" in (x.get("text") or "") for x in rows(cfg, g2, "-1002")))

# ============================================================
# 7. A switched-off bot keeps filing on a channel that can
# ============================================================
check("Telegram never files while off (one reader per token)", not chatbot_runtime.files_while_off("telegram"))


class FeedBot:
    FILES_WHILE_OFF = True
    made = []

    def __init__(self, token, chat_id, answer_fn, command_fn=None, **kw):
        self.token, self.answer_fn, self.command_fn, self.kw = token, answer_fn, command_fn, kw
        self.started = self.stopped = False
        FeedBot.made.append(self)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


_lop = chatbot_runtime._lop_kenh
_tokens = chatbot_store.tokens
chatbot_runtime._lop_kenh = lambda k: FeedBot if k == "feed" else _lop(k)
chatbot_store.tokens = lambda b: [({"id": "acc-feed", "channel": "feed"}, "tok")] if b == bid else _tokens(b)
try:
    chatbot_runtime._RUNNING[bid] = {"pollers": {}}
    check("a running bot files nothing (its own pollers answer)", chatbot_runtime.start_filing(bid) == 0)
    chatbot_runtime._RUNNING.pop(bid, None)
    n = chatbot_runtime.start_filing(bid)
    tb = FeedBot.made[-1] if FeedBot.made else None
    check("a switched-off bot keeps one filing reader per account", n == 1 and tb and tb.started, n)
    check("... with no command handler and the customer-bot quiet mode",
          tb.command_fn is None and tb.kw.get("giau_trang_thai") is True and getattr(tb, "filing_only", False))
    check("... and the bot card says it still files", chatbot_runtime.status(bid).get("filing") == 1,
          chatbot_runtime.status(bid))
    kh = {"platform": "feed", "chat_type": "private", "chat_id": "dm-1", "user_id": "dm-1", "user_name": "Khach IG",
          "message_id": "z1"}
    r = tb.kw["precheck_fn"]("chao shop", dict(kh))
    check("a DM while the bot is off: blocked before any turn", r == {}, r)
    fk = chatbot_runtime._tai_khoan_cua(chatbot_store.get_bot(bid), dict(kh, account_id="acc-feed"))
    t = conversations.tin_gan_day(fk[1], fk[0], "dm-1")
    check("... and filed in the inbox under the account", any("chao shop" in (x.get("text") or "") for x in t), t)
    r = asyncio.run(tb.answer_fn("/start", dict(kh, message_id="z2"), None))
    check("a turn that still reaches it (a command) is silent and filed",
          r.get("im_lang") and not r.get("text")
          and any("/start" in (x.get("text") or "") for x in conversations.tin_gan_day(fk[1], fk[0], "dm-1")), r)
    check("still no bell", BELLS == [], BELLS)
    chatbot_runtime.stop_bot(bid)
    check("stopping the bot (delete, account removed) stops the filing too",
          tb.stopped and bid not in chatbot_runtime._FILING)
    chatbot_runtime.sync_all()
    check("server start (sync_all) files again for the switched-off bot", bid in chatbot_runtime._FILING)
    chatbot_runtime.stop_all()
    check("stop_all stops filing", not chatbot_runtime._FILING)
finally:
    chatbot_runtime._lop_kenh = _lop
    chatbot_store.tokens = _tokens

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    sys.exit(1)
print("ALL PASS")
