---
bump: patch
title: The browser no longer offers the saved password on search boxes or fills it into key boxes
---
## vi
### Sửa lỗi
- **Ô tìm kiếm không còn bị trình duyệt tưởng là ô đăng nhập.** Trước đây Chrome (nhất là trên điện thoại) hiện bảng "Sử dụng mật khẩu đã lưu?" khi bấm vào ô tìm kiếm, và chọn Tiếp tục thì nó điền mật khẩu Javis vào cả các ô dán API key, token. Giờ ô đăng nhập của Javis nằm riêng một khung, còn ô key, token là ô che chữ thường, nên trình duyệt chỉ gợi ý mật khẩu ở đúng màn đăng nhập và đổi mật khẩu. Giao diện không đổi.

## en
### Fixed
- **Search boxes are no longer taken for a sign-in box.** Chrome, on phones above all, showed "Use saved password?" when you tapped a search box, and accepting it filled the Javis password into API key and token boxes too. Javis's sign-in boxes now sit in a form of their own and key or token boxes are masked text, so the browser offers the password only on the sign-in and change-password screens. Nothing looks different.
