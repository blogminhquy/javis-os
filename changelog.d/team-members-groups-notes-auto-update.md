---
bump: minor
title: Team member accounts, partner groups, a quick note box and automatic update
---
## vi
### Thêm mới
- **Tài khoản riêng cho thành viên.** Trang Tài khoản có tab Thành viên: chủ tạo tên đăng nhập, mật khẩu tạm và vai trò (Admin, Quản lý, Nhân viên, Chỉ xem) cho từng người, rồi tick đúng các trang người đó được mở và bấm Cập nhật quyền. Khoá, đổi vai trò hay đặt lại mật khẩu là người đó bị đăng xuất ngay trên mọi máy.
- **Nhóm cộng sự tự đặt tên.** Trang Cộng sự chia cộng sự theo nhóm, kéo thả cộng sự vào nhóm (điện thoại thì nhấn giữ rồi kéo), đổi tên, sắp xếp hay xoá nhóm mà không xoá cộng sự.
- **Ghi chú nhanh.** Mục Ghi chú trong nhóm Kết nối (hoặc Alt+N) mở khung nhỏ, gõ rồi Ctrl+Enter là ghi chú được nối vào file Ghi chú nhanh.md trong brain.
- **Tự cập nhật khi có bản mới.** Cài đặt, mục Phiên bản có công tắc tự cập nhật (mặc định tắt, chỉ bản cài bằng git). Mỗi bản chỉ tự thử một lần, lỗi thì tự quay về bản cũ.

### Sửa lỗi
- **Bấm Cập nhật không còn dừng vì xung đột máy tự gỡ được:** file trên máy trùng tên với file bản mới thêm (được cất vào `update-backup/`), bảng route, file dịch hai bên cùng thêm khoá, code hai bên chỉ cùng thêm dòng. Hai bên cùng sửa một dòng có sẵn thì vẫn dừng như trước.
- **Não Gemini hết lỗi 400 "items: missing field"** khi một MCP khai báo mảng không nói phần tử, kể cả khi chạy Gemini qua OpenRouter, Ollama Cloud hay Antigravity CLI.

### Bảo mật
- **Thành viên chỉ chạm đúng phần được giao.** Chat với AI của Javis chỉ mở khi chủ tick cho người đó, vì AI chạy bằng toàn quyền của chủ. Quản lý và Nhân viên chỉ trả lời, ghi chú, gắn thẻ trong từng hội thoại; xoá, rời nhóm, chặn, bật AI của bot và phần trao đổi riêng của chủ vẫn chỉ của chủ. Trang Tệp không mở được gì ngoài brain, và trình duyệt tích hợp chỉ của chủ.

## en
### Added
- **Team member accounts.** The Account page has a Members tab: the owner creates a username, a temporary password and a role (Admin, Manager, Staff, Viewer) for each person, ticks the pages that person may open and presses Update permissions. Locking, a new role or a new password signs that person out on every device at once.
- **Partner groups you name yourself.** The Partners page sorts partners into groups; drag a partner into a group (press and hold on a phone), rename, reorder or delete a group without deleting its partners.
- **Quick note.** Notes in the Connections group (or Alt+N) opens a small box; Ctrl+Enter appends the note to a quick notes file in the brain.
- **Automatic update when a new version is out.** Settings, Version section, has an automatic update switch (off by default, git installs only). Each version is tried once, and a broken one rolls back by itself.

### Fixed
- **Update no longer stops on conflicts a machine can settle:** a local file with the name of a file the release adds (moved to `update-backup/`), the route table, translation files where both sides added keys, code where both sides only added lines. When both sides changed the same existing line, it still stops as before.
- **Gemini no longer fails with 400 "items: missing field"** when an MCP declares an array without its items, also for Gemini through OpenRouter, Ollama Cloud or Antigravity CLI.

### Security
- **Members reach only what they were given.** Javis's AI chat opens only for a member the owner ticks it for, since the AI runs with the owner's full rights. Managers and staff only reply, note and tag inside a chat; delete, leave, block, the bot's AI and the owner's private discussion stay the owner's. The Files page opens nothing outside the brain, and the built-in browser is the owner's alone.
