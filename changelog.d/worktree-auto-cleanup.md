---
bump: minor
title: Old chat worktrees are cleaned up automatically
---
## vi
### Thêm mới
- **Javis tự dọn bản sao code của các chat Dev đã nghỉ.** Chat có repo GitHub để yên 3 ngày thì thư mục làm việc của nó được gỡ, máy có ổ sắp đầy (dưới 5 GB trống) thì chỉ cần 2 tiếng. VPS nhỏ không còn bị đầy ổ vì worktree cũ.
- **Không mất việc nào.** Chỉ gỡ khi không còn sửa dở và mọi commit đã lên GitHub; chat đang chạy, đang chờ CI hay còn PR mở thì giữ nguyên. Nhắn lại chat đó là Javis dựng lại thư mục trên đúng nhánh cũ.
- Tắt bằng `JAVIS_WORKTREE_IDLE_DAYS=0`, đổi số ngày bằng chính biến đó.

## en
### Added
- **Javis cleans up the code copies of quiet Dev chats.** A chat with a GitHub repo left alone for 3 days loses its working folder, or after 2 hours when the disk is nearly full (under 5 GB free). Small VPS machines no longer fill up with old worktrees.
- **No work is lost.** A folder goes only when it holds no unsaved edit and every commit is on GitHub; a chat that is running, waiting for CI or has an open PR keeps it. Message that chat again and Javis rebuilds the folder on the same branch.
- Turn it off with `JAVIS_WORKTREE_IDLE_DAYS=0`, or change the number of days with the same variable.
