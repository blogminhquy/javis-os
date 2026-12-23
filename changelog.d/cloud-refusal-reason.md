---
bump: patch
title: Cloud sends no longer blame an attachment that is not there
---
## vi
### Sửa lỗi
- **Gửi tin lên cloud không còn bị báo nhầm là có tệp đính kèm.** Trước đây ai chọn giọng gọi trực tiếp trong cài đặt thì tin gõ tay cũng bị chặn, dù không gọi và không có tệp. Nay tin đi bình thường. Khi tin bị giữ lại, Javis ghi đúng lý do: có tệp, đang gọi thoại hoặc dùng lệnh chỉ chạy trên máy.

### Cải thiện
- **Lời nhắc khi chạy Claude Code trên cloud dễ hiểu hơn.** Trước khi gửi, Javis nói rõ việc sẽ chạy ở trang Claude và cần bấm gửi thêm ở trang đó.

## en
### Fixed
- **Sending to the cloud no longer reports an attachment that is not there.** With a live call voice chosen in Settings, typed messages were blocked too, with no call and no file. They now go through. When a message is held back, Javis names the real reason: a file, a voice call, or a command that only runs locally.

### Improved
- **Clearer notes when Claude Code runs in the cloud.** Before you send, Javis says that the work runs on the Claude page and that you press send there too.
