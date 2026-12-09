---
bump: patch
title: The lock breaker also holds ChatGPT dictation, image vision, image generation and ChatGPT Live
---
## vi
### Sửa lỗi
- **Thẻ ChatGPT bị tạm ngắt vì khoá thì các đường gọi thẳng gói ChatGPT cũng dừng.** Đọc chữ từ giọng nói, xem ảnh, tạo ảnh và cuộc gọi ChatGPT Live trước đây vẫn gọi tài khoản 1 hoặc chính tài khoản bị khoá. Nay khi thẻ đang ngắt, các đường này không gọi tài khoản nào của thẻ: giọng nói chuyển sang tai nghe khác, cuộc gọi chuyển sang đường khác, còn xem ảnh và tạo ảnh báo rõ thẻ đang tạm ngắt. Thẻ cài đặt cuộc gọi cũng nói đúng lý do thay vì báo gói hết lượt.
- **Tài khoản ChatGPT bị khoá được nhận ra ở mọi đường.** Lỗi khoá gặp khi đọc chữ từ giọng nói, xem ảnh, tạo ảnh hay trong cuộc gọi cũng ngắt thẻ và báo chuông một lần, như khi gặp trong chat.

## en
### Fixed
- **A ChatGPT card paused after a lock now also stops the paths that call the ChatGPT plan directly.** Dictation, image vision, image generation and ChatGPT Live calls used to keep calling account 1 or the locked account itself. While the card is paused these paths now call no account of it: dictation moves to another ear, a call takes another path, and image vision and image generation say plainly that the card is paused. The call settings card also gives the real reason instead of saying the plan is out of quota.
- **A locked ChatGPT account is recognised on every path.** A lock met during dictation, image vision, image generation or a call now pauses the card and rings the bell once, as it does in chat.
