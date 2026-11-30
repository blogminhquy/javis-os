---
bump: patch
title: Claude Code signs in again on Windows and on an old Claude Code
---
## vi
### Sửa lỗi
- **Máy Windows đăng nhập Claude Code được trở lại.** Bấm **Kết nối Claude** không còn báo "Máy này không chạy được bước lấy token tự động": trên Windows nút này đăng nhập claude.ai đầy đủ, tài khoản phụ cũng vậy. Token dự phòng vẫn dán được bằng nút **Dán token**.
- **Claude Code cũ tự được cập nhật lúc đăng nhập.** Máy còn Claude Code cũ hơn 2.1.126 thì thẻ báo dòng vàng, và bấm Kết nối Claude là Javis cập nhật trước rồi mới đưa link, kể cả khi tắt tự cập nhật mỗi ngày.
- **Thẻ không còn kẹt ở "Chưa đăng nhập" vì Claude Code quá cũ.** Không hỏi được trạng thái thì thẻ nói là chưa kiểm được, không báo nhầm là đã đăng xuất.
- **Bước 1 hỏng thì có lối ra.** Đăng nhập claude.ai không xong thì cạnh lời báo có nút **Dùng token thay**, Claude Code vẫn chạy được.

## en
### Fixed
- **Windows machines can sign in to Claude Code again.** Connect Claude no longer answers "This machine cannot get the token automatically": on Windows it does the full claude.ai sign-in, extra accounts too. A backup token can still be added with **Paste a token**.
- **An old Claude Code is updated at sign-in.** On a Claude Code older than 2.1.126 the card shows an amber line, and Connect Claude updates it before giving the link, even with the daily update off.
- **The card no longer sticks at "Not signed in" because Claude Code is too old.** When the status cannot be read, the card says it could not check instead of calling the machine signed out.
- **A way on when step 1 fails.** When the claude.ai sign-in does not go through, a **Use a token instead** button sits next to the reason, so Claude Code still runs.
