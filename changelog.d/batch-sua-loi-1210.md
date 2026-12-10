---
bump: patch
title: Docker umask, bot lead-in lines, Pancake chats, long Google files and channel files fixed
---
## vi
### Sửa lỗi
- **Container Docker không còn khởi động lại mãi khi máy dựng clone mã với umask 077.** Mã nguồn trong image giờ luôn đọc được cho người dùng chạy Javis (#2251).
- **Bot trả lời khách không còn gửi kèm câu kiểu "Để em kiểm tra..." mà model viết trước khi tra cứu.** Khách chỉ nhận câu trả lời thật (#2255).
- **Bot gắn kênh Pancake (TikTok, Facebook...) giờ bật được "A.I. ở đây" cho từng cuộc chat** và trả lời đúng người đã chọn (#2256).
- **Trò chuyện qua Telegram bằng Antigravity hay Grok giờ nhận được tin thoại và ảnh Javis tạo ra**, và tin thoại đọc theo tốc độ đã lưu trong cài đặt (#2220).
- **Bật Claude in Chrome giữa chừng thì cuộc trò chuyện đang mở trên Claude Code dùng được trình duyệt ngay ở tin nhắn sau**, không phải mở cuộc mới (#2252).
- **Máy chỉ cài Edge giờ dùng được trình duyệt cho Playwright**, không còn báo thiếu Chrome. Cảm ơn @tranminhmanh (PR 2254).

### Cải thiện
- **Bot đọc được Google Sheet, Google Doc dài tới 500.000 ký tự**, và thẻ bot báo khi một tài liệu vẫn dài quá bị cắt bớt (#2250).

## en
### Fixed
- **The Docker container no longer crash-loops when the build host clones with umask 077.** The source tree in the image is always readable for the user Javis runs as (#2251).
- **Customer bots no longer send the "let me check..." line the model writes before using a tool.** The customer gets only the real answer (#2255).
- **Bots on a Pancake channel (TikTok, Facebook and others) can now be switched on for a single chat** and answer the people you picked (#2256).
- **Telegram chats on Antigravity or Grok now receive the voice notes and images Javis makes**, and voice notes follow the speaking rate saved in settings (#2220).
- **Turning on Claude in Chrome now takes effect from the next message of an open Claude Code chat**, without starting a new conversation (#2252).
- **A machine with only Edge installed now gets a working browser for Playwright** instead of a missing-Chrome error. Thanks @tranminhmanh (PR 2254).

### Improved
- **Bots now read linked Google Sheets and Docs up to 500,000 characters**, and the bot card warns you when a document is still too long and gets cut (#2250).
