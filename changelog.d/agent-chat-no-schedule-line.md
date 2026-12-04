---
bump: patch
title: A partner's own chat no longer shows the "Created ... · Undo" change line
---
## vi
### Sửa lỗi
- **Khung chat với cộng sự không còn hiện dòng báo thay đổi kiểu "Đã tạo lịch · Hoàn tác".** Dòng này đôi khi hiện cả lịch do việc khác tạo ra trong lúc đang chat (ví dụ nhắc thanh toán đơn POSCake), trong khi việc tạo ra lịch đã tự báo ở chỗ của nó. Các thay đổi vẫn được ghi nhận bình thường (lịch vẫn nằm ở trang Việc), chỉ không hiện dòng này trong chat với cộng sự. Chat với Javis vẫn giữ dòng này như cũ.

## en
### Fixed
- **A chat with a partner no longer shows change lines like "Created schedule · Undo".** The line sometimes showed schedules other work made during the chat (a POSCake payment reminder, for example), while that work already reports them where it runs. The changes themselves still happen as before (the schedule is still on the Tasks page); only the line is gone from partner chats. Chats with Javis keep the line.
