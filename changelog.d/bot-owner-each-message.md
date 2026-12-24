---
bump: patch
title: Group bots know who sent each message
---
## vi
### Sửa lỗi
- **Bot Toàn quyền nhận đúng chủ ở từng tin trong nhóm.** Trước đây bot chạy Claude Code hoặc Antigravity giữ nhãn người gửi của tin đầu tiên, nên người đã đặt làm Chủ bot vẫn có thể bị coi là người lạ.
### Cải thiện
- **Trong nhóm, bot thấy tên và ID người gửi của tin đang trả lời,** nên quy định ghi theo ID trong file Agent có tác dụng. Áp dụng cho Zalo, Telegram, Slack, Discord và Lark.

## en
### Fixed
- **A full-access bot recognizes its owner on every message in a group.** A bot on Claude Code or Antigravity used to keep the sender label of the first message, so a person set as bot owner could still be treated as a stranger.
### Improved
- **In a group, the bot sees the name and ID of the person it is answering,** so rules written by ID in the Agent file work. Applies to Zalo, Telegram, Slack, Discord and Lark.
