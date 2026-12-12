---
bump: minor
title: Assistants keep only lessons backed by evidence, and child processes no longer inherit Javis's secrets
---
## vi
### Cải thiện
- **Trợ lý chỉ ghi nhớ bài học có bằng chứng.** Mỗi bài học giờ nói rõ ba thứ: gặp tình huống nào, làm gì, và lượt chạy vừa rồi thấy gì chứng minh điều đó. Bài học kiểu đoán mò, không có bằng chứng thì bị bỏ, không lọt vào bộ nhớ.
- **Bài học đúng nhiều lần không bị nhân bản.** Cùng tình huống và cách làm thì tính là một bài học, dù bằng chứng mỗi lần khác nhau. Trong file bộ nhớ của trợ lý (workflow, việc chạy nền), bài học gặp lại còn được đưa lên đầu kèm bằng chứng mới, nên không bị bài học mới đẩy ra khỏi danh sách.

### Bảo mật
- **Mật khẩu admin và token của Javis không còn lọt sang công cụ bên ngoài.** MCP chạy trên máy, Claude Code, Codex, Grok và Antigravity không còn thấy các biến bí mật của Javis, nên không vô tình in chúng ra khi gỡ lỗi. MCP bên thứ ba cũng không nhận khoá API nào từ máy chủ, trừ khoá bạn đặt riêng cho kết nối đó.

## en
### Improved
- **Assistants only remember lessons backed by evidence.** Each lesson now states three things: the situation, what to do, and what the run just showed that supports it. A guess with no evidence is dropped and never reaches memory.
- **A lesson that keeps proving true is not stored twice.** The same situation and action count as one lesson, whatever the evidence each time. In an assistant's memory file (workflows, background work), a lesson seen again also moves to the top with its new evidence, so newer ones do not push it out.

### Security
- **The admin password and Javis's tokens no longer reach outside tools.** Local MCP servers, Claude Code, Codex, Grok and Antigravity no longer see Javis's secret variables, so they cannot print them by accident while debugging. Third-party MCP servers also get no API key from the server's environment, except the keys you set for that connection.
