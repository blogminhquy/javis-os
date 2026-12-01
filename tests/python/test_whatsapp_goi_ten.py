"""Nhận ra bot ĐƯỢC GỌI TÊN trên WhatsApp cá nhân (0.446.x): tag @ và reply vào tin của bot.

    python tests/run.py whatsapp_goi_ten        (không cần mạng)

Lỗi phải chặn lại là lỗi chủ đã gặp thật: trong nhóm đặt "chỉ trả lời khi được gọi tên", một
người tag thẳng tài khoản bot mà bot im. Nguyên nhân: WhatsApp KHÔNG viết số điện thoại vào
nội dung tin, nó viết LID ("@35387040915490"), nên cách dò chữ theo số điện thoại không bao
giờ khớp. Sự thật nằm ở `contextInfo` của tin, và CLI 1.2.0 trở đi chuyển nó sang đây thành
`metadata.mentions` cùng `metadata.quoted`.

Ba mắt xích phải giữ, mỗi cái hỏng một kiểu và đều hỏng trong im lặng:

  1. `normalize_message` phải mang `mentions` và `quoted` qua được `metadata`. Mất ở đây thì
     mọi thứ phía sau chỉ còn chữ để đoán.
  2. `detect_callout` phải khớp theo CẢ HAI địa chỉ của tài khoản (số điện thoại và LID), và
     phải tin `contextInfo` hơn nội dung chữ.
  3. Reply vào tin của bot phải tính là được gọi, phân biệt với reply vào tin người khác.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-wa-goiten-"))

import unittest  # noqa: E402

import whatsapp_personal_channel as wc  # noqa: E402

CONN = "wa-test-conn"
PHONE = "258847479648"
LID = "35387040915490"
ME = {"jid": f"{PHONE}:3@s.whatsapp.net", "phone": PHONE, "lid": LID, "name": "Bot"}
GROUP = {"id": "120363412046038930@g.us", "name": "Tết", "isGroup": True}
CONNECTION = {"id": CONN, "label": PHONE}


def msg(**kw):
    """Một dòng `whatsapp_get_messages` của CLI 1.2.0."""
    base = {"id": "3EB0AAA", "thread_id": GROUP["id"], "from_me": False,
            "sender": "117149678960696@lid", "sender_name": "VuongPT",
            "type": "extendedTextMessage", "text": "xin chào", "timestamp": 1762250000}
    base.update(kw)
    return base


def ev_of(m):
    return wc.normalize_message(CONNECTION, m, GROUP)


class HinhDangTin(unittest.TestCase):
    """Mắt xích 1: `mentions` và `quoted` phải sống sót qua `normalize_message`."""

    def test_mang_duoc_mentions_va_quoted(self):
        ev = ev_of(msg(text=f"@{LID} chào em", mentions=[f"{LID}@lid"],
                       quoted={"id": "ABC", "participant": f"{LID}@lid"}))
        self.assertEqual(ev["metadata"]["mentions"], [f"{LID}@lid"])
        self.assertEqual(ev["metadata"]["quoted"], {"id": "ABC", "participant": f"{LID}@lid"})

    def test_tin_chu_thuan_khong_de_ra_truong_thua(self):
        md = ev_of(msg())["metadata"]
        self.assertNotIn("mentions", md)
        self.assertNotIn("quoted", md)

    def test_bo_qua_gia_tri_rac(self):
        md = ev_of(msg(mentions="not-a-list", quoted=["not", "a", "dict"]))["metadata"]
        self.assertNotIn("mentions", md)
        self.assertNotIn("quoted", md)


class NhanRaGoiTen(unittest.TestCase):
    """Mắt xích 2 và 3: `detect_callout` đọc contextInfo, khớp cả số lẫn LID."""

    def setUp(self):
        wc._STATE[CONN] = {"me": dict(ME), "me_ts": 9e18}
        self.addCleanup(wc._STATE.pop, CONN, None)

    def test_tag_bang_lid_duoc_tinh(self):
        """Ca thật của chủ: WhatsApp ghi LID chứ không ghi số điện thoại."""
        ev = ev_of(msg(text=f"@{LID} chào e?", mentions=[f"{LID}@lid"]))
        self.assertEqual(wc.detect_callout(CONN, ev, (PHONE,)), (True, False))

    def test_tag_bang_so_dien_thoai_van_duoc_tinh(self):
        ev = ev_of(msg(text=f"@{PHONE} ơi", mentions=[f"{PHONE}@s.whatsapp.net"]))
        self.assertEqual(wc.detect_callout(CONN, ev, (PHONE,)), (True, False))

    def test_tag_nguoi_khac_thi_khong_tinh(self):
        ev = ev_of(msg(text="@84900000000 xem giúp", mentions=["84900000000@s.whatsapp.net"]))
        self.assertEqual(wc.detect_callout(CONN, ev, (PHONE,)), (False, False))

    def test_contextinfo_thang_noi_dung_chu(self):
        """Tin tag người khác nhưng trong chữ có "@<số của bot>": contextInfo là sự thật."""
        ev = ev_of(msg(text=f"hỏi @{PHONE} hộ tôi", mentions=["84900000000@s.whatsapp.net"]))
        self.assertEqual(wc.detect_callout(CONN, ev, (PHONE,)), (False, False))

    def test_reply_vao_tin_cua_bot_tinh_la_duoc_goi(self):
        ev = ev_of(msg(text="đúng rồi em", quoted={"id": "ABC", "participant": f"{LID}:3@lid"}))
        self.assertEqual(wc.detect_callout(CONN, ev, (PHONE,)), (False, True))

    def test_reply_vao_tin_nguoi_khac_khong_tinh(self):
        ev = ev_of(msg(text="ok anh", quoted={"id": "ABC", "participant": "84900000000@s.whatsapp.net"}))
        self.assertEqual(wc.detect_callout(CONN, ev, (PHONE,)), (False, False))

    def test_vua_tag_vua_reply(self):
        ev = ev_of(msg(text=f"@{LID} xem lại", mentions=[f"{LID}@lid"],
                       quoted={"id": "ABC", "participant": f"{LID}@lid"}))
        self.assertEqual(wc.detect_callout(CONN, ev, (PHONE,)), (True, True))

    def test_viet_ten_tron_khong_co_a_coi_la_khong_goi(self):
        ev = ev_of(msg(text="Thảo ơi có đó không"))
        self.assertEqual(wc.detect_callout(CONN, ev, ("Thảo",)), (False, False))

    def test_cli_cu_van_do_duoc_theo_chu(self):
        """CLI 1.1.0 không gửi contextInfo: đường lùi dò chữ vẫn phải bắt được cả hai địa chỉ."""
        for text in (f"@{PHONE} ơi", f"@{LID} ơi"):
            ev = ev_of(msg(text=text))
            self.assertEqual(wc.detect_callout(CONN, ev, (PHONE,)), (True, False), text)

    def test_chua_biet_minh_la_ai_thi_khong_doan_bua(self):
        """whoami chưa chạy xong: không có địa chỉ nào để so, tuyệt đối không tự nhận là bị tag."""
        wc._STATE[CONN] = {"me": {}}
        ev = ev_of(msg(text=f"@{LID} ơi", mentions=[f"{LID}@lid"]))
        self.assertEqual(wc.detect_callout(CONN, ev, ()), (False, False))

    def test_my_addresses_gom_ca_hai_dia_chi(self):
        self.assertEqual(wc.my_addresses(CONN), {PHONE, LID})


if __name__ == "__main__":
    unittest.main()
