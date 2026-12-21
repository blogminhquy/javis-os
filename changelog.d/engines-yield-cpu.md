---
bump: minor
title: The dashboard stays responsive while engines and background work are busy
---
## vi
### Cải thiện
- **Giao diện không còn chậm theo việc nền.** Trên máy ít nhân (VPS 2 nhân chẳng hạn), khi nhiều engine và việc nền cùng chạy thì mỗi cú bấm trên giao diện phải xếp hàng chờ CPU, có lúc mở hội thoại bị lỗi. Giờ các engine (Claude Code, Codex, Grok, Antigravity), lệnh máy chúng chạy và script hẹn giờ tự nhường CPU cho máy chủ web. Việc nền gần như không chậm đi, vì chúng chỉ nhường đúng lúc giao diện cần. Có tác dụng trên Linux và macOS, với các tiến trình khởi động sau khi cập nhật. Engine trả lời trong cuộc gọi thoại giữ nguyên ưu tiên.

## en
### Improved
- **The interface no longer slows down with background work.** On a machine with few cores (a 2-core VPS, say), many engines and background jobs running together made every click wait in line for the CPU, and a chat could fail to open. The engines (Claude Code, Codex, Grok, Antigravity), the shell commands they run and scheduled scripts now step back from the CPU in favour of the web server. Background work hardly slows down, since it only yields at the moment the interface needs the CPU. Works on Linux and macOS, for processes started after the update. The engine that answers in a voice call keeps its priority.
