"""Hòm thư: mọi kết quả chạy nền phải để lại một mẩu thư BỀN ở server.

    python tests/python/test_hom_thu.py

Vì sao có file này
==================
Trước 0.49.0 kết quả việc nền tìm đường về người dùng bằng ba lối, lối nào cũng hụt:

  - việc Kanban / loop: đẩy vào ĐÚNG khung chat web đã giao việc. Tin còn sau F5, nhưng
    đang mở hội thoại KHÁC hoặc đã đóng tab thì không có gì báo là kết quả đã về;
  - nhắc hẹn: CHỈ đi Telegram, và chưa đấu bot thì `reminders.py` chặn không cho tạo;
  - chuông "Thông báo": kênh phát tin chung (changelog + tin cộng đồng), không phải thư riêng.

Hòm thư đóng cả ba bằng một ý: kết quả nào cũng để lại một mẩu thư, BẤT KỂ gửi bằng kênh gì.
Cái đáng khoá lại nhất là chỗ MÓC: nếu ai đó sau này thêm một nguồn việc nền mới mà không đi
qua `_notify_owner`, nguồn đó lại rơi vào im lặng như nhắc hẹn ngày xưa.
"""
import asyncio
import os
import tempfile

from _paths import ROOT, SERVER  # noqa: E402,F401

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-homthu-"))

import inbox  # noqa: E402
import main   # noqa: E402

# 0.403.0: Javis Core rings only urgent notices by default (that default is tested in test_notify_commander.py). This
# file checks how important notices are routed, so every group rings from "important" up, as before 0.403.0.
import notify_policy  # noqa: E402
for _g in notify_policy.GROUPS:
    notify_policy.set_mode(_g, "important")

fails = []


def check(name, cond, extra=None):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        fails.append(name)


# ─────────── 1. Kho thư: thêm, đọc, đếm ───────────
it = inbox.add("Báo cáo doanh thu\nHôm nay 12 đơn.", kind="report", session_id="sid-1",
               source="loop", label="bao-cao-sang")
check("thêm thư trả về id", bool(it.get("id")))
check("tiêu đề lấy từ dòng đầu có chữ", it["title"] == "Báo cáo doanh thu", it["title"])
check("thư mới luôn CHƯA đọc", it["read"] is False)
check("giữ địa chỉ hội thoại để còn quay về", it["session_id"] == "sid-1")
check("đếm chưa đọc", inbox.so_chua_doc() == 1, inbox.so_chua_doc())

inbox.add("# Xong việc rồi nhé", kind="answer", session_id="sid-2")
check("thư mới nhất đứng đầu", inbox.danh_sach()[0]["title"] == "Xong việc rồi nhé")
# Tiêu đề đi thẳng ra thông báo đẩy của hệ điều hành, nơi không ai dịch markdown. Cắt kiểu cũ
# (chỉ lstrip) để lại cái đuôi "**" lơ lửng ngay giữa màn hình khoá.
check("tiêu đề bỏ dấu nhấn markdown ở CẢ HAI ĐẦU",
      inbox._title_from_text("**Nhắc bạn:** họp lúc 3h") == "Nhắc bạn: họp lúc 3h",
      inbox._title_from_text("**Nhắc bạn:** họp lúc 3h"))
check("CANARY: dấu câu trong tiêu đề giữ nguyên",
      inbox._title_from_text("- **Kết quả:** 12 đơn (tăng 3)") == "Kết quả: 12 đơn (tăng 3)",
      inbox._title_from_text("- **Kết quả:** 12 đơn (tăng 3)"))
check("CANARY: tiêu đề không có markdown thì y nguyên",
      inbox._title_from_text("✅ Loop 'sang' vừa chạy (cron).") == "✅ Loop 'sang' vừa chạy (cron).")
# Owner, 22/11/2026 (screenshot): a reminder starting "Anh ơi, 20:00 tối nay là [Javis OS K8 Buổi 2](https://www.google.com/
# calendar/event?eid=...)" put the whole raw link in the bell card's title, and the unbroken URL ran past the card's
# edge. A markdown link keeps only its words, in a title made from the text and in one passed in.
_cal = "Anh ơi, 20:00 tối nay là [Javis OS K8 Buổi 2](https://www.google.com/calendar/event?eid=a2E4dTM4Zm5zbDRk) nhé"
check("a markdown link in the title keeps only its words",
      inbox._title_from_text(_cal) == "Anh ơi, 20:00 tối nay là Javis OS K8 Buổi 2 nhé", inbox._title_from_text(_cal))
