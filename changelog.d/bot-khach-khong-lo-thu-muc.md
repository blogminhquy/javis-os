---
bump: patch
title: Customer bots on Claude Code no longer answer as the owner's coding assistant or show the server's folders
---
## vi
### Sửa lỗi
- **Bot chăm khách chạy Claude Code không còn trả lời như trợ lý lập trình.** Lượt của bot giờ chạy trong một thư mục trống riêng, không nạp CLAUDE.md hay cài đặt của chủ, và tin của khách luôn kèm nhãn "[Tin nhắn của khách]". Trước đây, ở tin đầu chỉ có sticker hay vài chữ ngắn, bot có thể hỏi lại khách "muốn mình làm gì trong thư mục E:\JAVIS-OS".

### Bảo mật
- **Câu trả lời có đường dẫn thư mục của máy chủ không bao giờ tới tay khách.** Javis giữ lại câu đó, không gửi, và báo chủ ở chuông thông báo. Đường dẫn trên máy của chính khách (ví dụ C:\Users) vẫn gửi bình thường.

## en
### Fixed
- **Customer bots on Claude Code no longer answer like a coding assistant.** A bot's turn now runs in an empty folder of its own, loads none of the owner's CLAUDE.md or settings, and the customer's words always come labelled "[Customer message]". Before, a first message of just a sticker or a short word could get "what do you want me to do in E:\JAVIS-OS?".

### Security
- **An answer naming one of the server's folders never reaches a customer.** Javis holds it back and tells the owner in the bell. A path on the customer's own computer (such as C:\Users) still goes out.
