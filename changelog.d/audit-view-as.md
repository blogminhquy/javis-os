---
bump: minor
title: Action log and usage per person for user management, and the owner's read-only view of a person's chats
---
## vi
### Thêm mới
- **Nhật ký thao tác và mức dùng theo từng người** cho gói quản lý người dùng: ai gọi kết nối nào, lúc nào, được hay bị chặn, cùng số lượt, token và chi phí mỗi ngày. Không bao giờ có nội dung cuộc trò chuyện hay dữ liệu đã gửi.
- **Chủ máy xem được cuộc trò chuyện của một người, chỉ để đọc**, ở trang `/view-as?id=<tài khoản>`. Không gửi, không sửa gì.
- **Mỗi lần xem đều được ghi lại và người đó được báo**: một dòng trong Nhật ký bảo mật cho mỗi lần đọc, và một thông báo trong chuông của họ (tối đa một lần mỗi giờ), bằng ngôn ngữ của họ.

## en
### Added
- **An action log and usage per person** for the user management pack: who called which connection, when, allowed or refused, plus each day's turns, tokens and cost. Never the content of chats or what was sent.
- **The owner can read a person's chats, read only**, on the page `/view-as?id=<account>`. Nothing is sent or changed.
- **Every look is recorded and the person is told**: one line in the security log for each read, and a notice in their bell (at most once an hour), in their own language.
