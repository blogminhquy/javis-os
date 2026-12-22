---
bump: patch
title: Tighter limits on what people outside the owner's account can reach
---
## vi
### Bảo mật
- **Kênh Admin trên Slack, WhatsApp, Discord và Lark kiểm người gửi trước mọi thứ khác.** Người chưa được cho phép chỉ nhận mã ghép nối, dù họ gửi tin nhắn, lệnh hay file. Ai đã được phép thì dùng như cũ.
- **Bot chăm khách và người phán xử nhóm chạy bằng Grok Build không dùng công cụ riêng của Grok nữa.** Bot vẫn trả lời bằng đúng model bạn chọn. Nếu model của bot cố dùng công cụ hai lần liền, bạn nhận thông báo kèm cách sửa.
- **Bản xem trước file HTML chỉ lấy ảnh, kiểu chữ, kiểu dáng và mã của chính trang đó trong brain.** Trang người khác gửi vào mục inbox được xem không kèm file nào khác, trang nằm ngoài brain chỉ lấy file trong thư mục của nó.
- **Mỗi cuộc trò chuyện chỉ dọn đúng thư mục của nó khi bị xoá.**
- **Hướng dẫn cài bằng Docker nói đúng cách giữ quyền chủ.** Hãy đặt sẵn mật khẩu quản trị, hoặc tạo tài khoản ngay sau khi cài.

## en
### Security
- **The Admin channels on Slack, WhatsApp, Discord and Lark check the sender before anything else.** Someone not allowed yet only gets a pairing code, whether they send a message, a command or a file. People already allowed notice no change.
- **Customer bots and the group judge on Grok Build no longer use Grok's own tools.** The bot still answers on the model you picked. If a bot's model reaches for a tool twice in a row, you get a notice with what to change.
- **The HTML preview only takes in the page's own images, fonts, styles and scripts from the brain.** A page someone sent into inbox is shown without any other file, and a page outside the brain only takes in files from its own folder.
- **Deleting a chat only clears that chat's own folder.**
- **The Docker install notes now say how to keep the owner account yours.** Set the admin password in advance, or create the account right after installing.
