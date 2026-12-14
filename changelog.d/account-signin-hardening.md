---
bump: patch
title: Sign-in for other accounts is harder to abuse and their store is safer on disk
---

## vi

### Bảo mật

- Đếm lần đăng nhập sai theo từng tên gõ vào: một tài khoản đăng nhập đúng chỉ xoá phần sai của chính nó, không xoá lần đoán mật khẩu của người khác từ cùng địa chỉ.
- Phiên của tài khoản khác lưu luôn tên tài khoản cùng phiên, nên đổi hay mất tệp phụ không biến phiên đó thành phiên của chủ.
- Tên tài khoản không hợp lệ bị từ chối khi tạo phiên hay khoá API, và một phiên hay khoá đã lưu với tên hỏng không còn dùng được.
- Kho tài khoản đổi tên thành `.accounts.json`, nằm trong danh sách tệp mà các bộ máy không được đụng tới và không đi vào git hay ảnh Docker.
- Kho tài khoản ghi trọn một lần; khi tệp hỏng không đọc được thì không ai đăng nhập được bằng tài khoản phụ và mọi thay đổi bị chặn, thay vì mở cửa.
- Đăng nhập sai tên hay sai mật khẩu mất cùng một khoảng thời gian.

## en

### Security

- Failed sign-ins are counted per typed name: an account that signs in correctly only clears its own mistakes, not someone else's password guesses from the same address.
- A session of another account stores its account with it, so a changed or lost side file cannot turn it into an owner session.
- An invalid account id is refused when creating a session or API token, and a session or token stored with a broken id no longer works.
- The account store is renamed to `.accounts.json`, is on the list of files the engines may not touch, and stays out of git and the Docker image.
- The account store is written in one step; when the file cannot be read, nobody can sign in with a secondary account and every change is refused, instead of failing open.
- A wrong name and a wrong password take the same time to answer.
