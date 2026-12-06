"""A Page's bot sending ONE private message to a commenter (bot_private_reply, 2026-11-30).

    python tests/run.py bot_private_reply      (no network: Graph is faked)

Guarded, in order of what would hurt most if it broke:

  1. A `[PRIVATE_REPLY: ...]` marker never reaches the public comment, kept or not, well formed or not.
  2. The private message is sent only when the Page turned the feature on: without `private_reply_allowed` on the turn,
     the bot's marker is dropped and nothing goes to Meta.
  3. It goes to Meta as a Private Reply (`recipient.comment_id`), BEFORE the public answer (which may say "check your
     messages"), and is recorded in the inbox: in the private chat it opens (still answered by the bot) and as a mark
     on the comment.
  4. Meta's 10900, or -1 with "already replied" (this comment already had its private message), is skipped quietly,
     nothing recorded. Any other failure rings the owner once; the public answer still goes out.
  5. The model is told about the marker only when it is allowed; otherwise it is told it cannot message privately.
  6. The Page card's toggle stores the setting, off by default.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-bot-priv-")
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import bot_private_reply as bpr  # noqa: E402
import channel_accounts  # noqa: E402
import conversations  # noqa: E402
import messenger_bot as mb  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


# ============================================================
# 1. pick: the marker leaves the public answer
# ============================================================
clean, msg = bpr.pick("Dạ em gửi anh rồi, anh kiểm tra tin nhắn nha.\n[PRIVATE_REPLY: Link đăng ký: https://x.y/z]")
check("the marker is taken out of the answer", clean == "Dạ em gửi anh rồi, anh kiểm tra tin nhắn nha.", clean)
check("and its message is kept", msg == "Link đăng ký: https://x.y/z", msg)

clean, msg = bpr.pick("Hi\n[private reply: first]\n[PRIVATE_REPLY: second]")
check("only the first private message is kept", msg == "first", msg)
check("every marker leaves the answer", clean == "Hi", clean)

clean, msg = bpr.pick("Ok\n[PRIVATE_REPLY: see [the guide] at https://a.b]")
check("a message may hold brackets", msg == "see [the guide] at https://a.b", msg)
check("none of it stays public", clean == "Ok", clean)

clean, msg = bpr.pick("Ok [PRIVATE_REPLY: never closed")
check("a malformed marker never reaches the public", "PRIVATE" not in clean.upper(), clean)

clean, msg = bpr.pick("Ok\n[PRIVATE_REPLY:   ]")
check("an empty marker sends nothing", msg is None and clean == "Ok", (clean, msg))

clean, msg = bpr.pick("Nothing private here [not a marker]")
check("text without a marker is untouched", clean == "Nothing private here [not a marker]" and msg is None,
      (clean, msg))

check("an overlong message is cut to Messenger's limit", len(bpr.pick("[PRIVATE_REPLY: " + "a" * 5000 + "]")[1])
      == bpr.MAX_LEN)

# ============================================================
# 5. What the model is told
# ============================================================
off = mb.comment_note("Post", False, private_reply=False)
on = mb.comment_note("Post", False, private_reply=True)
check("without the feature the model is told it cannot message privately",
      "PRIVATE_REPLY" not in off and "cannot send them a private message" in off, off)
check("with it the model learns the marker", "[PRIVATE_REPLY:" in on and "Messenger" in on, on)
check("on Instagram it names Instagram direct messages",
      "Instagram direct messages" in mb.comment_note("", True, private_reply=True))

# ============================================================
# 6. The setting, off by default
# ============================================================
PAGE = "1234567890123"
TOKEN = "EAA" + "t" * 60
SECRET = "c" * 32
aid, err = channel_accounts.create_account({"channel": "messenger", "token": f"{PAGE} {TOKEN} {SECRET}",
                                            "external_id": PAGE, "label": "Shop", "meta": {"bot_name": "Shop"}})
check("a Messenger account to work with", bool(aid), err)
check("off by default", mb.private_reply_on(aid) is False)

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402

cl = TestClient(main.app)
r = cl.post("/messenger/private-reply", json={"account_id": aid, "on": True})
check("the toggle turns it on", r.status_code == 200 and r.json().get("account", {}).get("private_reply") is True
      and mb.private_reply_on(aid), r.text[:300])
r = cl.post("/messenger/private-reply", json={"account_id": aid, "on": False})
check("and off again", r.status_code == 200 and not mb.private_reply_on(aid), r.text[:300])
r = cl.post("/messenger/private-reply", json={"account_id": "acc_missing", "on": True})
check("an unknown account is refused", r.status_code == 404, r.status_code)
channel_accounts.update_account(aid, {"meta": {"private_reply": "on"}})

# ============================================================
# 2-4. One turn on a comment thread
# ============================================================
SENT = []
MODE = {"private": "ok"}


async def fake_post_json(self, client, path, payload):
    SENT.append((path, payload))
    if path.endswith("/messages") and "comment_id" in (payload.get("recipient") or {}):
        if MODE["private"] == "used":
            return {"ok": False, "code": 10900, "error": "already sent"}
        if MODE["private"] == "used_ig":
            return {"ok": False, "code": -1, "error": "Tin nhắn này đã phản hồi rồi."}
        if MODE["private"] == "down":
            return {"ok": False, "code": 100, "error": "(#100) Temporary failure"}
        return {"ok": True, "recipient_id": "PSID-9", "message_id": "m_bot_priv"}
    return {"ok": True, "id": "c_pub"}


mb.MessengerBot._post_json = fake_post_json

CHAT = "cmt:555_200"
conversations.ghi_su_kien({"channel": "messenger", "account_id": aid, "account_name": "Shop",
                           "external_chat_id": CHAT, "chat_type": "private", "chat_title": "Bình luận: Javis",
                           "sender_type": "customer", "sender_id": "888", "sender_name": "Anh Nam",
                           "text": "Javis", "external_message_id": "555_200"})

REPLY = {"value": {}}


async def answer(text, meta, progress):
    return dict(REPLY["value"])


bot = mb.MessengerBot(f"{PAGE} {TOKEN} {SECRET}", "", answer, giau_trang_thai=True)
bot.account_id = aid


def turn(meta_extra=None):
    meta = {"comment": True, "comment_id": "555_200", "user_name": "Anh Nam"}
    meta.update(meta_extra or {})
    SENT.clear()
    asyncio.run(bot._handle_turn(None, CHAT, "Javis", meta))
    return list(SENT)


def private_calls(sent):
    return [p for p in sent if p[0] == f"{PAGE}/messages" and "comment_id" in (p[1].get("recipient") or {})]


REPLY["value"] = {"text": "Dạ anh kiểm tra tin nhắn nha", "private_reply": "Link đăng ký ở đây ạ"}
sent = turn()
check("not allowed on this turn: no private message", not private_calls(sent), sent)
check("the public answer still goes out", any(p[0] != f"{PAGE}/messages" for p in sent), sent)

sent = turn({"private_reply_allowed": True})
pc = private_calls(sent)
check("allowed: one Private Reply to that comment",
      len(pc) == 1 and pc[0][1]["recipient"] == {"comment_id": "555_200"}
      and pc[0][1]["message"] == {"text": "Link đăng ký ở đây ạ"}, sent)
check("sent BEFORE the public answer, so a 'check your messages' is already true",
      len(sent) >= 2 and sent[0] in pc, sent)

dm = conversations.conversation_id_of("messenger", aid, "PSID-9")
check("the private chat it opens is in the inbox", bool(dm), dm)
dm_msgs = conversations.tin_nhan(dm) if dm else []
check("with the bot's message in it", any(m.get("sender_type") == "ai" and m.get("text") == "Link đăng ký ở đây ạ"
                                         for m in dm_msgs), dm_msgs)
cmt = conversations.tin_theo_id("messenger", aid, CHAT, "555_200")
check("the comment is marked with that chat", (cmt.get("metadata") or {}).get("private_sent") is True
      and (cmt.get("metadata") or {}).get("private_dm") == dm, cmt.get("metadata"))
dm_conv = conversations.chi_tiet(dm) if dm else {}
check("the private chat stays with the bot", (dm_conv or {}).get("mode") != "human", (dm_conv or {}).get("mode"))

REPLY["value"] = {"text": "", "im_lang": True, "private_reply": "Chỉ nhắn riêng"}
sent = turn({"private_reply_allowed": True})
check("a silent public turn can still message privately",
      len(private_calls(sent)) == 1 and len(sent) == 1, sent)

MODE["private"] = "used"
before = len(conversations.tin_nhan(dm))
REPLY["value"] = {"text": "Dạ", "private_reply": "Lần hai"}
sent = turn({"private_reply_allowed": True})
check("10900: tried once, nothing recorded", len(private_calls(sent)) == 1
      and len(conversations.tin_nhan(dm)) == before, sent)

r = asyncio.run(bot._send_private_reply("PSID-9", {"comment_id": "555_200"}, "x"))
check("an ordinary Messenger chat never sends one", r.get("ok") is False and r.get("error") == "not_comment", r)

# ============================================================
# 5. A failed private message reaches the owner (2026-12-06)
# ============================================================
TOLD = []


async def fake_notify(owner_chat, text, **kw):
    TOLD.append((text, kw))
    return True, ""


mb.NOTIFY_OWNER = fake_notify


async def turn_and_settle(meta_extra):
    meta = {"comment": True, "comment_id": "555_200", "user_name": "Anh Nam"}
    meta.update(meta_extra or {})
    SENT.clear()
    await bot._handle_turn(None, CHAT, "Javis", meta)
    await asyncio.sleep(0)
    return list(SENT)


MODE["private"] = "down"
TOLD.clear()
REPLY["value"] = {"text": "Dạ anh kiểm tra tin nhắn nha", "private_reply": "Link"}
sent = asyncio.run(turn_and_settle({"private_reply_allowed": True}))
check("a failure: the public answer still goes out", any(p not in private_calls(sent) for p in sent), sent)
check("and the owner is told once, with the person and Meta's words",
      len(TOLD) == 1 and "Anh Nam" in TOLD[0][0] and "Temporary failure" in TOLD[0][0]
      and TOLD[0][1].get("kind") == "system", TOLD)

for mode, why in (("used", "10900"), ("used_ig", "-1 'already replied' (Instagram)")):
    MODE["private"] = mode
    TOLD.clear()
    asyncio.run(turn_and_settle({"private_reply_allowed": True}))
    check(f"{why}: the comment already has its private message, owner not rung", not TOLD, TOLD)
check("already-sent is read from the code or Meta's words",
      mb.private_reply_already_sent({"code": 10900}) and mb.private_reply_already_sent({"code": -1, "error": "already replied"})
      and not mb.private_reply_already_sent({"code": 100, "error": "x"}))
mb.NOTIFY_OWNER = None
MODE["private"] = "ok"

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nall ok")
