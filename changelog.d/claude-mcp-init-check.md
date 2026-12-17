---
bump: patch
title: Say when Claude did not connect the Javis tools of a turn
---
## vi
### Cải thiện
- **Chat bằng Claude Code báo rõ khi lượt đó thiếu công cụ Javis.** Nếu Claude không nối được cổng công cụ (hub) hay công cụ plugin như Zalo, khung chat hiện một dòng nói đúng phần nào hỏng, thay vì để trợ lý chỉ nói "không có công cụ". Log máy chủ ghi một dòng `[claude mcp]` làm bằng chứng, và lượt sau mở tiến trình Claude mới.

## en
### Improved
- **Claude Code chats say when a turn has no Javis tools.** If Claude could not connect the tool hub or the plugin tools such as Zalo, the chat shows one line naming what failed, instead of the assistant only saying it has no tools. The server log gets a `[claude mcp]` line as evidence, and the next turn starts a new Claude process.
