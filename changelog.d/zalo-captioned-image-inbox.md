---
bump: patch
title: Captioned Zalo images an agent sends always show in the Chatbot inbox
---
## vi
### Sửa lỗi
- **Ảnh kèm lời nhắn mà agent gửi qua Zalo không còn bị mất khỏi hộp thư Chatbot.** Trước đây, nếu trong 15 phút trước đó có một lần gửi ảnh hỏng hoặc chưa có hồi âm, vòng đọc Zalo coi ảnh kế tiếp của tài khoản là tiếng vọng của ảnh cũ và bỏ qua. Khách vẫn nhận được tin (ví dụ ảnh bill kèm chi tiết đơn), nhưng hộp thư không có dòng đó. Nay ảnh có lời nhắn luôn được ghi vào hộp thư, và một lần gửi ảnh hỏng không còn để lại bản ghi treo.

## en
### Fixed
- **Captioned images an agent sends over Zalo no longer go missing from the Chatbot inbox.** When an image send had failed or not yet echoed in the previous 15 minutes, the Zalo read loop took the account's next image for that image's echo and dropped it. The customer still got the message (for example a bill photo with the order details), but the inbox had no row for it. A captioned image is now always written to the inbox, and a failed image send no longer leaves a record behind.
