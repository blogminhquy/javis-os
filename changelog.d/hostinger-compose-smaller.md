---
bump: patch
title: The Hostinger compose file is a quarter smaller, so hPanel accepts it with room for edits
---
## vi
### Sửa lỗi
- **Cài trên Hostinger không còn bị chặn vì vượt 32.768 ký tự:** file compose cho Docker Manager gọn hơn một phần tư (rút bớt ghi chú, thiết lập giữ nguyên), nên hPanel nhận được kể cả khi bạn sửa thêm tên miền trong khung soạn. Dự án tạo từ bản cũ: vào Docker Manager, Compose, URL, dán lại link cài và Deploy với cùng tên dự án, dữ liệu vẫn giữ nguyên.

## en
### Fixed
- **Installing on Hostinger is no longer blocked at 32,768 characters:** the compose file for Docker Manager is a quarter smaller (shorter comments, same settings), so hPanel accepts it even after you add a domain in its editor. A project made from an older file: in Docker Manager, Compose, URL, paste the install link again and Deploy under the same project name; your data stays.
