---
bump: minor
title: Send requested notices to a private assistant chat and separate schedule receipts
---
## vi
### Thêm mới
- **Báo cho trợ lý khác khi anh yêu cầu.** Trong chat của chủ trên dashboard, anh có thể gửi một thông báo ngay hoặc chọn trợ lý nhận kết quả của một lịch. Trợ lý đang làm việc vẫn giữ nguyên vai trò.

### Sửa lỗi
- **Biểu tượng GitHub ngừng nhấp nháy khi việc đã dừng.** Nếu CI vẫn lỗi sau lượt tự sửa, cuộc trò chuyện hiện cảnh báo cần xử lý.
- **Lịch nền không còn hiện trong cuộc trò chuyện khác.** Dòng xác nhận tạo lịch đi theo nơi tạo và hiển thị ngày giờ để phân biệt các lần kiểm tra cùng tên.

## en
### Added
- **Send a notice to another assistant on request.** From the owner's dashboard chat, send a notice now or choose a private assistant chat for a schedule's results. The assistant running the job stays the same.

### Fixed
- **The GitHub icon stops pulsing when work ends.** If CI still fails after a fix attempt, the chat shows a warning.
- **Background schedules stay out of unrelated chats.** Creation receipts follow the originating chat and show the date and time to distinguish checks with the same name.
