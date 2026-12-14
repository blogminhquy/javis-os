---
bump: patch
title: Limited-access customer bots no longer run on Antigravity CLI, and Zalo bots know their own tag after a restart
---
## vi
### Bảo mật
- **Bot trả lời khách ở mức Chỉ đọc, Đọc tài liệu hay Được ghi không còn chạy trên Antigravity CLI.** CLI này luôn nạp cấu hình MCP dùng chung của máy (có hub của chủ) và công cụ đọc file, chạy lệnh riêng, nên khách lạ có thể chạm tới hub của chủ, còn câu trả lời thì hay rỗng. Bot ở các mức này dùng model Antigravity giờ báo rõ cho chủ cách đổi model; bot đã bật "trả lời bằng model kế tiếp" thì tự chuyển sang model đó.

### Sửa lỗi
- **Bot Zalo nhận ra mình bị tag ngay cả sau khi khởi động lại.** Trước đây bot mới, hoặc bot vừa khởi động lại mà chưa nói gì trong nhóm, coi một tin tag chính nó là tin gửi người khác rồi im. Giờ bot đọc tài khoản Zalo của chính nó từ thư mục phiên đăng nhập.
- **Lượt Antigravity rỗng báo đúng nguyên nhân.** Khi CLI đã dùng công cụ mà không viết câu trả lời, Javis nói đúng như vậy thay vì bảo nâng cấp CLI.

## en
### Security
- **Read-only, Read-docs and Can-write customer bots no longer run on Antigravity CLI.** This CLI always loads the machine's shared MCP config (with the owner's hub) and its own file and terminal tools, so a stranger could reach the owner's hub, and answers often came back empty. Such a bot on an Antigravity model now tells the owner how to switch models; a bot allowed to "answer on the next model" moves to that model by itself.

### Fixed
- **Zalo bots recognise their own tag after a restart.** A new bot, or one just restarted that had not spoken in the group yet, took a tag of itself for a tag of someone else and stayed silent. The bot now reads its own Zalo account from its sign-in folder.
- **An empty Antigravity turn names the right cause.** When the CLI used tools but wrote no answer, Javis says so instead of asking to upgrade the CLI.
