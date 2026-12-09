---
bump: patch
title: Fixes for WeChat menus, background jobs, Zalo albums, files, locations and stickers, Claude in Chrome, dictation and app code paths
---
## vi
### Sửa lỗi
- Khách bấm nút menu trên WeChat giờ được bot trả lời như khi nhắn tin, không còn im lặng.
- Việc chạy nền đã quá 6 giờ theo dõi mà vẫn chạy thì vẫn nhờ Javis dừng được, và danh sách không còn báo "vẫn chạy" cho việc đã tắt.
- Zalo cá nhân: khách gửi ghim vị trí thì bot đọc được tọa độ để trả lời, và khách mở đầu bằng một sticker ở chat riêng thì bot chào lại thay vì im lặng.
- Javis chạy bằng Claude Code giờ dùng được tiện ích Claude in Chrome trong khung chat của chủ, khi đã bật "Enabled by default" trong lệnh /chrome của Claude Code.
- Mic trên dashboard nghe hụt câu thì Javis tự nghe lại thêm một lần hoặc nhờ bộ nghe khác, nên không phải nói lại nữa.
- Đường dẫn tới mã của chính Javis (như /app/server/engine.py) giờ hiện là mã kèm ghi chú, không còn giả làm file trong Brain để bấm vào rồi báo không thấy.
- Trong nhóm Zalo, gửi một lúc nhiều ảnh rồi gọi bot thì bot giờ xem được hết các ảnh đó, không chỉ ảnh cuối.
- Trong nhóm Zalo, ai gửi file PDF trước rồi người khác mới gọi bot (kể cả sau khi Javis khởi động lại), bot giờ vẫn đọc được nội dung file đó.

## en
### Fixed
- Tapping a custom-menu button on WeChat now gets a bot reply, just like a typed message.
- A background job that is still running after its 6-hour watch time can still be stopped, and the job list no longer says it is running once it has ended.
- Personal Zalo: the bot now reads a shared location's coordinates and answers it, and greets a customer who opens a private chat with just a sticker instead of staying silent.
- Javis on the Claude Code engine can now use the Claude in Chrome extension in owner chats, if "Enabled by default" is turned on in Claude Code's /chrome.
- When the dashboard mic misses part of what you said, Javis now listens to the recording again or uses another speech engine, so you no longer have to repeat yourself.
- Paths to Javis's own code (like /app/server/engine.py) now show as code with a note, instead of looking like Brain files that open a "not found" box.
- In a Zalo group, when someone sends several photos at once and then calls the bot, the bot now sees all of them, not only the last one.
- In a Zalo group, the bot can now read a PDF someone sent before it was called, even when another member calls it or Javis has restarted.
