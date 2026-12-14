---
bump: minor
title: Welcome wizard asks the language first and the activation code waits in the logs
---
## vi
### Cải thiện
- **Bước đầu tiên của màn cài đặt giờ là chọn ngôn ngữ và múi giờ.** Chọn xong là cả màn đổi ngay sang ngôn ngữ đó, kể cả bước tạo tài khoản và phần hướng dẫn lấy mã.
- **Mã kích hoạt nằm sẵn trong nhật ký (Logs) của Javis.** Mỗi lần khởi động, Javis in một mã dùng được 24 giờ. Trên Hostinger chỉ cần mở Docker Manager, chọn Logs là thấy, không cần gõ lệnh.
- **Popup "Lấy mã ở đâu?" viết lại thành từng bước,** mỗi lệnh có nút chép, chữ to dễ đọc trên điện thoại.
- Mở Javis từ chính máy đang chạy nó thì vẫn không cần mã, như trước.

## en
### Improved
- **The first step of the welcome wizard is now language and time zone.** Picking a language turns the whole wizard to it at once, the account step and the activation code help included.
- **The activation code waits in the Javis logs.** Each time it starts, Javis prints a code that works for 24 hours. On Hostinger, open Docker Manager and Logs to see it, no command needed.
- **The "Where do I get a code?" popup is rewritten as steps,** each command with a copy button, in large text for phones.
- Opening Javis on the machine that runs it still needs no code, as before.
