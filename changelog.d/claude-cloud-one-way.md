---
bump: minor
title: Every GitHub project runs Claude in the cloud the same way, with nothing to link
---
## vi
### Cải thiện
- **Claude trên cloud chỉ còn một cách chạy.** Dự án từng nối bằng bốn bước tự chuyển sang cách mới khi cập nhật. Bạn không phải bấm gì, chat cũ vẫn gửi tiếp được. Phần nối cũ trong hộp chọn nơi chạy đã bỏ.
### Sửa lỗi
- **Hết cảnh "Claude nhận việc nhưng chưa báo về được".** Javis tự đọc câu trả lời từ phiên, không chờ phiên báo về nữa. Câu trả lời trong 7 ngày qua bị kẹt vì lỗi này tự về chat sau khi cập nhật, nếu chat chưa có tin mới hơn.

## en
### Improved
- **One way to run Claude in the cloud.** Projects that were linked with the four steps move over when you update. There is nothing to press, and old chats go on. The old linking steps are gone from the dialog.
### Fixed
- **No more "Claude took the task but cannot report back".** Javis reads the answer from the session instead of waiting for a report. Answers of the last 7 days that got stuck this way come into the chat after the update, unless the chat has a newer message.
