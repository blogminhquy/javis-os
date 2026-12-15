---
bump: minor
title: "The owner's Telegram bot answers only allowed chats"
---
## vi
### Bảo mật
- Bot Telegram của chủ máy giờ chỉ trả lời những chat có trong ô Chat ID được phép. Để trống nghĩa là chưa ai dùng được. Trước đây để trống thì ai tìm ra bot cũng dùng được Javis với đủ quyền như chủ máy (chạy lệnh, đọc ghi file, gọi MCP).
- Javis cũng không còn gửi tin nền tới một chat Telegram nằm ngoài danh sách khi danh sách trống.

### Cải thiện
- Không cần tra Chat ID nữa: người lạ nhắn bot nhận một mã ghép nối, hiện trên tab Telegram ở trang Kênh kèm tên và mã, chủ bấm Cho phép hoặc Bỏ qua. Chuông báo khi có người mới chờ. Máy đang để trống danh sách nhận một thông báo chỉ cách chuyển sang.

## en
### Security
- The owner's Telegram bot now answers only the chats in its allowed Chat ID list. An empty list means nobody can use it yet. Before, an empty list let anyone who found the bot use Javis with the owner's full rights (shell, files, MCP).
- Javis also no longer sends background messages to a Telegram chat outside the list while the list is empty.

### Improved
- No Chat ID lookup needed: a stranger who messages the bot gets a pairing code and shows up on the Telegram tab of the Channels page with their name and code, for the owner to Allow or Skip. The bell rings when someone new is waiting. A machine running with an empty list gets a notice explaining the switch.
