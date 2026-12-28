---
bump: patch
title: ChatGPT Live calls try other ways to open when OpenAI answers 404
---
## vi
### Sửa lỗi
- **Gọi ChatGPT Live không còn kẹt ở lỗi 404.** Khi OpenAI không nhận cuộc gọi theo cách cũ, Javis tự thử thêm hai cách mở khác. Vẫn không được thì cuộc gọi chuyển ngay sang đường kế tiếp, và khoảng 30 phút sau Javis thử lại ChatGPT Live.
- **Lỗi cuộc gọi báo bằng câu dễ hiểu.** Màn hình không còn hiện địa chỉ và dãy mã dài của OpenAI.

## en
### Fixed
- **ChatGPT Live calls no longer get stuck on a 404.** When OpenAI does not accept the call the usual way, Javis tries two other ways to open it. If none works, the call moves to the next path at once, and about 30 minutes later Javis tries ChatGPT Live again.
- **Call errors are in plain words.** The screen no longer shows OpenAI's address and long codes.
