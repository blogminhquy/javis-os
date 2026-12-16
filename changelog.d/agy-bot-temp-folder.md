---
bump: patch
title: Antigravity turns of bots and accounts no longer reach the shared temp folder
---
## vi
### Bảo mật
- **Lượt Antigravity của chatbot và của tài khoản khác chủ không còn đọc ghi được thư mục tạm chung của máy.** Đo trên máy thật cho thấy Antigravity tự xin quyền trước mọi việc ngoài thư mục làm việc của nó, trừ thư mục tạm của hệ thống. Giờ mỗi lượt có thư mục tạm riêng nằm trong thư mục trống của chính lượt đó, nên agy không chạm được gì bên ngoài mà không bị Javis từ chối.
- **Bộ test cách ly bot Antigravity giờ chạy thật trên CI.** Trước đây file test thiếu đoạn chạy nên CI báo xanh mà không kiểm gì.

## en
### Security
- **Antigravity turns of chatbots and of accounts other than the owner no longer read or write the machine's shared temp folder.** Measured on a real machine: Antigravity asks permission before anything outside its working folder, except the system temp folder. Each turn now gets its own temp folder inside its own empty folder, so agy reaches nothing outside without Javis refusing it.
- **The Antigravity bot isolation tests now really run in CI.** The file had no runner, so CI reported it green without checking anything.
