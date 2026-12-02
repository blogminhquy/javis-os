"""An own Zalo image is never swallowed by an image echo record that has no message behind it (2026-12-02).

    python tests/run.py zalo_image_echo_leftover     (no network, no Zalo)

Field report: an agent sent a customer a bill photo with its order details as the caption (`zalo_send_image`). The
customer got it on Zalo, but the Chatbot inbox never showed it. javis-zalo's history held the message (own photo,
caption included); the inbox had a gap there. The read loop drops an own image as the echo of an image the bot or
the inbox just sent (`ghi_da_gui_anh`), and that record matches ANY image of the account in the chat for 15 minutes.
A record left behind (a send that failed, a send that never echoed) took the bill photo for its echo, and since no
inbox row existed for it, the message was lost.

Covered here:
  1. a captioned own image is never an image echo: it is written to the inbox (as Javis's work when a tool sent it);
  2. a bare own image is still the echo of the bot's image, as before (no double row, the bot does not step aside);
  3. a failed image send forgets its record (`forget_sent_images`), so the next bare own image reaches the inbox,
     while a send that may have reached Zalo (timeout) keeps it;
  4. both send paths (the inbox's `send_file`, the bot's `Transport._gui_anh`) forget on a sure failure only.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import time

_STATE = tempfile.mkdtemp(prefix="javis-zalo-image-echo-")
os.environ["JAVIS_STATE_DIR"] = _STATE
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import conversations  # noqa: E402
import zalo_personal_channel as zc  # noqa: E402
import zalo_sent_ledger as ledger  # noqa: E402
from channels import zalo_personal as zp  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


if _STATE not in str(conversations.DB_PATH):
    print(f"FAIL the inbox store is not in the temp dir: {conversations.DB_PATH}. STOP.")
    sys.exit(1)

CONN = {"id": "zalo-1", "label": "Shop", "connector_id": "zalo", "perm": "full"}
NAMES = {f"u{i}": {"name": f"Khách {i}", "type": "dm"} for i in range(1, 10)}
_ids = iter(range(1, 10_000))
BILL = ("Dạ chị Trinh, em gửi bill để chị kiểm tra trước khi chuyển khoản ạ.\n\n"
        "1 hộp nước mắm 60N × 420.000đ = 420.000đ\nTổng chuyển khoản 624.000đ.")


def photo(thread, caption="", url=None):
    url = url or f"https://f20-zpc.zdn.vn/{next(_ids)}/x.jpg"
    return {"threadId": thread, "threadType": "dm", "senderId": "me", "senderName": "Shop", "isSelf": True,
            "type": "chat.photo", "text": caption or url, "id": "z" + str(next(_ids)),
            "timestamp": int(time.time() * 1000), "attachment": {"type": "chat.photo", "url": url}}


def read(*msgs):
    return zc._ghi_lo(dict(CONN), list(msgs), NAMES)


def stored(thread):
    with conversations._lock:
        rows = conversations._conn().execute(
            "SELECT m.sender_type, m.message_type, m.text, m.metadata_json FROM messages m"
            " JOIN conversations c ON c.id=m.conversation_id"
            " WHERE c.channel_account_id=? AND c.external_chat_id=? ORDER BY m.id",
            ("zalo_personal:zalo-1", thread)).fetchall()
    return [(r[0], r[1], r[2], json.loads(r[3] or "{}")) for r in rows]


def reset(thread):
    zc._DA_GUI_ANH.pop(("zalo-1", thread), None)
    zc._TAY.pop(("zalo-1", thread), None)


# ============================================================
# 1. The incident: a leftover image record, then a captioned photo sent by a tool
# ============================================================
reset("u1")
zc.ghi_da_gui_anh("zalo-1", "u1", 1)            # a record left behind by an earlier image send
ledger.note("", "zalo_send_image", {"thread_id": "u1", "paths": ["attachments/bill.jpg"], "caption": BILL})
read(photo("u1", BILL))
rows = stored("u1")
check("CANARY: the captioned bill photo reaches the inbox", len(rows) == 1 and rows[0][2] == BILL, rows)
check("as an image, filed as Javis's work (the tool sent it)",
      rows and rows[0][1] == "image" and rows[0][3].get("via") == "tool", rows)
check("the bot does not step aside for it", not zc.chu_vua_nhan_tay("zalo-1", "u1"))
check("the leftover record was not used up by it", len(zc._DA_GUI_ANH.get(("zalo-1", "u1"), [])) == 1,
      zc._DA_GUI_ANH.get(("zalo-1", "u1")))

# The owner's phone sending a captioned photo is the owner's, never an echo either.
reset("u2")
zc.ghi_da_gui_anh("zalo-1", "u2", 1)
read(photo("u2", "Ảnh hàng mới về chị xem nhé"))
rows = stored("u2")
check("a captioned photo from the phone is written as the owner's", [r[0] for r in rows] == ["human"]
      and not rows[0][3].get("via"), rows)

# ============================================================
# 2. A bare own image is still the echo of the bot's image
# ============================================================
reset("u3")
zc.ghi_da_gui_anh("zalo-1", "u3", 2)
read(photo("u3"), photo("u3"))
check("the bot's two images are echoes, no inbox row", stored("u3") == [], stored("u3"))
check("and the bot does not step aside", not zc.chu_vua_nhan_tay("zalo-1", "u3"))
read(photo("u3"))
check("a third bare image (none remembered) is the owner's", [r[0] for r in stored("u3")] == ["human"], stored("u3"))

check("_image_caption: a bare photo's own link is no caption",
      zc._image_caption({"text": "https://f20-zpc.zdn.vn/1/x.jpg"}) == "")
check("_image_caption: the placeholder is no caption", zc._image_caption({"text": "[Zalo: gửi image]"}) == "")
check("_image_caption: the words are", zc._image_caption({"text": BILL}) == BILL)

# ============================================================
# 3. forget_sent_images
# ============================================================
reset("u4")
zc.ghi_da_gui_anh("zalo-1", "u4", 1)
zc.ghi_da_gui_anh("zalo-1", "u4", 2)
zc.forget_sent_images("zalo-1", "u4", 2)
check("forget drops the newest records only", len(zc._DA_GUI_ANH.get(("zalo-1", "u4"), [])) == 1)
zc.forget_sent_images("zalo-1", "u4", 5)
check("forgetting more than there is empties the chat", ("zalo-1", "u4") not in zc._DA_GUI_ANH)
read(photo("u4"))
check("then the next bare own image reaches the inbox", [r[0] for r in stored("u4")] == ["human"], stored("u4"))


# ============================================================
# 4. Both send paths forget on a sure failure only
# ============================================================
class _P:
    def __init__(self):
        self.undo = []

    def set(self, obj, name, value):
        self.undo.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def back(self):
        for obj, name, old in reversed(self.undo):
            setattr(obj, name, old)


p = _P()
try:
    p.set(zc, "ket_noi_theo_id", lambda _id: dict(CONN))
    import zalo_cli
    p.set(zalo_cli, "home_of", lambda _c: "/tmp/zalo-home")
    outcome = {"v": (False, "Zalo từ chối ảnh")}

    async def fake_gui_anh(_tk, _chat, _paths, _type="private"):
        return outcome["v"]

    p.set(zp, "gui_anh", fake_gui_anh)

    reset("u5")
    asyncio.run(zp.send_file({"id": "zalo-1"}, "u5", "/tmp/x.jpg", ""))
    check("inbox send_file: a refused image leaves no record", ("zalo-1", "u5") not in zc._DA_GUI_ANH,
          zc._DA_GUI_ANH.get(("zalo-1", "u5")))
    outcome["v"] = (False, "timeout")
    asyncio.run(zp.send_file({"id": "zalo-1"}, "u5", "/tmp/x.jpg", ""))
    check("inbox send_file: a timed-out image keeps its record (it may have gone out)",
          len(zc._DA_GUI_ANH.get(("zalo-1", "u5"), [])) == 1)

    reset("u6")
    t = zp.Transport.__new__(zp.Transport)
    t.conn_id, t.cfg_fn, t.last_error = "zalo-1", None, ""
    outcome["v"] = (False, "Zalo từ chối ảnh")
    asyncio.run(t._gui_anh("u6", ["/tmp/a.jpg", "/tmp/b.jpg"]))
    check("bot _gui_anh: refused images leave no record", ("zalo-1", "u6") not in zc._DA_GUI_ANH,
          zc._DA_GUI_ANH.get(("zalo-1", "u6")))
    outcome["v"] = (True, "")
    asyncio.run(t._gui_anh("u6", ["/tmp/a.jpg"]))
    check("bot _gui_anh: a sent image keeps its record for its echo", len(zc._DA_GUI_ANH.get(("zalo-1", "u6"), [])) == 1)
finally:
    p.back()


def test_zalo_image_echo_leftover():
    assert not _fails, _fails


if __name__ == "__main__":
    print(("\nFAILED: " + ", ".join(_fails)) if _fails else "\nAll passed")
    sys.exit(1 if _fails else 0)
