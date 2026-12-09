---
bump: patch
title: Reading photos posted in Zalo groups works again
---
## vi
### Sửa lỗi
- **Đọc ảnh trong nhóm Zalo chạy lại.** Zalo đã gỡ cách đọc lịch sử nhóm mà Javis dùng, nên lần nào đọc ảnh nhóm cũng báo lỗi 404 và chỉ lấy được ảnh trong 2 giờ gần nhất. Javis giờ dùng javis-zalo 1.16.0, đọc tin nhóm theo cách Zalo Web đang dùng.
- **Cập nhật xong là chạy, không cần sửa gì trên máy.** Bản sửa nằm trong chính Javis nên lần cập nhật sau không làm mất nó nữa.

## en
### Fixed
- **Reading photos posted in Zalo groups works again.** Zalo removed the group history read Javis relied on, so every group photo read failed with a 404 and only photos from the last two hours came back. Javis now runs javis-zalo 1.16.0, which reads group messages the way Zalo Web does.
- **Nothing to fix by hand after updating.** The fix ships inside Javis, so a later update no longer undoes it.
