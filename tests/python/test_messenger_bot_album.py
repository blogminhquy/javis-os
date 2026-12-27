"""Photos of a bot's answer reach a Page's private chat as one album.

    python tests/run.py messenger_bot_album      (no network: Graph is faked)

Guarded:
  1. Photos that follow each other go out in ONE message (uploaded first, as reusable attachments), their captions as one
     message under it; words between two photos keep their place; what is left of a Markdown list is not a message.
  2. An album Meta refuses goes out photo by photo. One that may have arrived is never sent again, and a refusal that is
     about the chat (24-hour window) is not repeated per photo.
  3. More than 30 photos, other file types, comments and Instagram keep their own way.
  4. The reply after the wait for staff uses the same path, stops when staff step in, and files only what went out.
  5. Meta's echo of the album is not filed as a staff message.
"""
from _paths import ROOT  # noqa: F401
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

STATE = tempfile.mkdtemp(prefix="javis-messenger-album-")
os.environ["JAVIS_STATE_DIR"] = STATE
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import httpx  # noqa: E402

import bot_gateway  # noqa: E402
import bot_images  # noqa: E402
import chat_files  # noqa: E402
import chatbot_runtime as rt  # noqa: E402
import messenger_bot  # noqa: E402

BRAIN = Path(tempfile.mkdtemp(prefix="brain-album-"))
PAGE = "1234567890123"
REAL_CLIENT = httpx.AsyncClient
_fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    if not ok:
        _fails.append(name)


def photo(name, caption=""):
    (BRAIN / name).write_bytes(b"photo " + name.encode())
    return {"path": str(BRAIN / name), "caption": caption}


class Graph:
    """Meta's side: notes what each call would show the customer. `album` answers the message with several photos."""

    def __init__(self, album=None, upload=None):
        self.seen, self.uploads, self.albums, self.album, self.upload = [], [], [], album, upload

    def __call__(self, req):
        body = req.content.decode("utf-8", "replace")
        path = req.url.path.split("/", 2)[2]
        if path == f"{PAGE}/message_attachments":
            self.uploads.append(body)
            refused = self.upload and self.upload(body)
            if refused:
                return refused if isinstance(refused, httpx.Response) else httpx.Response(400, json={"error": {"code": 100, "error_subcode": 2018047, "message": "bad photo"}})
            name = body.split('filename="', 1)[1].split('"', 1)[0]
            return httpx.Response(200, json={"attachment_id": name})
        if "multipart" in req.headers.get("content-type", ""):
            self.seen.append(body.split('filename="', 1)[1].split('"', 1)[0])
            return httpx.Response(200, json={"message_id": f"m{len(self.seen)}", "id": "c1"})
        data = json.loads(body)
        if "sender_action" in data:
            return httpx.Response(200, json={"ok": True})
        msg = data["message"]
        if isinstance(msg, dict) and msg.get("attachments"):
            self.albums.append(msg)
            if self.album:
                return self.album(req)
            self.seen.append([a["payload"]["attachment_id"] for a in msg["attachments"]])
        else:
            self.seen.append(msg["text"] if isinstance(msg, dict) else msg)
        return httpx.Response(200, json={"message_id": f"m{len(self.seen)}", "id": "c1"})

    def patched(self):
        return patch.object(httpx, "AsyncClient",
                            lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(self), **kw))


def bot_for(answer=None, customer=True):
    return messenger_bot.MessengerBot({"page_id": PAGE, "access_token": "token"}, "", answer,
                                      download_dir=BRAIN, giau_trang_thai=customer)


def turn(answer, graph, chat="555", customer=True):
    """One bot turn whose Agent wrote `answer` (Markdown, or the ready reply dict)."""
    if isinstance(answer, str):
        segments = []
        text, files = bot_images.pick(answer, str(BRAIN), segments=segments)
        answer = {"text": text, "files": files, "_photo_segments": segments}

    async def go():
        with graph.patched():
            async with httpx.AsyncClient() as client:
                await bot_for(AsyncMock(return_value=answer), customer)._handle_turn(
                    client, chat, "products", {"chat_type": "private"})
    asyncio.run(go())
    return graph.seen


