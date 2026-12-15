---
bump: patch
title: "Pairing notices ring once a day per chat, and the Zalo bot sends nothing to unlisted chats"
---
## vi
### Bảo mật
- Bot Zalo của chủ máy không còn gửi kết quả việc nền tới một chat ngoài danh sách được phép khi danh sách trống, giống bot Telegram.

### Sửa lỗi
- Một người lạ cứ nhắn bot Telegram (kể cả sau khi chủ bấm Bỏ qua) chỉ làm chuông kêu một lần mỗi ngày, thay vì mỗi lần một mã mới.
- Tài liệu bot Zalo không còn nói bot Telegram để trống danh sách là ai cũng dùng được.

## en
### Security
- The owner's Zalo bot no longer sends background results to a chat outside its allowed list while the list is empty, the same as the Telegram bot.

### Fixed
- A stranger who keeps messaging the Telegram bot (even after the owner presses Skip) rings the bell once a day, instead of once for every new code.
- The Zalo bot docs no longer say an empty Telegram list lets anyone in.