_given = inbox.add("x", title="Xem [lịch](https://calendar.google.com/x?eid=abc) tối nay", read=True)
check("a markdown link in a title passed in keeps only its words", _given["title"] == "Xem lịch tối nay", _given["title"])
check("an image link keeps its alt text",
      inbox._title_from_text("![Ảnh bìa](https://x.io/a.png) xong") == "Ảnh bìa xong")
check("CANARY: brackets that are not a link stay",
      inbox._title_from_text("Đơn [mới] (3 cái)") == "Đơn [mới] (3 cái)", inbox._title_from_text("Đơn [mới] (3 cái)"))
check("tiêu đề bỏ dấu markdown mở đầu", inbox.danh_sach()[0]["title"][0] != "#")
check("đếm chưa đọc = 2", inbox.so_chua_doc() == 2)

check("đọc một mẩu", inbox.danh_dau_doc(it["id"]) and inbox.so_chua_doc() == 1)
check("đọc mẩu không có thật trả False", inbox.danh_dau_doc("khong-co") is False)

# Đây là luật chống ĐẾM HAI LẦN: đã đọc nội dung trong khung chat rồi thì chuông phải tắt.
inbox.add("Thêm một tin nữa của cùng hội thoại", session_id="sid-2")
check("mở hội thoại nào thì thư của hội thoại đó coi như đã đọc",
      inbox.doc_theo_phien("sid-2") == 2 and inbox.so_chua_doc() == 0)
check("đọc theo phiên rỗng thì không đụng gì", inbox.doc_theo_phien("") == 0)

inbox.add("còn nợ một tin")
check("đọc tất cả", inbox.doc_het() == 1 and inbox.so_chua_doc() == 0)
# 2026-11-29: the bell's "Mark these read" for one kind sends the ids it shows.
_a = inbox.add("Kind A", kind="report")["id"]
_b = inbox.add("Kind B", kind="report")["id"]
check("đọc một nhóm thư theo id, thư khác giữ chưa đọc",
      inbox.mark_read_many([_a, "", "khong-co"]) == 1 and inbox.so_chua_doc() == 1 and not inbox.lay(_b).get("read"))
# The route passes the account asking (`who`), so one account never marks another's notices read.
check("route /inbox/read nhận danh sách ids", 'inbox.mark_read_many(p["ids"], who)' in (SERVER / "main.py").read_text(encoding="utf-8"))
inbox.doc_het()

# ─────────── 2. Trần số thư: cắt thư ĐÃ ĐỌC trước ───────────
# Thư chưa đọc là thứ người dùng còn nợ; cắt nó đi là cắt đúng cái đáng giữ nhất.
truoc = len(inbox.danh_sach(10_000))
for i in range(inbox.MAX_ITEMS + 20):
    inbox.add(f"thư số {i}")
tat_ca = inbox.danh_sach(10_000)
check("không vượt trần MAX_ITEMS", len(tat_ca) <= inbox.MAX_ITEMS, len(tat_ca))
check("CANARY: cắt bớt nhưng KHÔNG xoá thư chưa đọc",
      sum(1 for x in tat_ca if not x.get("read")) >= inbox.MAX_ITEMS - truoc - 1)

# ─────────── 3. Móc vào _notify_owner - cửa DUY NHẤT của mọi việc nền ───────────
# Dọn hòm trước khi đo: mục 2 vừa đẩy nó chạm trần, nên "thêm một mẩu" sẽ không làm SỐ
# LƯỢNG đổi (thêm một, cắt một) và phép đếm mất ý nghĩa.
inbox.STORE.unlink(missing_ok=True)
n0 = len(inbox.danh_sach(10_000))
gui = []
# 0.186.0: a `web:` target is that chat only while the chat exists (a deleted one goes to the brain's Javis Core,
# or stays in the bell when the brain is unknown, test_javis_core_routing.py). These two chats exist.
for _sid in ("phien-abc", "phien-xyz"):
    main.get_store().create_session(session_id=_sid)


async def _gia_kenh(owner_chat, text, **_kw):
    gui.append((owner_chat, text))
    return True, ""


