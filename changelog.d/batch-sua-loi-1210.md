---
bump: patch
title: Docker umask, bot lead-in lines and the Edge browser channel fixed
---
## vi
### Sửa lỗi
- **Container Docker không còn khởi động lại mãi khi máy dựng clone mã với umask 077.** Mã nguồn trong image giờ luôn đọc được cho người dùng chạy Javis (#2251).
- **Bot trả lời khách không còn gửi kèm câu kiểu "Để em kiểm tra..." mà model viết trước khi tra cứu.** Khách chỉ nhận câu trả lời thật (#2255).
- **Máy chỉ cài Edge giờ dùng được trình duyệt cho Playwright**, không còn báo thiếu Chrome. Cảm ơn @tranminhmanh (PR 2254).

## en
### Fixed
- **The Docker container no longer crash-loops when the build host clones with umask 077.** The source tree in the image is always readable for the user Javis runs as (#2251).
- **Customer bots no longer send the "let me check..." line the model writes before using a tool.** The customer gets only the real answer (#2255).
- **A machine with only Edge installed now gets a working browser for Playwright** instead of a missing-Chrome error. Thanks @tranminhmanh (PR 2254).
