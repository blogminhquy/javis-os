---
bump: minor
title: Accounts can read and answer the customer chats the owner shares with them
---
## vi
### Thêm mới
- **Tài khoản khác chủ có Hòm thư bot riêng.** Khi gói quản lý người dùng cho phép, một tài khoản thấy trang Chatbot chỉ với các bot được chia: bot ở mức Chỉ xem thì đọc hội thoại, bot ở mức Trả lời thì có ô nhắn cho khách. Tin trả lời ghi tên người gửi và không giành cuộc chat khỏi bot. Trong khung chat, `inbox_find` và `inbox_reply` của tài khoản đó cũng chỉ chạm đúng các bot này. Gói quản lý người dùng cũ chưa khai quyền hộp thư thì không có gì thay đổi.

## en
### Added
- **Accounts other than the owner get their own Bot inbox.** When the user-management pack allows it, an account sees the Chatbot page with only the bots shared with it: at View only it reads their chats, at Reply it gets a box to answer the customer. A reply carries the sender's name and never takes the chat away from its bot. In chat, that account's `inbox_find` and `inbox_reply` reach only those bots too. An older user-management pack that does not declare the inbox permission changes nothing.
