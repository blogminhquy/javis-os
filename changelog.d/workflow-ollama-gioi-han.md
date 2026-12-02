---
bump: patch
title: A restricted background workflow step of an agent on Ollama runs on Ollama, with only its own tools
---
## vi
### Sửa lỗi
- **Bước workflow chạy nền giới hạn công cụ của agent dùng Ollama giờ chạy đúng bằng Ollama.** Trước đây bước đó âm thầm chạy bằng Claude Code và bỏ mất model Ollama đã chọn. Nay bước chạy bằng Ollama (trên máy hoặc Ollama Cloud), chỉ thấy đúng các công cụ bước đó được cấp, không có lệnh máy. Ollama chưa cài hay không kết nối được thì bước báo lỗi rõ, không chuyển sang Claude Code.

## en
### Fixed
- **A restricted background workflow step of an agent on Ollama now really runs on Ollama.** It used to run on Claude Code without a word, dropping the chosen Ollama model. The step now runs on Ollama (local or Ollama Cloud) with only the tools the step grants and no shell. If Ollama is not set up or cannot be reached, the step fails with a clear error instead of moving to Claude Code.
