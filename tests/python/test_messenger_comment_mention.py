"""A bot's public answer under a Facebook comment names the commenter (issue #1968).

    python tests/run.py messenger_comment_mention      (no network: Graph is faked)

Issue #1968: the answer was posted as plain {"message": text} to {comment_id}/comments, so the commenter got no name tag.
Meta tags a Page's commenter with @[PSID] in the message, but only for an app with the Page Mentioning feature. So:
  - a Facebook comment answer starts with @[PSID] (Instagram and private chats keep their own rules);
  - Meta refusing the tagged reply: the answer still goes out, plain, and the Page stops tagging;
  - Meta posting it with the tag left as raw text: the reply is edited back to plain text, and the Page stops tagging;
  - only the first piece of a long answer is tagged, and a text that already starts with a tag is not tagged twice.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-msg-mention-"))

import messenger_bot  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(extra)[:400]}]" if not cond and extra else ""))
    if not cond:
        fails.append(name)


async def _answer(text, meta, progress):
    return ""


def make(post_result=None, read_result=None):
    bot = messenger_bot.MessengerBot({"page_id": "555", "access_token": "EAAtest", "app_secret": "s"}, "", _answer,
                                     giau_trang_thai=True)
    calls = []

    async def post(client, path, payload):
        calls.append((path, dict(payload)))
        return post_result(path, payload) if post_result else {"ok": True, "id": "555_900"}

    async def read(client, path, params):
        calls.append(("GET " + path, params.get("fields")))
        return (read_result or ({"message": "Chị Lan Dạ ạ", "message_tags": [{"id": "777"}]}, ""))
    bot._post_json = post
    bot._graph_read = read
    return bot, calls


def run(coro):
    return asyncio.run(coro)


C = "cmt:555_100"

# 1. Who gets named.
check("a Facebook comment answer names the commenter's PSID", messenger_bot.MessengerBot._commenter(
    C, {"user_id": "777"}) == "777")
check("Instagram keeps its own rule (no @[id])", messenger_bot.MessengerBot._commenter(
    "igc:178", {"user_id": "777"}) == "")
check("a private chat needs no tag", messenger_bot.MessengerBot._commenter("777", {"user_id": "777"}) == "")
check("a missing or odd id names nobody", messenger_bot.MessengerBot._commenter(C, {"user_id": C}) == ""
      and messenger_bot.MessengerBot._commenter(C, {}) == "")

# 2. Rendered by Meta: one tagged reply, checked once, kept.
bot, calls = make()
run(bot._send(None, C, "Dạ 150k ạ", mention="777"))
check("the reply starts with @[PSID]", calls[0] == ("555_100/comments", {"message": "@[777] Dạ 150k ạ"}), calls)
check("Meta rendered the tag: nothing is edited, the Page keeps tagging",
      len(calls) == 2 and calls[1][0] == "GET 555_900" and bot.mention_ok, calls)

# 3. Refused by Meta: the answer goes out plain, and the Page stops tagging.
bot, calls = make(post_result=lambda path, p: ({"ok": False, "code": 100, "error": "Invalid parameter"}
                                               if str(p.get("message", "")).startswith("@[") else {"ok": True, "id": "x"}))
run(bot._send(None, C, "Dạ còn hàng ạ", mention="777"))
check("refused tag: the plain answer still goes out",
      [c for c in calls if c[0] == "555_100/comments"] == [("555_100/comments", {"message": "@[777] Dạ còn hàng ạ"}),
                                                          ("555_100/comments", {"message": "Dạ còn hàng ạ"})], calls)
check("refused tag: the Page stops tagging", bot.mention_ok is False)
calls.clear()
run(bot._send(None, C, "Dạ ship 2 ngày ạ", mention="777"))
check("the next answer is plain from the start", calls == [("555_100/comments", {"message": "Dạ ship 2 ngày ạ"})], calls)

# 4. Posted with the tag left as raw text (no Page Mentioning): edited back, and the Page stops tagging.
bot, calls = make(read_result=({"message": "@[777] Dạ 150k ạ"}, ""))
run(bot._send(None, C, "Dạ 150k ạ", mention="777"))
check("raw tag: the reply is edited back to the plain text",
      calls[-1] == ("555_900", {"message": "Dạ 150k ạ"}), calls)
check("raw tag: the Page stops tagging", bot.mention_ok is False)

# 5. A network failure is not a refusal: no plain duplicate, the Page keeps tagging.
bot, calls = make(post_result=lambda path, p: {"ok": False, "error": "ConnectError", "net_error": True})
run(bot._send(None, C, "Dạ ạ", mention="777"))
check("a network failure sends nothing twice and keeps tagging", len(calls) == 1 and bot.mention_ok, calls)

# 6. Only the first piece is tagged; a text already starting with a tag is not tagged twice.
bot, calls = make()
long_text = ("Dạ " + "x" * (messenger_bot.MAX_COMMENT - 10) + " " + "y" * 50)
run(bot._send(None, C, long_text, mention="777"))
posts = [c for c in calls if c[0] == "555_100/comments"]
check("a long answer: only its first piece names the commenter",
      len(posts) >= 2 and posts[0][1]["message"].startswith("@[777] ")
      and not any(p[1]["message"].startswith("@[") for p in posts[1:]), [p[1]["message"][:20] for p in posts])
bot, calls = make()
run(bot._send(None, C, "@[777] Dạ ạ", mention="777"))
check("an answer that already tags is not tagged twice", calls[0][1]["message"] == "@[777] Dạ ạ", calls)
bot, calls = make()
run(bot._send(None, "igc:178", "Dạ ạ", mention="777"))
check("Instagram replies are never given @[id]", calls[0] == ("178/replies", {"message": "Dạ ạ"}), calls)

if fails:
    print(f"\nFAIL - test_messenger_comment_mention: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_messenger_comment_mention: all pass")
