---
bump: patch
title: Open connections close when their sign-in session ends
---
## vi
### Sửa lỗi
- **Terminal không còn giữ mãi một shell không ai xem.** Nếu trang terminal bị đóng ngay lúc vừa mở (đổi trang nhanh, mạng rớt), shell phía máy chủ bị coi là vẫn có người xem nên không bao giờ được dọn. Bốn lần như vậy là hết chỗ mở terminal cho tới khi khởi động lại Javis. Giờ shell đó được dọn sau 30 phút như mọi shell bỏ không.
- **Trình duyệt trong Javis luôn tự tắt khi bỏ không.** Khi bước khôi phục tab lúc khởi động bị lỗi, Chromium vẫn chạy nhưng bộ hẹn giờ tự tắt không được bật, nên nó chiếm RAM cho tới khi có người mở lại bảng trình duyệt. Giờ bộ hẹn giờ bật cùng lúc với trình duyệt.

### Bảo mật
- **Hết phiên đăng nhập là kết nối đang mở cũng đóng theo.** Trước đây máy chủ chỉ kiểm tra phiên đăng nhập lúc mở kết nối. Sau khi bạn đăng xuất, gỡ một thiết bị, đổi mật khẩu, khoá một tài khoản, hoặc phiên hết hạn, một tab đang mở sẵn vẫn chat, gõ lệnh trong terminal và điều khiển trình duyệt được tiếp cho tới khi tab đó đóng. Giờ máy chủ đóng ngay mọi kết nối của phiên vừa kết thúc (chat, gọi thoại, terminal, trình duyệt, sơ đồ tri thức), và tab đó về màn hình đăng nhập sau vài giây. Thiết bị khác đang đăng nhập không bị ảnh hưởng. Lượt chat đang chạy dở vẫn chạy nốt và lưu kết quả như khi bạn đóng tab.

## en
### Fixed
- **The terminal no longer keeps a shell nobody watches forever.** If the terminal page closed right as it opened (a quick page change, a dropped network), the shell on the server still counted as watched and was never cleaned up. Four of those used up every terminal slot until Javis was restarted. That shell is now cleaned up after 30 minutes like any abandoned one.
- **The built-in browser always stops when left idle.** When restoring tabs failed during start-up, Chromium kept running but its idle timer was never started, so it held memory until someone opened the browser panel again. The timer now starts together with the browser.

### Security
- **When a sign-in session ends, its open connections close too.** The server used to check the sign-in session only when a connection opened. After you signed out, removed a device, changed the password, locked an account, or the session expired, a tab that was already open could keep chatting, typing in the terminal and driving the browser until that tab was closed. The server now closes every connection of the session that just ended (chat, voice call, terminal, browser, knowledge graph) at once, and that tab returns to the sign-in screen within a few seconds. Other signed-in devices are not affected. A chat turn in progress still finishes and saves its result, as when you close a tab.
