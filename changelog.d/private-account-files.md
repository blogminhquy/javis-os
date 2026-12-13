---
bump: patch
title: Protect account files and keep local settings copies out of Docker builds
---
## vi
### Bảo mật
- Bản dựng Docker cục bộ và Git bỏ qua cả bản sao dự phòng, bản lỗi và tệp tạm của cấu hình. Trên hệ thống hỗ trợ quyền POSIX, Javis tạo tệp tài khoản và nhật ký bảo mật chỉ cho chủ sở hữu đọc và ghi.
- Nhật ký xác thực chỉ lưu tiền tố của chuỗi đúng định dạng khóa Javis. Lịch sử bảo mật vẫn hiển thị các sự kiện còn nguyên khi một dòng bị hỏng.

## en
### Security
- Local Docker builds and Git exclude settings backups, recovery copies and temporary files. On POSIX file systems, Javis creates account files and security logs with owner-only access.
- The authentication log keeps a prefix only for values matching the Javis key format. Security history still shows intact events when one line is damaged.