for n in "abcd":
    photo(f"{n}.jpg")
(BRAIN / "price.pdf").write_bytes(b"%PDF")

# ---- 1. One album -----------------------------------------------------------------------------------------------------
g = Graph()
seen = turn("Here you go:\n\n![Red](a.jpg)\n![Blue](b.jpg)\n![Red](c.jpg)\n\nWhich one?", g)
check("words, one album, its captions, then the question",
      seen == ["Here you go:", ["a.jpg", "b.jpg", "c.jpg"], "Red\nBlue", "Which one?"], seen)
check("one message carries every photo, tagged as the bot's own",
      len(g.albums) == 1 and g.albums[0]["metadata"] == messenger_bot.ECHO_TAG
      and all(a["type"] == "image" for a in g.albums[0]["attachments"]), g.albums)
check("photos are uploaded as reusable: the send is a second call",
      len(g.uploads) == 3 and all('"is_reusable": true' in u for u in g.uploads), g.uploads)
seen = turn("Room A 500k\n![](a.jpg)\n![](b.jpg)\n[TACH_TIN]\nRoom B 700k\n![](c.jpg)\n![](d.jpg)\n[TACH_TIN]\nWhen?", Graph())
check("words between photos keep their place, one album per part",
      seen == ["Room A 500k", ["a.jpg", "b.jpg"], "Room B 700k", ["c.jpg", "d.jpg"], "When?"], seen)
seen = turn("A 10 ![](a.jpg)\nB 20 ![](b.jpg)", Graph())
check("a product line before each photo stays with it", seen == ["A 10", "a.jpg", "B 20", "b.jpg"], seen)
for name, answer in {
    "bullets": "Models:\n- ![](a.jpg)\n- ![](b.jpg)\n\nWhich?", "numbers": "Models:\n1. ![](a.jpg)\n2. ![](b.jpg)\n\nWhich?",
    "bold": "Models:\n**![](a.jpg)**\n**![](b.jpg)**\n\nWhich?", "a table row": "Models:\n| ![](a.jpg) | ![](b.jpg) |\n\nWhich?",
    "a split mark": "Models:\n![](a.jpg)\n[TACH_TIN]\n![](b.jpg)\n[TACH_TIN]\nWhich?",
    "a rule": "Models:\n![](a.jpg)\n\n---\n\n![](b.jpg)\n\nWhich?", "headings": "Models:\n### ![](a.jpg)\n### ![](b.jpg)\n\nWhich?",
}.items():
    seen = turn(answer, Graph())
    check(f"{name} between photos neither break the album nor reach the customer",
          seen == ["Models:", ["a.jpg", "b.jpg"], "Which?"], seen)
check("a price or a size between photos is not mistaken for list marks",
      bot_images.delivery_steps(["", " 200k ", "XL"], ["a", "b"]) == [("", ["a"]), ("200k", ["b"]), ("XL", [])],
      bot_images.delivery_steps(["", " 200k ", "XL"], ["a", "b"]))
seen = turn("Shirt ![](a.jpg) 250.\nJeans ![](b.jpg) 300.", Graph())
check("a bare number after a photo is a price, not a list number",
      seen == ["Shirt", "a.jpg", "250.\nJeans", "b.jpg", "300."], seen)
seen = turn("![](a.jpg) 36. ![](b.jpg) 38.", Graph())
check("a size between two photos on one line stays, a list on one line does not",
      seen == ["a.jpg", "36.", "b.jpg", "38."] and turn("1. ![](a.jpg) 2. ![](b.jpg)", Graph()) == [["a.jpg", "b.jpg"]], seen)
check("a reply without places for its photos keeps its last line as written",
      bot_images.delivery_steps(["Sizes left:\n38."], ["a", "b"]) == [("Sizes left:\n38.", ["a", "b"])],
      bot_images.delivery_steps(["Sizes left:\n38."], ["a", "b"]))
