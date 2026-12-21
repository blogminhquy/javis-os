---
bump: patch
title: Signing out removes every chat copy from the browser, in every open tab
---
## vi
### Bảo mật
- **Đăng xuất xong, trình duyệt không còn giữ lại nội dung chat.** Trước đây sau khi đăng xuất, trình duyệt vẫn có thể còn bản lưu của cuộc chat chính, mục tiêu đang đặt cho chat, tin vừa gõ chưa gửi xong và danh sách mã cuộc chat. Giờ tất cả được xoá cùng lúc, ở cả ba nút đăng xuất (cửa sổ Cài đặt, trang Tài khoản, màn hình đặt mật khẩu).
- **Tab khác đang mở cũng thoát theo.** Nếu bạn mở Javis ở hai tab rồi đăng xuất ở một tab, tab còn lại tự tải lại về màn hình đăng nhập và không ghi lại cuộc chat vào trình duyệt nữa, kể cả khi có tin trả lời đến đúng lúc đó.

## en
### Security
- **After signing out, the browser no longer keeps chat content.** After a sign-out the browser could still hold a copy of the main chat, the goals set for a chat, a message typed but not yet delivered, and lists of chat ids. All of it is now removed together, by all three sign-out buttons (the Settings window, the Account page, the set-password screen).
- **Other open tabs leave too.** With Javis open in two tabs, signing out in one makes the other reload to the sign-in screen, and it no longer writes the chat back into the browser, even when an answer arrives at that very moment.
