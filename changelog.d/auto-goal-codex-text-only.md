---
bump: patch
title: Auto goals run on ChatGPT (Codex) as the background engine
---
## vi
### Sửa lỗi
- **Việc Auto chạy được khi bộ não việc nền là ChatGPT (Codex).** Trước đây mục tiêu dừng ngay với lý do "còn công cụ native" và chưa gọi model lượt nào. Giờ Javis chạy Codex ở chế độ chỉ chữ: tắt công cụ chạy lệnh, web, ghi file, không MCP, sandbox chỉ đọc. Lời khuyên trên thẻ việc cũng nêu ChatGPT là một lựa chọn chạy được.

### Bảo mật
- **Các lượt chỉ chữ chạy trên Codex không còn giữ shell.** Lượt phán xử nhóm, chính sách trả lời và các lượt đọc chữ người lạ chạy trên Codex trước đây chỉ bị gỡ MCP. Giờ chúng dùng chung công thức chỉ chữ đã kiểm của lượt nhóm.

## en
### Fixed
- **Auto work runs when the background engine is ChatGPT (Codex).** A goal used to stop at once with "native tools remain" and never called the model. Javis now runs Codex text-only: shell, web and file tools off, no MCP, read-only sandbox. The job card's advice lists ChatGPT as a working choice too.

### Security
- **Text-only turns on Codex no longer keep a shell.** The group judge, reply policy and other turns that read a stranger's text only had MCP removed on Codex. They now share the tested text-only recipe of the group turn.
