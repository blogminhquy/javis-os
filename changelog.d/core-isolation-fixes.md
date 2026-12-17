---
bump: patch
title: Tighter isolation for signed-in users who are not the owner
---
## vi
### Bảo mật
- **Grok Build được cấp cho người khác không đọc được khoá của Javis.** Lượt đó dừng ngay khi Grok định đọc thư mục cấu hình, file khoá hay thư mục phía trên chúng, chữ trả về được gỡ khoá trước khi hiện, và câu cảnh báo khi cấp nói rõ chỉ cấp cho người bạn tin như chính mình.
- **Người dùng khác không đọc được nhật ký riêng của chủ trong brain chung.** Bản ghi chat của chủ, file nhận qua Telegram và từ khách, nhật ký chạy nền không còn đọc, liệt kê hay tìm thấy được, kể cả khi họ được mở brain đó.
- **Khoá hay rút quyền có hiệu lực ngay giữa lượt đang chạy**, và kết quả công cụ đã lưu chỉ mở cho người có quyền với kết nối đó.

### Sửa lỗi
- **Xoá một tài khoản không để lại gì cho tài khoản mới cùng tên**: nhóm, cuộc chat, việc, file tải lên và thông báo cũ không chuyển sang người mới, kể cả tài khoản đã xoá từ trước bản này. Thông báo nhắc tên trong nhóm của người dùng khác không còn tính vào ngân sách và cài đặt thông báo của chủ.

## en
### Security
- **Grok Build granted to someone else can no longer read Javis's keys.** The turn stops as soon as Grok tries to read the config folder, a key file or a folder above them, its answer is cleaned of keys before it shows, and the grant warning now says to give it only to someone you trust as much as yourself.
- **Other users cannot read the owner's private logs in a shared brain.** The owner's chat transcripts, files received on Telegram and from customers, and background run logs can no longer be read, listed or found, even with that brain open to them.
- **Locking an account or taking access back now stops a turn already running**, and stored tool results open only to someone granted that connection.

### Fixed
- **Removing an account leaves nothing to a new account with the same name**: old teams, chats, jobs, uploads and notices do not carry over, accounts removed before this version included. Team mention notices for other users no longer count against the owner's notification settings and budget.
