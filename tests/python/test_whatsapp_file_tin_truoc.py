"""Bot WhatsApp cá nhân đọc được file ở TIN TRƯỚC (2026-11-24).

    python tests/run.py whatsapp_file_tin_truoc        (không cần mạng)

Lỗi chủ gặp thật: trong nhóm, gửi ảnh/file (hoặc forward tin có file) trước, rồi tag bot hỏi
"hiểu không?", bot không thấy ảnh. Tin ảnh không gọi ai nên không có lượt nào tải nó, kho chỉ giữ
"[image]". Reply vào tin có file cũng vậy.

Phải giữ:
  1. Lượt trả lời gom file của tin đang được reply và file gửi trong vài phút gần đây.
  2. File tải một lần, nội dung giữ lại trên chính tin đó; lượt sau dùng lại, không tải nữa.
  3. Ngoài khung thời gian, tin của bot, tin chữ, voice/video thì không gom.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
import time

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-wa-filetruoc-"))

import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import conversations  # noqa: E402
import whatsapp_personal_channel as wc  # noqa: E402
from channels import whatsapp_personal as ch  # noqa: E402

CONN = "wa-test-file"
GROUP = {"id": "120363000000000001@g.us", "name": "Team", "isGroup": True}
CONNECTION = {"id": CONN, "label": "258800000000"}


def store(mid, kind="imageMessage", text="[image]", ago=30, from_me=False, sender="111@lid", name="Lan"):
    m = {"id": mid, "thread_id": GROUP["id"], "from_me": from_me, "sender": sender, "sender_name": name,
         "type": kind, "text": text, "timestamp": time.time() - ago}
    if kind in ("imageMessage", "documentMessage"):
        m["media"] = {"kind": "image" if kind == "imageMessage" else "document", "caption": ""}
    ev = wc.normalize_message(CONNECTION, m, GROUP)
    conversations.ghi_su_kien(ev)
    return ev


class EarlierFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wa-brain-"))
        self.inbox = self.tmp / "inbox" / "khach"
        self.inbox.mkdir(parents=True)
        self.calls = []

        async def fake_fetch(conn, thread, mid, inbox):
            self.calls.append(mid)
            p = Path(inbox) / f"whatsapp_{mid}_doc.txt"
            p.write_text(f"noi dung cua {mid}", encoding="utf-8")
            return p, "", ""

        self._orig = (wc.fetch_attachment, wc.connection_by_id)
        wc.fetch_attachment = fake_fetch
        wc.connection_by_id = lambda cid: CONNECTION if cid == CONN else None
        self.t = ch.Transport(download_dir=str(self.inbox), token=CONN, whitelist=None, answer_fn=None,
                              cfg_fn=lambda: {"id": "b1", "muc_quyen": "auto"})
        wc._BOTS[CONN] = self.t

    def tearDown(self):
        wc.fetch_attachment, wc.connection_by_id = self._orig
        wc._BOTS.pop(CONN, None)

    def test_photo_then_tag_and_reuse(self):
        store("IMG1", ago=60)
        store("TXT1", kind="conversation", text="xem giúp", ago=50)
        store("BOT1", kind="imageMessage", ago=40, from_me=True)        # owner's own: counted as human
        store("OLD1", kind="documentMessage", text="[document] a.pdf", ago=3600)
        store("VOI1", kind="audioMessage", text="[audio]", ago=20)
        q = store("Q1", kind="extendedTextMessage", text="@bot hiểu không?", ago=1)
        picks = wc.earlier_file_candidates(CONN, GROUP["id"], q)
        self.assertEqual([p[0] for p in picks], ["BOT1", "IMG1"])
        out = asyncio.run(self.t._earlier_files(q, {"chat_id": GROUP["id"], "chat_type": "group"}, GROUP["id"]))
        self.assertIn("noi dung cua IMG1", out)
        self.assertIn("Lan", out)
        self.assertEqual(sorted(self.calls), ["BOT1", "IMG1"])
        row = conversations.tin_theo_id(wc.CHANNEL, CONN, GROUP["id"], "IMG1")
        self.assertIn("noi dung cua IMG1", row["metadata"]["file_content"])
        # Second question: reused from the stored message, nothing downloaded again.
        self.calls.clear()
        out2 = asyncio.run(self.t._earlier_files(q, {"chat_id": GROUP["id"], "chat_type": "group"}, GROUP["id"]))
        self.assertIn("noi dung cua IMG1", out2)
        self.assertEqual(self.calls, [])

    def test_reply_to_old_file(self):
        store("DOC9", kind="documentMessage", text="[document] hd.pdf", ago=7200)
        q = store("Q9", kind="extendedTextMessage", text="cái này là gì?", ago=1)
        q["metadata"]["quoted"] = {"id": "DOC9", "participant": "111@lid"}
        picks = wc.earlier_file_candidates(CONN, GROUP["id"], q)
        self.assertEqual(picks[0][0], "DOC9")
        self.assertEqual(picks[0][2], "quoted")

    def test_read_only_bot_does_not_download(self):
        store("IMG7", ago=30)
        q = store("Q7", kind="conversation", text="@bot?", ago=1)
        self.t.cfg_fn = lambda: {"id": "b1", "muc_quyen": "suggest"}
        out = asyncio.run(self.t._earlier_files(q, {"chat_id": GROUP["id"], "chat_type": "group"}, GROUP["id"]))
        self.assertEqual(self.calls, [])
        self.assertTrue(out)


if __name__ == "__main__":
    unittest.main()
