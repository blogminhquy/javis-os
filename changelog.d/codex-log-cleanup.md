---
bump: minor
title: Old Codex session logs are cleaned up automatically
---
## vi
### Thêm mới
- **Javis tự dọn nhật ký phiên Codex cũ.** Mỗi ngày một lần, nhật ký không được ghi thêm quá 7 ngày bị xoá, và tổng nhật ký của mỗi tài khoản ChatGPT giữ dưới 3 GB (quá thì xoá cái cũ nhất trước). Thư mục Codex không còn phình lên hàng chục GB.
- **Chat cũ vẫn dùng tiếp được.** Chat đang dùng luôn ghi tiếp vào nhật ký của nó nên không bị xoá; chat bỏ lâu thì lượt sau Javis tự nạp lại từ lịch sử của mình. Thống kê token được cập nhật trước mỗi lần dọn nên không mất số liệu.
- Đổi bằng `JAVIS_CODEX_LOG_DAYS` và `JAVIS_CODEX_LOG_MAX_GB`, tắt bằng `JAVIS_CODEX_LOG_CLEANUP=0`.

## en
### Added
- **Javis cleans up old Codex session logs.** Once a day, logs not written for 7 days are deleted, and each ChatGPT account keeps its logs under 3 GB (oldest first when over). The Codex folder no longer grows to tens of GB.
- **Old chats still carry on.** A chat in use keeps writing to its log, so it stays; a chat left for longer is re-seeded from Javis's own history on its next turn. Token statistics are refreshed before each cleanup, so no figures are lost.
- Change it with `JAVIS_CODEX_LOG_DAYS` and `JAVIS_CODEX_LOG_MAX_GB`, or turn it off with `JAVIS_CODEX_LOG_CLEANUP=0`.
