---
bump: minor
title: Accounts other than the owner chat in a confined lane
---

## vi

### Thêm mới

- Tài khoản đã đăng nhập mà không phải chủ giờ chat được trên khung chat, trong một làn riêng bị nhốt: không lệnh máy, không đọc ghi file trực tiếp, chỉ công cụ qua trung tâm kết nối theo đúng quyền chủ cấp. Mỗi tài khoản chỉ thấy cuộc trò chuyện và lượt đang chạy của chính mình.
- Chỉ mở brain nằm trong danh sách và được cấp cho tài khoản đó (kể cả brain mặc định). Bộ não chủ chọn nào cũng chạy được, mỗi cái bị siết trên chính đường của nó; riêng Grok Build chạy không công cụ.

### Bảo mật

- Claude Code và Antigravity của lượt tài khoản khác chỉ cầm khoá riêng của lượt, không cầm khoá chung của máy.
- Tài khoản khác không ghi được vào bộ nhớ, skill, agent, workflow và các file chỉ dẫn như CLAUDE.md, CLAUDE.local.md, AGENTS.md của brain, vì lượt của chủ nạp các file đó như chỉ dẫn. Tự học, nhắc lại chat cũ và công cụ chat cho AI bên ngoài cũng bỏ qua cuộc trò chuyện của tài khoản khác.
- Lượt của tài khoản khác luôn nhận danh sách công cụ kiểu chatbot ở hub, dù nơi gọi truyền gì: không terminal, không ghi vào thư mục chứa mã chạy (plugins, vòng lặp, .git, .claude).
- Lỗi của bộ não chính không hiện cho tài khoản khác, vì có thể nêu khoá hay gói của chủ.

### Cải thiện

- Junction Windows trên Python 3.10, 3.11 được nhận là brain liên kết (trước đây bị chặn nhầm).

## en

### Added

- A signed-in account that is not the owner can now chat in its own confined lane: no shell, no direct file access, only hub tools within the access the owner granted. Each account sees only its own chats and running turns.
- It opens only a brain of the list that is granted to it (the default brain too). Every model the owner picks runs, each held on its own path; Grok Build runs with no tools.

### Security

- Claude Code and Antigravity in such a turn hold only that turn's key, never the install's hub token.
- Such an account cannot write a brain's memory, skills, agents, workflows or instruction files such as CLAUDE.md, CLAUDE.local.md and AGENTS.md, which the owner's own turns load as instructions. Self-learning, chat recall and the outside AI's chat tools skip such an account's chats too.
- The hub always gives such a turn a customer bot's tool list, whatever its caller passed: no terminal, no writes into folders that hold code that runs (plugins, loops, .git, .claude).
- The main model's own errors are not shown to such an account, as they can name the owner's keys or plans.

### Improved

- A Windows junction is recognized as a linked brain on Python 3.10 and 3.11 (it was wrongly refused).
