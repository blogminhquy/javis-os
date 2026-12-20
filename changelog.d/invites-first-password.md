---
bump: minor
title: Invite links and temporary passwords for people other than the owner
---
## vi
### Thêm mới
- **Link mời đặt mật khẩu.** Người được mời mở link, tự chọn mật khẩu rồi vào thẳng Javis; không ai khác biết mật khẩu đó. Link dùng một lần, hết hạn sau 7 ngày, và cũng dùng để đặt lại mật khẩu đã quên.
- **Mật khẩu tạm phải đổi ở lần đăng nhập đầu.** Đăng nhập bằng mật khẩu tạm thì Javis chỉ hiện màn "Đặt mật khẩu của bạn" cho tới khi người đó đặt mật khẩu riêng.
- **Thành viên tự đổi mật khẩu** ở mục Bảo mật của trang Tài khoản.

### Bảo mật
- Mã trong link mời nằm sau dấu `#` nên không bao giờ đi tới máy chủ hay nhật ký; kho chỉ lưu dạng băm, link gắn với đúng tài khoản lúc tạo, khoá tài khoản là thu hồi link, mọi lỗi trả cùng một câu và số lần thử bị giới hạn. Đổi mật khẩu xong thì các phiên đăng nhập khác của tài khoản đó tự thoát.

## en
### Added
- **Invite links to set a password.** The person opens the link, picks a password and goes straight into Javis; nobody else ever knows it. A link works once, runs out after 7 days, and also replaces a forgotten password.
- **Temporary passwords must be changed at the first sign-in.** Signing in with one shows only the "Set your password" screen until the person sets their own.
- **Members change their own password** in the Security section of their Account page.

### Security
- The code in an invite link sits after the `#`, so it never reaches the server or its logs; it is stored hashed, bound to the exact account it was made for, taken back when the account is locked, every failure gets the same answer and tries are limited. Setting a new password signs that account out everywhere else.
