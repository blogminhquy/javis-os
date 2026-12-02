---
bump: patch
title: Claude runs on the account the card puts first, everywhere, and the card names the claude.ai sign-in
---
## vi
### Sửa lỗi
- **Mọi việc chạy Claude đều theo đúng thứ tự tài khoản trên thẻ Claude Code.** Trước đây chỉ khung chat, Telegram và việc nền làm đúng. Tóm tắt, đặt tiêu đề, bot có công cụ, quét Wiki, các bước workflow và cuộc gọi thoại vẫn chạy bằng tài khoản 1, kể cả khi tài khoản 1 đã tắt.
- **Vòng đo hạn mức tách theo từng tài khoản.** Chuyển sang tài khoản khác thì không còn hiện % và tên gói của tài khoản cũ (ví dụ đã chuyển sang Max mà vòng vẫn ghi "Claude · Pro" và 71%).
- **Thẻ Claude Code ghi rõ phiên claude.ai đang chạy là email nào, gói gì,** kèm nút **Đổi tài khoản claude.ai**. Trước đây "Lấy token mới" chỉ thay token dự phòng, phiên claude.ai cũ (có thể là tài khoản khác) vẫn chạy mà thẻ không nói.
- **Kết nối Claude, bước 2 không lấy được token dự phòng thì thẻ nói rõ bước 1 đã đăng nhập xong,** kèm nút thử lại và Để sau. Trước đây thẻ vẫn ghi "Chưa đăng nhập" nên người dùng tưởng hỏng cả. Javis cũng chờ Claude Code lâu hơn (45 giây) trên máy chậm.

## en
### Fixed
- **Every Claude run follows the account order of the Claude Code card.** Only the dashboard chat, Telegram and background work did before. Summaries, titles, bots with tools, the wiki lint, workflow steps and voice calls still ran on account 1, even with account 1 switched off.
- **The usage ring is kept per account.** Moving to another account no longer shows the old account's percentages and plan name (a Max account in first place still read "Claude · Pro" at 71%).
- **The Claude Code card names the claude.ai sign-in that runs, its e-mail and plan,** with a **Switch claude.ai account** button. "Get a new token" only replaced the backup token, while the old sign-in (possibly another account) kept running without the card saying so.
- **Connect Claude: when step 2 cannot get the backup token, the card says step 1 signed in,** with a retry and Later. The card used to keep reading "Not signed in", so the whole sign-in looked failed. Javis also waits longer (45 seconds) for Claude Code on a slow machine.
