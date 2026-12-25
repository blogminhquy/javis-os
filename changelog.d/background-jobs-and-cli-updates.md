---
bump: patch
title: Background jobs finish on Antigravity, CLI updates check themselves, the server no longer freezes on uvloop
---
## vi
### Sửa lỗi
- **Việc nền trên Antigravity không còn kết thúc trắng tay.** Khi một bước không được phép làm lượt dừng giữa chừng, Javis nhắc lại một lần để làm nốt. Vẫn không xong thì báo rõ bước nào bị chặn.
- **Máy chủ không còn treo cứng khi mở tiến trình con** trên Linux và Mac, và `agy` không tự thay chính nó giữa lúc đang dùng.
- **Cập nhật Codex và Antigravity kiểm luôn bản vừa cài.** Bản mới không chạy được thì Javis cài lại hoặc trả bản cũ về, và nói đúng lỗi. Codex cài bằng npm trên Mac chip Apple cập nhật được.
- **Lịch được dặn im lặng thì im lặng thật**, việc đã xong không bị chặn nhầm vì chữ "chưa đạt" nói về dữ liệu, và nhờ Javis báo cho một cộng sự từ khung chat đã chạy.

## en
### Fixed
- **Background jobs on Antigravity no longer end empty.** When a step that is not allowed stops the turn, Javis asks once more so the job gets finished. If it still fails, you see which step was refused.
- **The server no longer freezes when it starts a child process** on Linux and Mac, and `agy` no longer replaces itself while it is in use.
- **Codex and Antigravity updates check the copy they just installed.** One that cannot run is installed again or replaced by the old copy, with the real error shown. Codex installed with npm on Apple Silicon updates again.
- **A schedule told to stay silent stays silent**, a finished job is no longer blocked because its data is "not good enough", and asking Javis in chat to notify an assistant works.
