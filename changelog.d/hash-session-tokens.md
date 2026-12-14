---
bump: patch
title: Sign-in sessions are stored as hashes, not as the tokens themselves
---
## vi
### Bảo mật
- **Mã phiên đăng nhập không còn nằm nguyên văn trên đĩa.** Javis giờ chỉ lưu bản băm của mã phiên, nên ai đọc được file phiên cũng không dùng nó để đăng nhập thành bạn được.
- **Bạn không bị đăng xuất khi cập nhật.** File phiên cũ tự chuyển sang dạng mới ngay lúc Javis khởi động. Nếu hạ về một bản cũ hơn thì mọi thiết bị phải đăng nhập lại một lần.

## en
### Security
- **Sign-in tokens no longer sit on disk as they are.** Javis now stores only a hash of each session token, so reading the session file is not enough to sign in as you.
- **Updating does not sign you out.** The old session file is converted as soon as Javis starts. Going back to an older version signs every device out once.
