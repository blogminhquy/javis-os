---
bump: patch
title: Bots on Antigravity keep answering when their role says to read a file
---
## vi
### Sửa lỗi
- **Bot chạy Antigravity bớt im lặng vì lỗi `read_file`.** Vai trò dặn đọc file thì bot được chỉ rõ công cụ của Javis cần dùng. Model mở file trong thư mục trống của nó, hay mở mô tả công cụ Javis của chính bot, thì lượt vẫn chạy tiếp. Bot vẫn không đọc được file nào ngoài quyền.
- **Thông báo lỗi chỉ đúng chỗ cần sửa** với bot có công cụ, thay vì khuyên chỉ trả lời từ tài liệu.

## en
### Fixed
- **Bots on Antigravity go silent less often over `read_file`.** When the role says to read a file, the bot is told which Javis tool to use. If the model opens a file in its own empty folder, or the description of the bot's own Javis tools, the turn goes on. The bot still cannot read any file beyond its access.
- **The error notice points to the right fix** for a bot that has tools, instead of advising it to answer only from documents.
