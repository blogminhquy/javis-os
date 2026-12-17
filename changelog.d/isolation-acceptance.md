---
bump: patch
title: Isolation acceptance suite for signed-in accounts, and the gaps it found
---
## vi
### Bảo mật
- **Tài khoản được cấp một bộ não con không còn thấy gì của bộ não chính, trừ khi được cấp cả bộ não chính.** Trước đây lượt chat của tài khoản đó vẫn nạp được skill của bộ não chính, tìm thấy chúng, và đọc được danh sách trợ lý, skill, quy trình của bộ não chính trong file chỉ mục của bộ não con. Nay skill, trợ lý, quy trình, trí nhớ chung và wiki của bộ não chính chỉ đến tay người được mở bộ não chính. Được cấp thì đọc được (chỉ đọc), bị thu lại thì dừng ngay ở lượt gọi kế tiếp.
- **Lượt chat của tài khoản chỉ dùng đúng bộ não của cuộc chat.** Khi Claude Code hay Antigravity gọi hub cho tài khoản đó, hub không còn nhận một bộ não khác ghi trong lời gọi, và không còn lấy bộ não chủ máy mở gần nhất khi lời gọi không ghi bộ não nào. Quyền mở bộ não được hỏi lại ở mỗi lời gọi.
- File chỉ mục `Javis/index.md` của bộ não con nay chỉ liệt kê đồ của chính nó, kèm một dòng chỉ sang chỉ mục của bộ não chính.

### Cải thiện
- Thêm bộ test nghiệm thu cách ly: một tài khoản thử đi qua mọi cửa (bộ công cụ của mọi bộ não AI, hub, lời nhắc hệ thống, khung chat, Telegram, Zalo, mọi đường web của chủ, trang plugin, việc chạy nền) và không lấy được gì ngoài bộ não được cấp.
- Danh sách skill tìm kiếm của bộ não con nay làm mới khi bộ não chính thêm hay sửa skill.

## en
### Security
- **An account given a sub brain no longer sees anything of its main brain unless it is given the main brain too.** Before, that account's chat turn could still load the main brain's skills, find them, and read the main brain's assistants, skills and workflows in the sub brain's index file. The main brain's skills, assistants, workflows, shared memory and wiki now reach only someone who may open the main brain. Given it, the account reads it (read only); taken back, it stops at the next call.
- **An account's chat turn uses only the brain its chat is in.** When Claude Code or Antigravity calls the hub for that account, the hub no longer takes another brain named in the call, and no longer falls back to the brain the owner opened last when the call names none. The brain grant is asked again at every call.
- A sub brain's `Javis/index.md` now lists only its own items, with one line pointing at the main brain's index.

### Improved
- Added an isolation acceptance suite: a test account walks every door (every engine's toolkit, the hub, the system prompt, the chat, Telegram, Zalo, every owner web route, plugin pages, background work) and gets nothing outside the brain it was given.
- A sub brain's skill search now refreshes when its main brain adds or changes a skill.
