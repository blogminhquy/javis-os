---
bump: patch
title: Self-improvement link checks no longer reject the macOS temp folder
---
## vi
### Sửa lỗi
- **Kiểm tra đường tắt của bộ tự cải tiến không còn chặn nhầm thư mục tạm trên Mac.** macOS đặt thư mục tạm sau đường tắt hệ thống `/var`, nên mọi đường dẫn tạm bị từ chối và phiên kiểm định luôn hỏng trên Mac. Giờ chỉ đúng ba đường tắt gốc do macOS tạo (`/tmp`, `/var`, `/etc`) được cho qua; mọi đường tắt khác vẫn bị chặn như cũ.

## en
### Fixed
- **Self-improvement link checks no longer reject the macOS temp folder.** macOS keeps its temp folder behind the system `/var` link, so every temp path was rejected and the qualification session always failed on a Mac. Only the three top-level links macOS itself makes (`/tmp`, `/var`, `/etc`) now pass; every other link is still blocked.