seen = turn({"text": "All of them", "files": [photo("a.jpg"), photo("b.jpg")]}, Graph())
check("a reply without places for its photos: the words, then one album", seen == ["All of them", ["a.jpg", "b.jpg"]], seen)

# ---- 2. Refused, or perhaps delivered -----------------------------------------------------------------------------------
PAIR = "Look:\n![Red](a.jpg)\n![Blue](b.jpg)\n\nWhich one?"


def refuse(status, code, subcode=None):
    return lambda req: httpx.Response(status, json={"error": {"code": code, "error_subcode": subcode, "message": "no"}})


def dropped(req):
    raise httpx.ReadTimeout("no answer")


one_by_one = ["Look:", "a.jpg", "Red", "b.jpg", "Blue", "Which one?"]
for name, graph in {"an invalid parameter": Graph(refuse(400, 100, 2018074)), "an unknown refusal": Graph(refuse(400, 1893060)),
                    "a photo Meta will not take": Graph(upload=lambda body: "b.jpg" in body),
                    "an answer that is not Meta's": Graph(upload=lambda body: httpx.Response(502, json={"error": "proxy"}))}.items():
    seen = turn(PAIR, graph)
    check(f"{name}: the photos go out one by one, captions kept", seen == one_by_one, seen)
for name, answer in {"no answer from Meta": dropped, "a passing error on Meta's side": refuse(500, 2),
                     "outside the 24-hour window": refuse(400, 10, 2018278), "a success without a message id":
                     lambda req: httpx.Response(200, json={"recipient_id": "555"})}.items():
    g = Graph(answer)
    seen = turn(PAIR, g)
    check(f"{name}: no photo is sent again, the rest of the answer goes out",
          seen == ["Look:", "Which one?"] and len(g.albums) == 1, seen)
seen = turn({"text": "Done", "files": [photo("a.jpg"), photo("b.jpg")]}, Graph(dropped), customer=False)
check("the owner's own chat says once which photos are unconfirmed",
      len(seen) == 2 and seen[1].startswith("⚠ a.jpg, b.jpg: "), seen)

# ---- 3. What an album cannot carry ----------------------------------------------------------------------------------------
many = [photo(f"p{i:02d}.png") for i in range(32)]
seen = turn({"text": "", "files": many}, Graph())
check("32 photos: an album of 30 and one of 2, in order",
      [len(x) for x in seen] == [30, 2] and sum(seen, []) == [Path(f["path"]).name for f in many], seen)
pdf = {"path": str(BRAIN / "price.pdf"), "caption": ""}
seen = turn({"text": "", "files": [photo("a.jpg"), photo("b.jpg"), pdf, photo("c.jpg")]}, Graph())
check("a document stays on its own and splits the photos around it", seen == [["a.jpg", "b.jpg"], "price.pdf", "c.jpg"], seen)
for chat in ("cmt:1_2", "ig:777"):
    g = Graph()
    seen = turn({"text": "", "files": [photo("a.jpg"), photo("b.jpg")]}, g, chat=chat)
    check(f"{chat}: one photo per message, as before", seen == ["a.jpg", "b.jpg"] and not g.uploads, seen)


# ---- 4. The reply after the wait for staff ------------------------------------------------------------------------------
def offhours(graph, staff_at=lambda: False, bot=None, **reply):
    """The delayed reply with two albums. `staff_at()`: staff have answered by now, so the customer no longer waits."""
    segments = []
    text, files = bot_images.pick("One\n![Red](a.jpg)\n![](b.jpg)\nTwo\n![](c.jpg)\n![](d.jpg)", str(BRAIN), segments=segments)
    key = ("bot", "messenger", "page", "555")
    pending = {"hours": {"wait_minutes": 0}, "meta": {"chat_id": "555"}, "texts": ["hi"], "bot": bot or bot_for(), "cfg": {}}
    ask = AsyncMock(return_value=reply or {"text": text, "files": files, "_photo_segments": segments})

    async def go():
        rt._OFFHOURS[key] = pending
        with graph.patched(), patch.object(rt, "_make_answer_fn", return_value=ask), \
                patch.object(rt, "_still_waiting", lambda *a: not staff_at()), \
                patch.object(rt, "record_bot_message") as record:
            await rt._answer_offhours(key, pending)
        return record
    record = asyncio.run(go())
    filed = [(c.args[2], [Path(f["path"]).name for f in c.kwargs["files"]]) for c in record.call_args_list]
    return graph.seen, filed


