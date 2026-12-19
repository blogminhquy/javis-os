---
bump: patch
title: Show readable personal Zalo deletion and recall notices
---
## vi
### Sửa lỗi
- **Hội thoại Zalo cá nhân hiện thông báo ngắn khi có tin bị xóa hoặc thu hồi.** Tin mới, lịch sử cũ và dòng xem trước đều ẩn mã người dùng và mã tin. Javis chỉ ghi rõ xóa ở phía bạn hoặc thu hồi khi Zalo cung cấp đủ thông tin. AI bỏ qua các thông báo này và đồng bộ lại không tạo thêm dòng cho cùng sự kiện.

## en
### Fixed
- **Personal Zalo chats show short deletion and recall notices.** New messages, saved history and chat previews hide user and message IDs. Javis only specifies deletion for you or recall when Zalo identifies the action. These notices do not trigger AI replies or repeat on sync.
