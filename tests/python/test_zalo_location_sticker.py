"""Personal Zalo: a shared location and a sticker sent alone in a private chat reach the bot (issue #2216).

    python tests/run.py zalo_location_sticker      (no network)

A location (`chat.location.new`) was filed as "other" and never answered, so a customer asked to pin their address
for a delivery fee got no reply. A sticker alone in a private chat (a "hi" to open the chat) was dropped too: the
merged turn had no words. This file guards:
1. A location message becomes a text event with its coordinates, in the line every other channel writes, plus
   `metadata.location`, from every shape javis-zalo or an older MCP hands over.
2. A location reaches the bot like a text, and merges with the words around it.
3. A sticker alone in a private chat reaches the bot once per `STICKER_TURN_GAP`, merged or not; in a group it is
   still not answered, and a sticker next to words adds nothing to them.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-zloc-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import channels  # noqa: E402,F401
import conversations  # noqa: E402,F401
import zalo_personal_channel as zc  # noqa: E402
from channels import zalo_personal as zp  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


CONN = {"id": "zalo-1", "label": "Shop", "connector_id": "zalo"}
NAMES = {"t1": {"name": "Lan", "type": "dm"}}


def raw(i, **kw):
    m = {"id": f"m{i}", "threadId": "t1", "threadType": "dm", "senderId": "t1", "senderName": "Lan",
         "timestamp": int(time.time() * 1000)}
    m.update(kw)
    return m


# ============================================================
# 1. Location messages -> text events with coordinates
# ============================================================
e = zc.chuan_hoa_tin(CONN, raw(1, type="chat.location.new",
                               text='[chat.location.new: {"params":"{\\"latitude\\":10.776889,\\"longitude\\":106.700806}"}]',
                               attachment={"type": "chat.location.new", "url": None, "description": None}),
                     NAMES)
check("CANARY: a location is a text event (was 'other')", e and e["message_type"] == "text", e)
check("its text carries the coordinates", e and e["text"] == "[location: 10.776889, 106.700806]", e and e["text"])
check("metadata.location has lat and lng", e and e["metadata"].get("location", {}).get("lat") == 10.776889
      and e["metadata"]["location"].get("lng") == 106.700806, e and e["metadata"])

e = zc.chuan_hoa_tin(CONN, raw(2, type="chat.location.new", text="12 Nguyễn Huệ, Quận 1",
                               attachment={"type": "chat.location.new",
                                           "url": "https://maps.google.com/maps?q=10.7769,106.7009",
                                           "description": "12 Nguyễn Huệ, Quận 1"}), NAMES)
check("a map link gives the coordinates, the title the address",
      e and e["text"] == "[location: 10.7769, 106.7009 - 12 Nguyễn Huệ, Quận 1]", e and e["text"])

e = zc.chuan_hoa_tin(CONN, raw(21, type="chat.location.new", text="[chat.location.new]",
                               attachment={"type": "chat.location.new", "url": None, "description": "Nhà riêng",
                                           "params": '{"latitude":10.776889,"longitude":106.700806}'}), NAMES)
check("javis-zalo 1.19.0 hands the params over in the attachment (#2646)",
      e and e["text"] == "[location: 10.776889, 106.700806 - Nhà riêng]", e and e["text"])

e = zc.chuan_hoa_tin(CONN, raw(3, msgType="chat.location.new",
                               content={"title": "Nhà riêng", "params": {"lat": "21.0285", "lng": "105.8542"}}), NAMES)
check("an older MCP's raw content and params dict also work",
      e and e["text"] == "[location: 21.0285, 105.8542 - Nhà riêng]" and e["message_type"] == "text", e)

e = zc.chuan_hoa_tin(CONN, raw(4, type="chat.location.new", text="[chat.location.new]"), NAMES)
check("no coordinates at all: still a text the bot sees", e and e["message_type"] == "text" and e["text"] == "[location]", e)

e = zc.chuan_hoa_tin(CONN, raw(5, type="chat.sticker", text='[chat.sticker: {"id":23037,"catId":10398,"type":7}]'),
                     NAMES)
# Review of PR 2223: a number is read whole, and a price in a place title is not a coordinate pair.
check("a scaled latitude is refused, not cut short",
      zc._coordinates(['{"latitude":10776900,"longitude":106700900}']) is None)
check("prices in a title are not coordinates", zc._coordinates(["Kho 12.500, 30.000d"]) is None)
check("a map link with few decimals still works", zc._coordinates(["@10.77,106.70,15z"]) == (10.77, 106.7))
check("a sticker is still a sticker event", e and e["message_type"] == "sticker", e)
sticker_url = "https://example.org/sticker.webp"
with_image = zc.chuan_hoa_tin(CONN, raw(50, type="chat.sticker", text="[chat.sticker]",
                                       attachment={"url": sticker_url}), NAMES)
check("keep sticker artwork separate from photos", with_image["metadata"].get("sticker_url") == sticker_url
      and "image_url" not in with_image["metadata"])
e = zc.chuan_hoa_tin(CONN, raw(6, type="text", text="Giao tới 10.5, 106.5 nha"), NAMES)
check("an ordinary text with numbers is untouched", e and e["text"] == "Giao tới 10.5, 106.5 nha"
      and "location" not in e["metadata"], e)


# ============================================================
# 2 and 3. What the live bot gets
# ============================================================
def ev(kind, text="", chat="t1", group=False, i=[0]):
    i[0] += 1
    return {"chat_type": "group" if group else "private", "message_type": kind, "text": text,
            "external_chat_id": chat, "sender_id": "u9" if group else chat, "sender_name": "Lan",
            "created_at": time.time(), "metadata": {}, "external_message_id": f"x{i[0]}",
            "sender_type": "customer", "account_id": "zalo-1"}


STICKER = '[chat.sticker: {"id":23037,"catId":10398,"type":7}]'
LOC = "[location: 10.7769, 106.7009 - 12 Nguyễn Huệ]"

g = zc.gop_tin([ev("text", LOC), ev("text", "ship tới đây bao nhiêu")])
check("a location then a question merge into one text turn", g["message_type"] == "text"
      and LOC in g["text"] and "ship tới đây bao nhiêu" in g["text"], g)
g = zc.gop_tin([ev("sticker", STICKER), ev("sticker", STICKER)])
check("CANARY: stickers alone -> a 'sticker' turn", g["message_type"] == "sticker" and not g["text"], g)
g = zc.gop_tin([ev("sticker", STICKER), ev("text", "chào shop")])
check("a sticker next to words adds nothing", g["message_type"] == "text" and g["text"] == "chào shop", g)

TURNS = []


async def fake_call(conn, tool, args):
    return {"success": True} if tool == "zalo_send_message" else {}


zc._ket_noi = lambda: [dict(CONN)]
zc._goi = fake_call
zc.start = lambda: True


async def _answer(text, meta, progress):
    TURNS.append((text, dict(meta)))
    return {"text": "Dạ em chào chị ạ.", "files": []}


async def run():
    tb = zp.Transport("zalo-1", [], _answer, cfg_fn=lambda: {"id": "bot-x", "reply_when": "mention"})
    tb.start()
    await tb.xu_ly(ev("text", LOC))
    check("CANARY: a private location reaches the bot", len(TURNS) == 1 and LOC in TURNS[0][0], TURNS)

    TURNS.clear()
    await tb.xu_ly(zc.gop_tin([ev("sticker", STICKER, chat="t2")]))
    check("CANARY: a merged sticker-only private turn reaches the bot", len(TURNS) == 1, TURNS)
    t = TURNS[0][0] if TURNS else ""
    check("with a line saying it was a sticker, not Zalo's raw data", "sticker" in t and "catId" not in t, t)

    TURNS.clear()
    await tb.xu_ly(zc.gop_tin([ev("sticker", STICKER, chat="t2")]))
    check("a second sticker-only turn within STICKER_TURN_GAP is not answered", not TURNS, TURNS)

    TURNS.clear()
    await tb.xu_ly(ev("sticker", STICKER, chat="t3"))
    t = TURNS[0][0] if TURNS else ""
    check("a single sticker event (no merge wait) reaches the bot too", len(TURNS) == 1 and "catId" not in t, TURNS)

    TURNS.clear()
    zp._STICKER_TURNS[("zalo-1", "t3")] = time.time() - zp.STICKER_TURN_GAP - 1
    await tb.xu_ly(ev("sticker", STICKER, chat="t3"))
    check("after STICKER_TURN_GAP a sticker is answered again", len(TURNS) == 1, TURNS)

    TURNS.clear()
    await tb.xu_ly(ev("sticker", STICKER, chat="g1", group=True))
    check("a bare sticker in a group: unchanged, not answered", not TURNS, TURNS)
    tb.stop()


asyncio.run(run())

for f in (Path(__file__), ROOT / "server" / "zalo_personal_channel.py", ROOT / "server" / "channels" / "zalo_personal.py"):
    body = f.read_text(encoding="utf-8")
    check(f"no em or en dash in {f.name}", chr(0x2014) not in body and chr(0x2013) not in body)

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    sys.exit(1)
print("Tất cả xanh.")
