---
bump: patch
title: Open connections close when their sign-in session ends
---
## vi
### Sửa lỗi
- **Terminal không còn giữ mãi một shell không ai xem.** Trang terminal đóng ngay lúc vừa mở thì shell phía máy chủ không bao giờ được dọn, bốn lần là hết chỗ mở terminal. Giờ nó được dọn sau 30 phút như mọi shell bỏ không.
- **Trình duyệt trong Javis luôn tự tắt khi bỏ không.** Khi bước khôi phục tab bị lỗi lúc khởi động, Chromium vẫn chạy và chiếm RAM mà không có hẹn giờ tự tắt.

### Bảo mật
- **Hết phiên đăng nhập là kết nối đang mở cũng đóng theo.** Sau khi bạn đăng xuất, gỡ một thiết bị, đổi mật khẩu, khoá một tài khoản hoặc phiên hết hạn, một tab đang mở sẵn trước đây vẫn chat, gõ terminal và điều khiển trình duyệt được tiếp. Giờ máy chủ đóng ngay các kết nối đó và tab ấy về màn hình đăng nhập sau vài giây.
- **Thiết bị khác và việc đang chạy không bị ảnh hưởng.** Máy vừa đổi mật khẩu tự nối lại sau vài giây mà không phải đăng nhập lại, còn lượt chat đang chạy dở vẫn chạy nốt và lưu kết quả như khi bạn đóng tab.

## en
### Fixed
- **The terminal no longer keeps a shell nobody watches forever.** If the terminal page closed right as it opened, the shell on the server was never cleaned up, and four of those used up every terminal slot. It is now cleaned up after 30 minutes like any abandoned shell.
- **The built-in browser always stops when left idle.** When restoring tabs failed during start-up, Chromium kept running and holding memory with no idle timer.

### Security
- **When a sign-in session ends, its open connections close too.** After you signed out, removed a device, changed the password, locked an account or the session expired, a tab that was already open could keep chatting, typing in the terminal and driving the browser. The server now closes those connections at once, and that tab returns to the sign-in screen within a few seconds.
- **Other devices and running work are not affected.** The device that changes the password reconnects by itself within a few seconds without signing in again, and a chat turn in progress still finishes and saves its result, as when you close a tab.
