---
bump: minor
title: Fall back to Gemini via Antigravity CLI when ChatGPT is unavailable for image generation
---
## vi
### Cải thiện
- **Tạo ảnh tự chuyển sang Gemini khi chưa có ChatGPT.** Nếu chưa đăng nhập ChatGPT hoặc gói ChatGPT hết hạn mức, công cụ tạo ảnh sẽ tự dùng Gemini qua Antigravity CLI (`agy`) có sẵn trên máy mà không cần API key.

## en
### Improved
- **Image generation falls back to Gemini when ChatGPT is unavailable.** If ChatGPT is not connected or hits its quota limit, the image tool automatically uses Gemini through the local Antigravity CLI (`agy`) without requiring an API key.
