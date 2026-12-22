---
bump: minor
title: Choosing Cloud for a GitHub project works in one tap
---
## vi
### Thêm mới
- **Chọn Trên cloud một lần là dùng được.** Với Codex, bấm gửi là chạy trên cloud ngay, không còn bước kết nối và kiểm tra. Javis nhớ lựa chọn cho lần sau.
- **Claude Code trên cloud mở sẵn đúng dự án.** Bấm gửi thì trang Claude mở ra với dự án và tin đã điền, anh chị chỉ cần bấm gửi bên đó. Hãng chưa cho mở phiên cloud từ ứng dụng khác nên câu trả lời nằm bên Claude.

### Sửa lỗi
- **Nút cạnh tên dự án ghi đúng nơi đang chạy.** Dòng nhắc mã nguồn chạy trên máy không còn hiện mãi.
- **Không mất câu trả lời của Codex.** Trước đây một cảnh báo hoặc một lần nối lại mạng làm câu trả lời đã xong bị bỏ.
- **Chat cloud không còn bị kẹt.** Sau khi mất kết nối hoặc cập nhật Javis, gửi tiếp là chạy tiếp. Lượt đầu bị lỗi thì chọn lại nơi chạy được.

### Cải thiện
- **Thiếu gì báo rõ và có nút sửa.** Ví dụ chưa đăng nhập, hết hạn mức hay Codex chưa mở được dự án.
- **Dừng được Codex trên cloud.** Nút Dừng nay dừng cả lượt đang chạy trên cloud, trên Linux và macOS.

## en
### Added
- **Pick Cloud once and it works.** With Codex, Send runs in the cloud right away, with no connect and check step. Javis remembers the choice for next time.
- **Claude Code in the cloud opens on the right project.** Send opens the Claude page with the project and your message filled in, and you press send there. The vendor does not let other apps start a cloud session yet, so the answer stays on the Claude page.

### Fixed
- **The button beside the project name shows where the chat really runs.** The line saying the code runs on this machine no longer stays on screen.
- **Codex answers are no longer lost.** A warning or a network reconnect used to throw away a finished answer.
- **Cloud chats no longer get stuck.** After a lost connection or a Javis update, send again to go on. If the first turn fails, you can choose the place again.

### Improved
- **What is missing is named, with a button to fix it.** For example a missing login, a used up quota, or a project Codex cannot open.
- **Codex in the cloud can be stopped.** The Stop button now also stops a turn running in the cloud, on Linux and macOS.
