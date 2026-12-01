---
bump: minor
title: Personal WhatsApp connects by QR and answers customers and groups like other channels
---
## vi
### Thêm mới
- **WhatsApp cá nhân kết nối bằng cách quét mã QR.** Thẻ WhatsApp trong trang Kết nối mở khung quét QR, đăng nhập bằng tài khoản WhatsApp có sẵn và hiện trong danh sách kênh như Zalo cá nhân.
- **Chatbot và trợ lý trả lời được trong chat riêng và nhóm WhatsApp.** Tin nhắn vào hộp thư Hội thoại, đọc được tên người gửi và nội dung file trong tin trước, và chọn được nhóm WhatsApp trong form tạo bot.

### Cải thiện
- **Kênh mới có thể dùng tên hàm tiếng Anh.** Module kênh khai báo `list_accounts` và `send_text`; kênh cũ dùng `tai_khoan` và `gui` vẫn chạy như trước.

## en
### Added
- **Personal WhatsApp connects by scanning a QR code.** The WhatsApp card on the Connections page opens a QR window, signs in with an existing WhatsApp account and shows up in the channel list like personal Zalo.
- **Chatbots and assistants can answer in WhatsApp private chats and groups.** Messages land in the Conversations inbox, sender names and the content of files from earlier messages are read, and WhatsApp groups can be picked in the bot form.

### Improved
- **New channels can use English function names.** A channel module declares `list_accounts` and `send_text`; older channels that use `tai_khoan` and `gui` keep working unchanged.
