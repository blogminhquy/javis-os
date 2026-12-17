"""Issue #2072: in "Mọi tin" (reply_when = always) a group photo with no words gets a turn of its own.

    python tests/run.py zalo_photo_gather      (no network)

Before, a plain group photo was only remembered for the sender's next text, in every mode, so "Mọi tin" skipped it.
Now, in that mode only, the photos one person sends in a row are gathered and handed to the bot as one turn once they
stop for PHOTO_GATHER_S. A text from that person meanwhile takes the photo with it, so the gathered turn is dropped and
the bot never answers twice. Other modes keep the old behaviour (tests/python/test_zalo_anh_tron_nhom.py).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-photo-gather-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import channels.zalo_personal as zp  # noqa: E402
from channels.zalo_personal import Transport  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:300]}]"))
    if not cond:
        fails.append(name)


class _Policy:
    def __init__(self):
        self.kept = []

    def nho_anh(self, meta):
        self.kept.append(meta)

    def prepare(self, text, meta):
        return None


def photo(n, sender="u7", **kw):
    url = f"https://f21-zpc.zdn.vn/jpg/p{n}.jpg"
    ev = {"chat_type": "group", "message_type": "image", "text": url, "external_chat_id": "g1",
          "external_message_id": f"m{n}", "sender_id": sender, "sender_name": "Lan", "sender_type": "customer",
          "created_at": time.time(), "metadata": {"image_url": url}}
    ev.update(kw)
    return ev


def make(mode):
    pol = _Policy()
    t = Transport("conn-1", [], lambda *a: None, policy=pol, cfg_fn=lambda: {"reply_when": mode})
    turns = []

    async def record(ev):
        turns.append(ev)
    return t, pol, turns, record


zp.PHOTO_GATHER_S = 0.05


async def scenario(mode, events, wait=0.2):
    t, pol, turns, record = make(mode)
    for ev in events:
        await Transport.xu_ly(t, ev)
    t.xu_ly = record           # the gathered turn re-enters xu_ly; record it instead of answering
    await asyncio.sleep(wait)
    return t, pol, turns


# ---- 1. "Mọi tin": three photos in a row make one turn, with the last photo and the count ----
t, pol, turns = asyncio.run(scenario("always", [photo(1), photo(2), photo(3)]))
check("always: three plain photos make exactly one turn", len(turns) == 1, turns)
md = (turns[0].get("metadata") or {}) if turns else {}
check("always: the turn carries the count and the last photo",
      md.get("photo_batch") == 3 and md.get("image_url", "").endswith("p3.jpg"), md)
check("always: the turn carries the earlier photos too (issue #2215)",
      [(x["url"][-6:], x["msg"]) for x in md.get("more_images", [])] == [("p1.jpg", "m1"), ("p2.jpg", "m2")], md)
check("always: each photo is still remembered for a text that follows", len(pol.kept) == 3, pol.kept)
check("always: nothing is left waiting", t._photo_batch == {}, t._photo_batch)

# ---- 2. Two people sending photos get one turn each ----
t, pol, turns = asyncio.run(scenario("always", [photo(1), photo(2, sender="u8"), photo(3)]))
by = sorted((e["sender_id"], e["metadata"]["photo_batch"]) for e in turns)
check("always: photos are gathered per person", by == [("u7", 2), ("u8", 1)], by)

# ---- 3. A text from the same person drops the gathered turn ----


async def text_after_photo():
    t, pol, turns, record = make("always")
    await Transport.xu_ly(t, photo(1))
    await Transport.xu_ly(t, photo(2, sender="u8"))
    t._drop_photo_batch("g1", "u7")     # what xu_ly does for u7's text, checked against the source below
    t.xu_ly = record
    await asyncio.sleep(0.2)
    return turns

turns = asyncio.run(text_after_photo())
check("always: a text from that person drops their gathered photos only",
      [e["sender_id"] for e in turns] == ["u8"], turns)
src = (SERVER / "channels" / "zalo_personal.py").read_text(encoding="utf-8")
# Issue #2372: dropped where that person's message is sure to be answered (after precheck and the judge), so a text the
# bot stays silent on never takes the photos away from the turn that would answer them.
check("a group text from a person with gathered photos drops them, once it will be answered",
      'if not md0.get("photo_batch"):\n                    self._drop_photo_batch(thread, member)' in src
      and src.index("self._drop_photo_batch(thread, member)") > src.index("r = self.precheck_fn(text, meta)"))

# ---- 4. Other modes keep the photo for the next text only ----
for mode in ("auto", "mention", ""):
    t, pol, turns = asyncio.run(scenario(mode, [photo(1), photo(2)]))
    check(f"mode {mode or '(none)'}: no turn for plain photos", turns == [] and t._photo_batch == {}, turns)
    check(f"mode {mode or '(none)'}: the photo is still remembered", len(pol.kept) == 2)

# ---- 5. The bot's own photo and an old photo start nothing ----
import zalo_personal_channel as zc  # noqa: E402
zc._ID_MINH["conn-1"] = {"uid": "u-bot"}
t, pol, turns = asyncio.run(scenario("always", [photo(1, sender="u-bot"),
                                                photo(2, created_at=time.time() - zc.TUOI_TOI_DA - 5)]))
check("always: the bot's own photo and an old photo start no turn", turns == [] and pol.kept == [], (turns, pol.kept))

# ---- 6. The gathered turn becomes a line the bot can read ----
check("the gathered turn reads as N photos with no words",
      'text = (f"[{n_photos} ảnh, không kèm lời nhắn]"' in src and '"[Một ảnh, không kèm lời nhắn]"' in src)

print()
if fails:
    print(f"FAIL - test_zalo_photo_gather: {len(fails)}")
    sys.exit(1)
print("OK - test_zalo_photo_gather: all pass")
