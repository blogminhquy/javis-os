---
bump: patch
title: Gated team steps can no longer plant a git repository that runs code
---
## vi
### Sửa lỗi
- **Chặn trợ lý tự dựng kho git để chạy lệnh.** Trong nhóm cần duyệt, trợ lý muốn ghi file tên HEAD thì phải xin duyệt, vì git coi thư mục có file này là một kho và có thể chạy lệnh từ cấu hình của nó. Lệnh có gán biến ở đầu hay gọi chương trình bằng đường dẫn cũng không còn được tính là chỉ đọc.

## en
### Fixed
- **Assistants can no longer plant a git repository to run commands.** In a team that needs approval, writing a file named HEAD now asks for approval, because git treats a folder holding it as a repository and can run commands from its config. A command that starts with a variable assignment or names its program by path no longer counts as read-only either.
