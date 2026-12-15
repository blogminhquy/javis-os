---
bump: minor
title: Accounts other than the owner only read a brain unless given writing
---

## vi

### Bảo mật

- Tài khoản không phải chủ giờ chỉ được đọc brain được cấp. Ghi là quyền riêng do phần quản lý người dùng cấp (ví dụ cho Admin, hoặc cho brain riêng của từng người), hỏi lại ở mỗi lần ghi nên thu hồi có hiệu lực ngay.

### Cải thiện

- Khi brain chỉ được đọc, Javis nói rõ với người đó và đưa nội dung vào câu trả lời thay vì thử ghi file.

## en

### Security

- An account other than the owner now only reads a brain it was granted. Writing is a grant of its own from user management (for example for an admin, or for a person's own brain), asked again at every write so taking it back holds at once.

### Improved

- When a brain is read-only for that person, Javis says so and puts the content in its answer instead of trying to write a file.
