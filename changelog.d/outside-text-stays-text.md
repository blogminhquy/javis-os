---
bump: patch
title: Messages from outside are read as text only on Claude Code
---
## vi
### Bảo mật
- **Tin nhắn của khách chỉ được đọc như chữ.** Với bot chạy bằng Claude Code, một tin viết theo cú pháp riêng của Claude Code có thể khiến nó tự mở file trên máy chủ, dù bot không được cấp quyền đọc file. Nay điều đó không còn xảy ra. Nên cập nhật sớm nếu anh chị có bot trả lời khách bằng Claude Code.
- **Áp dụng cho mọi lượt ngoài khung chat của chính anh chị:** bot ở mọi mức quyền, webhook, lịch hẹn, vòng lặp và việc nền, kể cả khi việc nền báo kết quả vào khung chat. Tin anh chị tự gõ trong khung chat không đổi.

## en
### Security
- **A customer's message is only ever read as text.** For a bot on Claude Code, a message written in Claude Code's own syntax could make it open a file on the server by itself, although the bot had no right to read files. That no longer happens. Update soon if you have a bot answering customers on Claude Code.
- **It covers every turn outside your own chat:** bots at every permission level, webhooks, reminders, loops and background jobs, also when a job reports back into the chat. What you type in your own chat does not change.
