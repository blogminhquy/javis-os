---
bump: patch
title: Updates keep runtime state files, and approval teams read with sort, uniq and a quoted $
---
## vi
### Sửa lỗi
- **Cập nhật không còn vướng file trạng thái máy tự ghi.** Cập nhật Javis không còn báo lỗi khôi phục sửa đổi chỉ vì vài file trạng thái máy tự ghi, và các file đó được giữ nguyên sau khi cập nhật.
- **Nhóm cần duyệt không dừng vì lệnh chỉ đọc.** Trợ lý chỉ đọc file bằng lệnh có sort, uniq hay dấu $ nằm trong ngoặc kép như "^$" thì không còn phải dừng lại xin duyệt. Cổng duyệt cũng chặn thêm vài cách viết lệnh lách luật trước đây lọt qua.

## en
### Fixed
- **Updates no longer trip on state files the app writes itself.** Updating Javis no longer fails to restore local changes because of a few runtime state files, and those files are kept as they were after the update.
- **Approval teams no longer stop for read-only commands.** An assistant that only reads files with sort, uniq or a quoted $ such as "^$" no longer has to stop and ask for approval. The approval gate also blocks a few command spellings that used to slip through.
