---
bump: patch
title: Fixes from the open-issue review - scheduled jobs stay in their brain, bots know the time, and more
---
## vi
### Sửa lỗi
- **Việc định kỳ ghi đúng bộ não của nó.** Công cụ đọc, ghi file của một việc chạy nền trước đây theo bộ não anh chị vừa chat gần nhất, nên việc của bộ não A có thể ghi nhầm sang bộ não B. Nay việc nào ghi đúng bộ não của việc đó.
- **Vòng lặp viết code ở mức Toàn quyền ghi được vào thư mục Javis/.** Trước đây nó bị chặn như mức nhẹ hơn.
- **Đọc được đoạn chữ dài trong kết quả công cụ đã lưu.** `javis_query` không còn từ chối khi đường dẫn trỏ vào một đoạn chữ dài hay một khối dữ liệu.
- **Thông báo đổi model có số để hoàn tác,** và một model bị bỏ qua không còn bị tính là chạy lỗi.
- **Bot trả lời khách biết giờ hiện tại,** nên phân biệt được tin nhắn đến trước hay sau đơn hàng. Lịch sử hội thoại vẫn giữ nguyên lời khách.
- **Soạn tin trả lời trong Hộp thư trên điện thoại không còn bị bàn phím che.** Khi đang sửa bản nháp, các nút phụ tạm ẩn và nút Gửi tự cuộn vào tầm nhìn.
- **Phiếu "đã nhớ" dưới câu trả lời chỉ liệt kê điều nhớ trong cuộc chat này,** không lẫn điều một cuộc chat khác vừa ghi.
- **Trang Việc không báo lỗi khi rời trang lúc đang đếm ngược hoàn tác.**
- **Windows: Javis tìm thấy Claude Code cài từ bên trong app Claude Desktop,** và câu báo thiếu Claude Code chỉ cách cài lại cho đúng.

## en
### Fixed
- **Scheduled jobs write in their own brain.** A background job's file tools used to follow the brain of the most recent chat, so a job of brain A could write into brain B. Each job now stays in its own brain.
- **A coding loop at Full access can write under Javis/.** It used to be held back like a lighter level.
- **Long text inside a stored tool result can be read.** `javis_query` no longer refuses a path that points at a long text or an object.
- **The model-change notice carries the number to undo it,** and a skipped model is no longer counted as a failed run.
- **Customer bots know the current time,** so they can tell whether a message came before or after an order. The stored conversation keeps the customer's own words.
- **The phone keyboard no longer hides a reply draft in the Inbox.** While a draft is edited the extra buttons step aside and Send scrolls into view.
- **The "remembered" note under an answer lists this chat's memories only,** not one another chat just saved.
- **The Tasks page no longer throws after leaving it during an undo countdown.**
- **Windows: Javis finds a Claude Code installed from inside the Claude Desktop app,** and the missing-Claude message says how to reinstall it properly.
