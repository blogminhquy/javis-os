---
bump: patch
title: Inbox channels from a Store pack work right after install, without a restart
---
## vi
### Sửa lỗi
- **Kênh Hộp thư cài từ Store chạy ngay, không cần khởi động lại Javis.** Trước đây tin khách của kênh vừa cài (ví dụ Pancake, Zernio) bị Hộp thư bỏ qua và bot tạo trên kênh đó bị lưu nhầm thành bot Telegram, cho tới lần khởi động lại.

## en
### Fixed
- **Inbox channels installed from the Store work at once, no Javis restart needed.** Before, the inbox dropped the customer messages of a channel just installed (Pancake, Zernio...) and a bot created on it was saved as a Telegram bot, until the next restart.
