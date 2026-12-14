---
bump: patch
title: Loading plugins for a bot turn no longer holds every other chat
---
## vi
### Sửa lỗi
- **Lượt trả lời đầu tiên của bot sau khi khởi động không còn làm khựng các bot và kênh khác.** Việc nạp plugin (khoảng 0,3 giây) trước đây chạy chặn cả Javis, nay chạy ở nền.

## en
### Fixed
- **A bot's first reply after a restart no longer stalls the other bots and channels.** Loading the plugins (about 0.3 s) used to hold all of Javis; it now runs in the background.
