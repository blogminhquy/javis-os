"""A Messenger burst with a photo, a voice message or a video becomes ONE reply (issue #2101).

    python tests/run.py messenger_quiet_wait      (no network: Graph, downloads and speech-to-text are faked)

Customers on Messenger often send one thought as several messages. Every customer bot already waits for a private chat
to go quiet (issue #1873, `bot_gateway.HangLuot`), but the clock only saw messages that were ready: a photo still
downloading, or a voice message still being heard, missed the turn of the words typed right after it and got a second
reply. A video's link lived only in its own message's meta, so the gathered turn lost it. Personal Zalo carries every
one of these along (`zalo_personal_channel.gop_tin`). Guarded:

  1. a photo that downloads slower than the quiet wait, then words: one turn, the photo first, the words after;
  2. a voice message heard slower than the quiet wait, then words: one turn with what was said;
  3. a video, then words: one turn that still carries the clip for the bot to watch;
  4. the turn runs with the meta of the message sent last; a message that never arrives does not hold the chat;
  5. the gateway helpers: the clip survives a merge, `arriving` counts and clears.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-msg-quiet-")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import httpx  # noqa: E402

import bot_gateway  # noqa: E402
import messenger_bot  # noqa: E402

_fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    if not ok:
        _fails.append(name)


PAGE = "1234567890123"
TOKEN = "EAA" + "t" * 60
WAIT = 0.3
DL = tempfile.mkdtemp(prefix="javis-msg-dl-")


def ev(mid, sender="801", text="", att=None):
    msg = {"mid": mid}
    if text:
        msg["text"] = text
    if att:
        msg["attachments"] = [att]
    return {"sender": {"id": sender}, "recipient": {"id": PAGE}, "timestamp": 1, "message": msg}


def make_bot(seen, slow=0.0):
    async def answer(text, meta, progress):
        seen.append((text, dict(meta)))
        return {"text": "ok"}

    async def stt(data, name):
        await asyncio.sleep(slow)
        return {"ok": True, "text": "ship tới Đà Nẵng bao lâu"}

    bot = messenger_bot.MessengerBot({"page_id": PAGE, "access_token": TOKEN, "app_secret": ""}, "", answer,
                                     giau_trang_thai=True, download_dir=DL, stt_fn=stt)
    bot.account_id = "acc1"
    bot.quiet_wait_fn = lambda chat, meta: WAIT
    bot._client = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={})))

    async def fake_post(client, path, payload):
        return {"ok": True}

    async def fake_name(client, psid, instagram=False):
        return "Cát Bụi"

    async def fake_download(client, url):
        await asyncio.sleep(slow)
        if "broken" in url:
            raise RuntimeError("gone")
        return b"\xff\xd8\xff\xe0data", ("audio/mp4" if "voice" in url else "image/jpeg")
    bot._post_json = fake_post
    bot._name_of = fake_name
    bot._download = fake_download
    return bot


async def burst(events, slow, gap=0.05, settle=0.7):
    """Hand the events to the bot the way `handle_webhook` does (one task each), `gap` seconds apart."""
    seen = []
    bot = make_bot(seen, slow)
    tasks = []
    for e in events:
        tasks.append(asyncio.create_task(bot._safe_event(e)))
        await asyncio.sleep(gap)
    await asyncio.gather(*tasks)
    await asyncio.sleep(settle)
    for t in list(bot._current.values()):
        await t
    left = dict(getattr(bot, "_arriving", {}))
    await bot._client.aclose()
    return seen, left


# The second message can finish the inbox deduplication check first.
async def reordered_lookup():
    import threading
    seen, release = [], threading.Event()
    bot = make_bot(seen)

    def lookup(chat, mid):
        if mid == "first":
            release.wait(2)
        else:
            release.set()
        return False

    bot._stored = lookup
    await asyncio.gather(bot._safe_event(ev("first", text="first")), bot._safe_event(ev("last", text="last")))
    for task in list(bot._current.values()):
        await task
    check("lookup completion cannot reorder the answer", len(seen) == 1 and seen[0][0] == "first\nlast"
          and seen[0][1]["message_id"] == "last", seen)


asyncio.run(reordered_lookup())

# ---- 1. a slow photo, then words ----------------------------------------------------------------------
PHOTO = {"type": "image", "payload": {"url": "https://scontent.example/p1.jpg"}}
seen, left = asyncio.run(burst([ev("m1", att=PHOTO), ev("m2", text="xem giúp em cái này")], slow=0.8))
check("a photo slower than the quiet wait and the words after it make ONE turn", len(seen) == 1, seen)
t = seen[0][0] if seen else ""
check("...the photo is in it, before the words, as the customer sent them",
      ("downloaded to" in t or "đã tải về" in t) and t.rstrip().endswith("xem giúp em cái này"), t)
check("...and the turn runs with the meta of the message sent last", seen and seen[0][1].get("message_id") == "m2",
      seen and seen[0][1].get("message_id"))
check("nothing is left counted as arriving", left == {}, left)

# ---- 2. a slow voice message, then words ---------------------------------------------------------------
VOICE = {"type": "audio", "payload": {"url": "https://cdn.example/voice1.mp4"}}
seen, _ = asyncio.run(burst([ev("v1", att=VOICE), ev("v2", text="nhanh giúp em nhé")], slow=0.8))
check("a voice message heard slower than the quiet wait joins the words after it",
      len(seen) == 1 and "ship tới Đà Nẵng" in seen[0][0] and "nhanh giúp em" in seen[0][0], seen)

# ---- 3. a video, then words ----------------------------------------------------------------------------
CLIP = "https://video.example/c1.mp4"
seen, _ = asyncio.run(burst([ev("c1", att={"type": "video", "payload": {"url": CLIP}}),
                             ev("c2", text="máy kêu thế này là sao")], slow=0.0, gap=0.1))
check("a video then words make one turn", len(seen) == 1, seen)
check("...that still carries the clip for the bot to watch", seen and seen[0][1].get("video_url") == CLIP,
      seen and seen[0][1])

# ---- 4. a message that fails to arrive does not hold the chat ------------------------------------------
BROKEN = {"type": "image", "payload": {"url": "https://scontent.example/broken.jpg"}}
seen, left = asyncio.run(burst([ev("b1", text="chào shop"), ev("b2", att=BROKEN)], slow=0.1))
check("a photo whose download fails still lets the turn run, once", len(seen) == 1 and "chào shop" in seen[0][0], seen)
check("...and clears its arriving mark", left == {}, left)

# ---- 5. gateway helpers --------------------------------------------------------------------------------
m = bot_gateway.merge_meta({"video_url": CLIP, "message_id": "1"}, {"message_id": "2"})
check("merging metas keeps an earlier message's clip", m.get("video_url") == CLIP and m["message_id"] == "2", m)
m = bot_gateway.merge_meta({"video_path": "/a.mp4"}, {"video_path": "/b.mp4"})
check("...and the newest clip wins", m.get("video_path") == "/b.mp4", m)
gw = bot_gateway.HangLuot()
with gw.arriving("u1"):
    with gw.arriving("u1"):
        inner = dict(gw._arriving)
    mid_count = dict(gw._arriving)
check("arriving counts each message of a chat and clears when all are dispatched",
      inner == {"u1": 2} and mid_count == {"u1": 1} and gw._arriving == {}, (inner, mid_count, gw._arriving))
check("sent_earlier compares only when both messages say when they arrived",
      bot_gateway.sent_earlier({"received_at": 1}, {"received_at": 2})
      and not bot_gateway.sent_earlier({}, {"received_at": 2})
      and not bot_gateway.sent_earlier({"received_at": 3}, {"received_at": 2}))

check("no em dash in this file", chr(0x2014) not in open(__file__, encoding="utf-8").read())

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nPASS")
