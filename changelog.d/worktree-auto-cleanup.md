---
bump: minor
title: Only the worktrees chats are working in stay on disk
---
## vi
### Thêm mới
- **Máy chỉ giữ bản sao code của chat đang làm.** Một chat bắt đầu lượt mới là các chat Dev khác đã nghỉ quá 30 phút trả lại thư mục làm việc. PR merge xong hay lưu trữ chat thì thư mục của chat đó được gỡ ngay. VPS nhỏ không còn bị đầy ổ vì worktree cũ.
- **Không mất việc nào.** Chỉ gỡ khi không còn sửa dở và mọi commit đã lên GitHub; chat đang chạy, đang chờ CI hay còn PR mở thì giữ nguyên. Nhắn lại chat đó là Javis dựng lại thư mục trên đúng nhánh nó đang dùng.
- Đổi 30 phút bằng `JAVIS_WORKTREE_KEEP_MINUTES` (0 là chỉ giữ chat đang chạy), tắt hẳn bằng `JAVIS_WORKTREE_CLEANUP=0`.

## en
### Added
- **The machine keeps only the code copies of chats being worked in.** When a chat starts a turn, the other Dev chats quiet for more than 30 minutes give their working folder back. A merged PR or an archived chat frees that chat's folder at once. Small VPS machines no longer fill up with old worktrees.
- **No work is lost.** A folder goes only when it holds no unsaved edit and every commit is on GitHub; a chat that is running, waiting for CI or has an open PR keeps it. Message that chat again and Javis rebuilds the folder on the branch it was using.
- Change the 30 minutes with `JAVIS_WORKTREE_KEEP_MINUTES` (0 keeps only the chat running now), or turn it off with `JAVIS_WORKTREE_CLEANUP=0`.
