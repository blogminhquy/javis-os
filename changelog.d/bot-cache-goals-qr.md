---
bump: patch
title: Customer bots reuse the cached prompt, cancelled goals stop waiting, every QR connection can reconnect
---
## vi
### Cải thiện
- **Bot trả lời khách tốn ít hạn mức hơn.** Phần hướng dẫn của bot nay giống hệt nhau ở mọi tin nên bộ não dùng lại bản đã lưu tạm. Tài liệu, hồ sơ khách và tag Zalo vẫn tới bot theo từng tin, và khách không giả mạo được.

### Sửa lỗi
- **Mục tiêu đã huỷ hoặc đã xong không còn chờ bạn.** Yêu cầu và câu hỏi còn treo của nó được đóng theo, kể cả phần còn sót từ bản cũ.
- **Giao lại một việc đang kẹt thì thẻ cũ tự rời bảng**, và việc nào đang chờ thẻ cũ thì chờ thẻ mới.
- **Mọi kết nối đăng nhập bằng mã QR đều đăng nhập lại được ngay trên thẻ**, giữ nguyên tên và quyền. Quét nhầm tài khoản hoặc huỷ giữa chừng không làm mất phiên cũ.

## en
### Improved
- **Customer bots use less of your plan.** A bot's instructions are now identical for every message, so the brain reuses its cached copy. Documents, customer profiles and Zalo tags still reach the bot with each message, and a customer cannot fake them.

### Fixed
- **A cancelled or finished goal no longer waits for you.** Its open requests and questions are closed with it, leftovers from older versions included.
- **Queueing a stuck job again takes the old card off the board**, and jobs waiting for the old card wait for the new one.
- **Every connection that signs in by QR code can sign in again from its card**, with its name and permissions kept. Scanning another account or cancelling loses nothing.
