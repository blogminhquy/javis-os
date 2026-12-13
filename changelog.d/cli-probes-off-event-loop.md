---
bump: patch
title: CLI lookups and probes no longer freeze the server on a busy machine
---
## vi
### Sửa lỗi
- **Máy quá tải không còn làm Javis đứng hình cả phút.** Việc tìm file chạy của các CLI (claude, codex, grok, agy) giờ được nhớ trong bộ nhớ, việc dò `claude --help` chạy ở luồng riêng và được làm sẵn lúc khởi động, còn lệnh dừng tiến trình MCP chạy ngoài vòng sự kiện. Trước đây ba việc này có lúc chặn toàn bộ server từ 27 tới 93 giây.

## en
### Fixed
- **A busy machine no longer freezes Javis for a minute.** CLI binary lookups (claude, codex, grok, agy) are remembered in memory, the `claude --help` probe runs on its own thread and is warmed at start-up, and stopping an MCP process runs off the event loop. Before, each of these could block the whole server for 27 to 93 seconds.