that_kenh = main._gui_qua_kenh
main._gui_qua_kenh = _gia_kenh
try:
    ok, err = asyncio.get_event_loop().run_until_complete(
        main._notify_owner("web:phien-abc", "Việc xong rồi\nchi tiết ở đây", kind="answer"))
finally:
    main._gui_qua_kenh = that_kenh

check("_notify_owner vẫn gửi qua kênh như cũ", len(gui) == 1 and gui[0][0] == "web:phien-abc")
check("_notify_owner trả ok", ok is True and err == "")
moi = inbox.danh_sach(10_000)
# 2026-11-19 (owner): "answers of chats, partners and teams need no notification, a red dot on the menu is enough".
# A result that lands in a chat with its own unread dot is not filed in the bell; one that needs the owner still is.
check("CANARY: kết quả đã nằm trong khung chat có chấm đỏ riêng thì không vào chuông", len(moi) == n0, f"{n0} -> {len(moi)}")
gui.clear()
main._gui_qua_kenh = _gia_kenh
try:
    asyncio.get_event_loop().run_until_complete(
        main._notify_owner("web:phien-abc", "Cần anh duyệt\nchi tiết ở đây", kind="answer", level="urgent"))
finally:
    main._gui_qua_kenh = that_kenh
moi = inbox.danh_sach(10_000)
check("CANARY: tin cần chủ ra tay vẫn để lại MỘT mẩu thư", len(moi) == n0 + 1, f"{n0} -> {len(moi)}")
check("thư bóc đúng mã phiên từ tiền tố web:", moi[0]["session_id"] == "phien-abc", moi[0]["session_id"])

# Kênh hỏng (chưa đấu Telegram) mà thư vẫn vào hòm thì lượt báo vẫn tính là TỚI ĐƯỢC người
# dùng. Thiếu luật này thì nhắc hẹn trên máy chưa đấu bot bị ghi "failed" trong khi nội
# dung đang nằm sẵn trong hòm - đúng cảnh khó hiểu mà bản này sinh ra để bỏ.
async def _kenh_hong(owner_chat, text, **_kw):
    return False, "Bot Telegram chưa bật hoặc chưa có chat_id"


main._gui_qua_kenh = _kenh_hong
try:
    ok2, err2 = asyncio.get_event_loop().run_until_complete(
        main._notify_owner("", "Nhắc bạn: họp lúc 3h", kind="report", source="reminder"))
finally:
    main._gui_qua_kenh = that_kenh
check("CANARY: kênh hỏng nhưng vào được hòm thì vẫn tính là đã báo", ok2 is True, (ok2, err2))
check("thư của nhắc hẹn vào đúng nhóm báo cáo", inbox.danh_sach()[0]["kind"] == "report")

# ─────────── 4. Chấm đỏ phải nhảy NGAY, không đợi tải lại trang ───────────
su_kien = []


async def _bat_publish(ev):
    su_kien.append(ev)


that_publish = main._CHAT_RUNTIME.publish
main._CHAT_RUNTIME.publish = _bat_publish
main._gui_qua_kenh = _gia_kenh
try:
    asyncio.get_event_loop().run_until_complete(
        main._notify_owner("web:phien-xyz", "Xong rồi nhé", level="urgent"))
    # 2026-11-19: a plain answer is not filed in the bell, but the rail dot still hears about it at once.
    asyncio.get_event_loop().run_until_complete(
        main._notify_owner("web:phien-xyz", "Câu trả lời thường"))
finally:
    main._CHAT_RUNTIME.publish = that_publish
    main._gui_qua_kenh = that_kenh

inbox_ev = [e for e in su_kien if e.get("type") == "inbox"]
check("CANARY: có thư mới thì bắn sự kiện WebSocket cho chuông cập nhật ngay",
      len(inbox_ev) == 1, [e.get("type") for e in su_kien])
check("sự kiện mang mã phiên để khung chat đang mở tự đánh dấu đã đọc",
      inbox_ev and inbox_ev[0].get("session_id") == "phien-xyz")
check("câu trả lời thường bắn chat_unread cho chấm đỏ trên menu",
      any(e.get("type") == "chat_unread" and e.get("session_id") == "phien-xyz" for e in su_kien),
      [e.get("type") for e in su_kien])


