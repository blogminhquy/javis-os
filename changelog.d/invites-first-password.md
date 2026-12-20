---
bump: minor
title: Invite links and temporary passwords for people other than the owner
---
## vi
### Thêm mới
- **Link mời đặt mật khẩu.** Người được mời mở link, tự chọn mật khẩu rồi vào thẳng Javis; không ai khác biết mật khẩu đó. Link dùng một lần, hết hạn sau 7 ngày, và cũng dùng để đặt lại mật khẩu đã quên.
- **Mật khẩu tạm phải đổi ở lần đăng nhập đầu.** Đăng nhập bằng mật khẩu tạm thì Javis chỉ hiện màn "Đặt mật khẩu của bạn" cho tới khi người đó đặt mật khẩu riêng.

### Bảo mật
- Link mời chỉ lưu dạng băm, gắn với đúng tài khoản lúc tạo, mọi lỗi trả cùng một câu và bị giới hạn số lần thử. Đổi mật khẩu xong thì các phiên đăng nhập khác của tài khoản đó tự thoát.

## en
### Added
- **Invite links to set a password.** The person opens the link, picks a password and goes straight into Javis; nobody else ever knows it. A link works once, runs out after 7 days, and also replaces a forgotten password.
- **Temporary passwords must be changed at the first sign-in.** Signing in with one shows only the "Set your password" screen until the person sets their own.

### Security
- Invite links are stored hashed, bound to the exact account they were made for, answer every failure the same way and limit how often they can be tried. Setting a new password signs that account out everywhere else.
