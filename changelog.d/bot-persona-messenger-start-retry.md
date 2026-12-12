---
bump: patch
title: Customer bots keep their role, Messenger Pages recover after Meta errors, and smaller fixes
---
## vi
### Sửa lỗi
- **Bot chăm khách giữ đúng vai ngay tin đầu.** Bot Toàn quyền không còn chào khách bằng giọng Javis khi khách chỉ gửi "Xin chào" hay sticker.
- **Trang Messenger không còn điếc sau một lỗi của Meta.** Bot tự thử lại cho tới khi nghe được, và tin khách nhắn trong lúc chờ vẫn vào Hộp thư.
- **Phiên Claude đầy tự khôi phục.** Câu "Autocompact is thrashing" không còn gửi tới khách, Javis mở phiên mới từ lịch sử đã lưu.
- **Vài lỗi nhỏ khác.** Zalo và trình kết nối npm tự hết lỗi ETARGET, cảnh báo link file chỉ báo khi file thật sự không có và nói đúng ngôn ngữ giao diện, Antigravity biết lượt nào là của chủ.

## en
### Fixed
- **Customer bots keep their role from the first message.** A full-access bot no longer greets a customer as Javis when the customer only sends "Hello" or a sticker.
- **Messenger Pages no longer go deaf after a Meta error.** The bot keeps trying until it listens, and customer messages sent meanwhile still reach the inbox.
- **A full Claude session recovers.** "Autocompact is thrashing" no longer reaches customers, and Javis opens a new session from the saved history.
- **A few smaller fixes.** Zalo and npm connectors clear ETARGET by themselves, the file link warning fires only for files that really are missing and speaks the interface language, and Antigravity knows which turns are the owner's.