# ─────────── 4b. Mẩu thư mang theo KÊNH để bấm vào là về đúng trang (0.59.22) ───────────
# Hội thoại của một trợ lý / quy trình phải mở ở trang Cộng sự. Thiếu trường `channel` thì
# dashboard đổ nó vào khung chat của bộ não chính, và tin gõ tiếp bay vào phiên của trợ lý mà
# người dùng không hay - đúng lỗi bản 0.59.15 đã chữa cho đường rời trang.
_kenh_cua_phien = {"phien-cs": "workflow:gui-zalo", "phien-thuong": "web"}


class _GiaStore:
    def get_session(self, sid):
        k = _kenh_cua_phien.get(sid)
        return {"channel": k} if k else None


_that_store = main.get_store
main.get_store = lambda: _GiaStore()
main._gui_qua_kenh = _gia_kenh
try:
    asyncio.get_event_loop().run_until_complete(
        main._notify_owner("web:phien-cs", "Quy trình chạy xong", kind="answer", level="urgent"))
    asyncio.get_event_loop().run_until_complete(
        main._notify_owner("web:phien-thuong", "Việc thường chạy xong", kind="answer", level="urgent"))
    asyncio.get_event_loop().run_until_complete(
        main._notify_owner("12345678", "Tin đi Telegram", kind="report"))
finally:
    main.get_store = _that_store
    main._gui_qua_kenh = that_kenh

_thu = {x["title"]: x for x in inbox.danh_sach(50)}
check("thư của hội thoại cộng sự mang đúng kênh",
      _thu["Quy trình chạy xong"]["channel"] == "workflow:gui-zalo",
      _thu["Quy trình chạy xong"].get("channel"))
check("thư của hội thoại thường mang kênh web",
      _thu["Việc thường chạy xong"]["channel"] == "web")
check("CANARY: owner là Telegram (không có phiên web) thì kênh để trống, không đoán bừa",
      _thu["Tin đi Telegram"]["channel"] == "" and _thu["Tin đi Telegram"]["session_id"] == "")


# ─────────── 4c. Loop chạy TRÓT LỌT thì không rung chuông (0.59.22) ───────────
# Một loop 15 phút một vòng mà vòng nào cũng đẩy thông báo lên điện thoại thì người dùng tắt
# hẳn thông báo - lúc đó cái đáng báo (loop hỏng, loop tự tạm dừng) cũng mất theo. Đây đúng
# luật việc Kanban đã theo từ 01/09/2026.
_si = (ROOT / "server" / "self_improve.py").read_text(encoding="utf-8")
_i = _si.index("if loop.get(\"notify\", True) and self.deps.report:")
_khoi = _si[_i:_i + 2600]   # 0.186.0: + the brain/dedup keywords
check("loop báo kèm cờ quiet", "quiet=not (failed or paused_now)" in _khoi)
check("CANARY: vòng HỎNG và vòng tự tạm dừng vẫn kêu",
      "failed or paused_now" in _khoi and "quiet=True" not in _khoi)

# Cảnh báo ngân sách là Javis TỰ nói, không phải trả lời ai - inbox.py đặt sẵn nhãn "system"
# cho đúng ca này, và nhãn đó là thứ người dùng đọc trên thẻ thư để biết tin từ đâu ra.
_mp = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
check("cảnh báo ngân sách vào hòm với nhãn hệ thống",
      '_notify_owner("", tin, kind="system", source="cost",' in _mp)   # 0.403.0: + its group for Javis Core

_tk = (ROOT / "server" / "tasks.py").read_text(encoding="utf-8")
# 2026-11-21: a done job that leaves steps for the owner ("Left for you", `handoff`) rings like a review.
check("CANARY: việc Kanban vẫn giữ luật cũ (xong thì lặng, chặn/chờ duyệt thì kêu, còn bước để lại cho chủ thì kêu)",
      'quiet=(status == "done" and not clean_lines((task.get("metadata") or {}).get(HANDOFF)))' in _tk)


# ─────────── 5. Nhắc hẹn phải đi qua cùng một cửa ───────────
check("CANARY: reminders dùng _bao_nhac_hen (qua _notify_owner), không gọi thẳng Telegram nữa",
      main.reminders_feature.deps.send_telegram is main._bao_nhac_hen)
san_sang, _ = main._notify_ready()
check("hòm thư luôn có nên không còn chặn tạo nhắc hẹn", san_sang is True)

if fails:
    print(f"\nFAIL - test_hom_thu: {len(fails)} lỗi: {', '.join(fails)}")
    raise SystemExit(1)
print("\nOK - test_hom_thu: tất cả pass")
