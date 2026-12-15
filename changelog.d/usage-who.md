---
bump: minor
title: "Usage records say which person, brain and conversation each model call was for"
---
## vi
### Thêm mới
- Mỗi lần gọi AI ghi vào sổ mức dùng giờ kèm người dùng (chủ máy hay tài khoản nào), Brain, cuộc trò chuyện và kênh. Việc nền (nhắc hẹn, loop, workflow từ webhook), lượt trên kênh ngoài, chatbot, nhóm và pulse ghi Brain nó chạy. Đây là nền để sau này chia mức dùng theo người và theo Brain.

### Sửa lỗi
- Chat của chủ máy trên Grok Build và Antigravity trước đây không ghi mức dùng nào, nên trang mức dùng thiếu hẳn hai bộ não này. Giờ mỗi lượt đều được ghi.
- Grok Build báo số token của một lượt hai lần (một dòng `usage`, rồi lặp lại ở `end`), nên lượt Grok trên kênh ngoài và chat của tài khoản bị đếm gấp đôi. Giờ mỗi lượt chỉ tính một lần.

## en
### Added
- Every model call in the usage ledger now records the person (the owner or which account), the brain, the conversation and the channel. Background work (reminders, loops, webhook workflows) and channel, chatbot, team and pulse turns record the brain they ran in. This is the base for splitting usage by person and by brain later.

### Fixed
- The owner's Grok Build and Antigravity chats never wrote any usage, so the usage page was missing those two engines entirely. Every turn is recorded now.
- Grok Build reports a turn's tokens twice (a `usage` line, then again on `end`), so Grok turns on outside channels and in accounts' chats were counted double. Each turn now counts once.
