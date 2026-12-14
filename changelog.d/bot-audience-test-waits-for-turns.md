---
bump: patch
title: The bot audience test no longer fails at random on a busy machine
---
## vi
### Sửa lỗi
- **Nội bộ: bài test về đối tượng bot được trả lời không còn đỏ ngẫu nhiên khi máy bận.** Bài test chờ một khoảng cố định rồi kiểm tra ngay, nên lúc máy chậm câu trả lời của bot về trễ và làm đỏ cả bước sau. Giờ nó chờ đúng lúc bot xử lý xong từng tin. Bot trong ứng dụng không đổi gì.

## en
### Fixed
- **Internal: the test of who a bot may answer no longer fails at random on a busy machine.** It waited a fixed time and then checked, so on a slow machine the bot's reply arrived late and failed the next step too. It now waits until the bot has finished each message. The bot in the app is unchanged.
