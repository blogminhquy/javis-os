---
bump: minor
title: "Usage records say which person, brain and conversation each model call was for"
---
## vi
### Thêm mới
- Mỗi lần gọi AI ghi vào sổ mức dùng giờ kèm người dùng (chủ máy hay tài khoản nào), Brain, cuộc trò chuyện và kênh. Việc nền (nhắc hẹn, loop, workflow từ webhook) ghi Brain nó chạy. Đây là nền để sau này chia mức dùng theo người và theo Brain.

### Sửa lỗi
- Chat của chủ máy trên Grok Build và Antigravity trước đây không ghi mức dùng nào, nên trang mức dùng thiếu hẳn hai bộ não này. Giờ mỗi lượt đều được ghi.

## en
### Added
- Every model call in the usage ledger now records the person (the owner or which account), the brain, the conversation and the channel. Background work (reminders, loops, webhook workflows) records the brain it ran in. This is the base for splitting usage by person and by brain later.

### Fixed
- The owner's Grok Build and Antigravity chats never wrote any usage, so the usage page was missing those two engines entirely. Every turn is recorded now.
