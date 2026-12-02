---
bump: minor
title: Add an MCP by pasting one link, with OAuth sign-in in one click
---
## vi
### Thêm mới
- **Thêm MCP chỉ cần dán link rồi bấm Kết nối.** Javis tự dò máy chủ trước khi lưu: vào được thì xong, đòi đăng nhập thì mở trang đăng nhập ngay, đòi key thì hiện đúng một ô API key. Tên tự điền, phần còn lại nằm trong Nâng cao.
- **Nhờ Javis thêm MCP qua chat thì nhận luôn link đăng nhập.** Đăng nhập xong kết nối tự bật và Javis báo lại vào đúng chat đó.
- **Thẻ kết nối báo đỏ vì chưa đăng nhập có nút Đăng nhập ngay trên thẻ.**

### Bảo mật
- **Mức chỉ đọc chỉ xin quyền đọc.** Kết nối OAuth ở mức chỉ đọc không còn xin thêm các quyền như giao dịch, gửi, xoá khi máy chủ có sẵn quyền đọc riêng.

## en
### Added
- **Add an MCP by pasting its link and clicking Connect.** Javis probes the server before saving: an open server just works, one that wants a sign-in opens the sign-in page right away, one that wants a key shows a single API key box. The name fills itself in, the rest sits under Advanced.
- **Asking Javis in chat to add an MCP returns the sign-in link.** Once signed in, the connection switches on and Javis reports back in that same chat.
- **A connection card that is red for want of a sign-in has a Sign in button on the card.**

### Security
- **Read-only asks only for read access.** A read-only OAuth connection no longer requests scopes such as trade, send or delete when the server offers a separate read scope.