seen, filed = offhours(Graph())
check("the delayed reply sends albums too", seen == ["One", ["a.jpg", "b.jpg"], "Red", "Two", ["c.jpg", "d.jpg"]], seen)
check("and files the whole reply once", filed == [("One\n\nTwo", ["a.jpg", "b.jpg", "c.jpg", "d.jpg"])], filed)
g = Graph()
seen, filed = offhours(g, lambda: bool(g.uploads))
check("staff answering while the photos upload: no album arrives after them", seen == ["One"] and filed == [("One", [])],
      (seen, filed))
g = Graph()
seen, filed = offhours(g, lambda: bool(g.albums))
check("staff answering after the first album: its captions and the rest stay unsent", seen == ["One", ["a.jpg", "b.jpg"]], seen)
check("only what went out is filed", filed == [("One", ["a.jpg", "b.jpg"])], filed)
g = Graph(upload=lambda body: True)
seen, filed = offhours(g, lambda: "a.jpg" in g.seen)
check("photos sent one by one after a refused album stop for staff too", seen == ["One", "a.jpg", "Red"]
      and filed == [("One", ["a.jpg"])], (seen, filed))
seen, filed = offhours(Graph(dropped))
check("an unconfirmed album stops the delayed reply and is not filed as sent", seen == ["One"] and filed == [("One", [])],
      (seen, filed))


class OneByOne(bot_gateway.HangLuot):
    """A channel without albums (Zalo OA)."""
    out = []

    async def send_text(self, chat, text):
        self.out.append(text)
        return True, ""

    async def send_file(self, path, caption="", chat=None):
        self.out.append((Path(path).name, caption))
        return True, ""


_seen, filed = offhours(Graph(), bot=OneByOne(), text="Sizes left:\n38.", files=[photo("a.jpg", "Red"), photo("b.jpg")])
check("a channel without albums: the words as written, then each photo with its caption",
      OneByOne.out == ["Sizes left:\n38.", ("a.jpg", "Red"), ("b.jpg", "")]
      and filed == [("Sizes left:\n38.", ["a.jpg", "b.jpg"])], (OneByOne.out, filed))

# ---- 5. The echo ------------------------------------------------------------------------------------------------------------
chat_files.forget_all()
events = AsyncMock()
bot = bot_for()
bot.event_fn = events
photos = [{"type": "image", "payload": {"url": "https://cdn.example/a.jpg"}}] * 2


def echo(mid, **extra):
    asyncio.run(bot._on_staff({"recipient": {"id": "555"}, "message": dict({"mid": mid, "attachments": photos}, **extra)}))


echo("m1", metadata=messenger_bot.ECHO_TAG)
with Graph().patched():
    check("the album itself is accepted", asyncio.run(bot.send_images([BRAIN / "a.jpg", BRAIN / "b.jpg"], "555"))["ok"])
echo("m1")
check("the album's echo is not a staff message, by its tag or by its message id", not events.await_count, events.await_args)
bot._download, bot._name_of = AsyncMock(return_value=(b"x", "image/jpeg")), AsyncMock(return_value="Lan")
echo("staff-1")
check("photos a staff member sends right after are still filed",
      events.await_count == 1 and len(events.await_args.args[1]["files"]) == 2, events.await_args)

print("-" * 60)
print(f"{len(_fails)} failed" if _fails else "ALL PASS")
sys.exit(1 if _fails else 0)
