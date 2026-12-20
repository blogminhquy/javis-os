---
bump: minor
title: Permission providers can declare the new question kinds they answer
---
## vi
### Thêm mới
- **Phần quản lý người dùng có thêm bốn câu hỏi quyền mới:** xem hay trả lời khách trong hộp thư của một tài khoản
  bot, tạo nhắc lịch hay vòng lặp, chia sẻ link hay xuất file, và hạn mức chi tiêu mỗi ngày theo USD. Đây là nền cho
  mô hình phân quyền Javis Business bản 4; chưa màn nào dùng tới, nên hiện chưa có gì đổi với người dùng.
- **Gói cũ không bị ảnh hưởng.** Gói chỉ được hỏi các câu mới mà nó tự khai là trả lời được. Câu nó không khai thì
  Javis giữ đúng như trước: chưa có hộp thư, chưa tạo việc nền, chưa chia sẻ, và không giới hạn chi tiêu.

## en
### Added
- **User management gets four new permission questions:** view or reply to customers in one bot account's inbox,
  create reminders or loops, share a link or export a file, and a daily spend limit in USD. This is the groundwork for
  the Javis Business v4 permission model; no screen uses it yet, so nothing changes for users today.
- **Older packs are not affected.** A pack is asked a new question only when it declares that it answers it. For a
  question it does not declare, Javis keeps things as they were: no inbox, no background work, no sharing, and no
  spend limit.
