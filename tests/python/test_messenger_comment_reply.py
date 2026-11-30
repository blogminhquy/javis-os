"""Comment threads (2026-11-30): Reply under one comment, and the commenter's name when the webhook leaves it out.

    python tests/run.py messenger_comment_reply      (no network: Graph is faked)

The owner: every comment has a Reply button, and a comment thread is named after its customer (Pancake style).

  1. Facebook: a Reply on one comment goes under THAT comment; when Graph refuses it (an old comment, a reply Meta will
     not nest), the answer still goes out under the thread's top comment instead of failing.
  2. Instagram only answers under the top comment: the answer starts with the person's @username (a mention there),
     never twice, and never with a Facebook display name (it has spaces, it would not be a mention).
  3. A comment whose `from` the webhook left out gets its writer's name from Graph, once per person; the Page itself is
     never taken for a customer.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-cmt-reply-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import messenger_bot as mb  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


SENT = []
MODE = {"refuse_target": False}


async def fake_post_json(self, client, path, payload):
    SENT.append((path, payload))
    if MODE["refuse_target"] and path == "555_102/comments":
        return {"ok": False, "code": 100, "error": "cannot reply"}
    return {"ok": True, "id": "c_new"}


READS = []


async def fake_graph_read(self, client, path, params):
    READS.append((path, params))
    if path == "555_900":
        return {"from": {"id": "u-77", "name": "Thái Bá Xuân"}}, ""
    if path == "555_901":
        return {"from": {"id": "1234567890123", "name": "Shop"}}, ""
    return {}, "403: no permission"


mb.MessengerBot._post_json = fake_post_json
mb.MessengerBot._graph_read = fake_graph_read
bot = mb.MessengerBot("1234567890123 EAA" + "t" * 60 + " " + "c" * 32, "", None, giau_trang_thai=True)
bot.page_id = "1234567890123"
bot.token = "EAA" + "t" * 60


def run(coro):
    return asyncio.run(coro)


# 1. Facebook
ok, err = run(bot.send_text("cmt:555_100", "Dạ giá 210k ạ", reply_comment={"id": "555_102", "name": "Anh Tú"}))
check("Facebook: the answer goes under the comment Reply was pressed on",
      ok and SENT == [("555_102/comments", {"message": "Dạ giá 210k ạ"})], SENT)
SENT.clear()
MODE["refuse_target"] = True
ok, err = run(bot.send_text("cmt:555_100", "Dạ giá 210k ạ", reply_comment={"id": "555_102", "name": "Anh Tú"}))
check("refused there: it still goes out, under the thread's top comment",
      ok and [p for p, _ in SENT] == ["555_102/comments", "555_100/comments"], SENT)
MODE["refuse_target"] = False
SENT.clear()
run(bot.send_text("cmt:555_100", "Chào cả nhà", reply_comment={"id": "555_100", "name": "Chị Lan"}))
check("Reply on the top comment itself is the plain thread answer", [p for p, _ in SENT] == ["555_100/comments"], SENT)
SENT.clear()
run(bot.send_text("cmt:555_100", "Không chọn ai"))
check("no Reply: under the top comment, as before", [p for p, _ in SENT] == ["555_100/comments"], SENT)

# 2. Instagram
SENT.clear()
run(bot.send_text("igc:777", "Dạ còn hàng ạ", reply_comment={"id": "778", "name": "lan.shop"}))
check("Instagram: under the top comment, starting with the person's @username",
      SENT == [("777/replies", {"message": "@lan.shop Dạ còn hàng ạ"})], SENT)
SENT.clear()
run(bot.send_text("igc:777", "@lan.shop dạ có ạ", reply_comment={"id": "778", "name": "lan.shop"}))
check("never twice", SENT[0][1]["message"] == "@lan.shop dạ có ạ", SENT)
SENT.clear()
run(bot.send_text("igc:777", "Dạ có", reply_comment={"id": "778", "name": "Thái Bá Xuân"}))
check("a display name with spaces is not turned into a mention", SENT[0][1]["message"] == "Dạ có", SENT)

# 3. The writer's name
com = {"comment_id": "555_900", "from_id": "", "from_name": ""}
name = run(bot._comment_author(None, com))
check("a comment without `from` gets its writer's name from Graph", name == "Thái Bá Xuân" and com["from_id"] == "u-77",
      (name, com))
READS.clear()
name = run(bot._comment_author(None, {"comment_id": "555_999", "from_id": "u-77", "from_name": ""}))
check("once per person: the name is remembered", name == "Thái Bá Xuân" and not READS, READS)
check("the Page's own comment is never a customer's name", run(bot._comment_author(None, {"comment_id": "555_901"})) == "")
check("Graph refusing leaves the name empty (the thread keeps its post name)",
      run(bot._comment_author(None, {"comment_id": "555_404", "from_id": "u-9"})) == "")

print()
if _fails:
    print(f"FAIL - test_messenger_comment_reply: {len(_fails)} check(s) failed")
    sys.exit(1)
print("OK - test_messenger_comment_reply: all pass")
