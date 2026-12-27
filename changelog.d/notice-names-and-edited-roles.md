---
bump: patch
title: An edited assistant is followed at once in open chats, and one message can notify several assistants
---

## vi

### Sửa lỗi

- **Sửa trợ lý xong là có tác dụng ngay:** trước đây khách đang nhắn dở với bot **Toàn quyền** (chạy bằng Claude Code hoặc Antigravity) vẫn được trả lời theo luật cũ cho tới khi khởi động lại Javis. Giờ tin kế tiếp theo ngay luật mới, và bot vẫn nhớ cuộc trò chuyện. Khung chat của bạn với trợ lý cũng vậy.
- **Báo cho nhiều trợ lý cùng lúc:** "Gửi trực tiếp cho Mai và Lan: mai họp 9 giờ" giờ báo được cả hai. Trước đây người thứ hai luôn bị từ chối.
- Nói "nhắn trực tiếp Mai", "nói với Mai", hay chỉ gọi "Mai" khi trợ lý tên "Mai - Kế toán" đều được. Nội dung là câu hỏi cũng gửi được: "Nhắn cho Mai: đơn này xong chưa?"

## en

### Fixed

- **An edited assistant is followed at once:** a customer already chatting with a **Full access** bot (on Claude Code or Antigravity) kept getting answers by the old rules until Javis restarted. Now the next message follows the new rules, and the bot still remembers the conversation. Your own chats with an assistant do the same.
- **Notify several assistants at once:** "Tell Mai and Lan: we meet at 9" now reaches both. Before, the second one was always refused.
- Just "Mai" is enough for an assistant named "Mai - Accountant". The message can be a question: "Tell Mai: is this order done?"
