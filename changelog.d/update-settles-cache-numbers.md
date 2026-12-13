---
bump: patch
title: Update no longer stops on cache numbers or the menu's group lines
---
## vi
### Sửa lỗi
- Nút Cập nhật không còn dừng ở bản cài có code riêng chỉ vì cả hai bên cùng tăng số `?v=` trong index.html: updater tự lấy số lớn hơn cả hai. Nếu bản mới đổi sang file khác thì vẫn dừng để người xem.
- Mục Ghi chú nhanh được thêm vào nhóm Kết nối bằng một dòng riêng, nên khi bản mới sắp xếp lại menu thì không còn đụng dòng của nhau.
## en
### Fixed
- The Update button no longer stops on an install with its own commits just because both sides bumped a `?v=` number in index.html: the updater takes a number above both. It still stops when the release switched to a different file.
- Quick note joins the Connections group from its own line, so a release that reorders the menu no longer meets a local edit of those lines.
