---
bump: patch
title: Each account gets its own notification bell
---

## vi

### Cải thiện

- Mỗi tài khoản có hộp chuông riêng. Thông báo, số chưa đọc, đánh dấu đã đọc và xoá chỉ tác động lên thông báo của chính tài khoản đang đăng nhập. Máy chỉ có một chủ thì mọi thứ vẫn như cũ.
- Thông báo đẩy về điện thoại chỉ reo trên thiết bị của đúng tài khoản nhận. Thiết bị đăng ký lúc chưa bật đăng nhập vẫn là của chủ.
- Kết quả việc chạy nền của một tài khoản khác chủ chỉ về lại đúng người đó: khung chat của họ, kênh ngoài họ đã hỏi, và hộp chuông của họ. Không vào Javis Core, không gửi sang Telegram của chủ.

### Bảo mật

- Một tài khoản không đọc, không đánh dấu, không xoá được thông báo của tài khoản khác, kể cả khi biết mã của thông báo đó. Cũng không gỡ được thiết bị nhận thông báo của người khác.

## en

### Improved

- Each account has its own bell. Notices, the unread count, mark as read and delete only touch the notices of the account that is signed in. An install with one owner behaves exactly as before.
- A push notification rings only on the devices of the account it is for. A device registered before sign-in was turned on stays the owner's.
- The result of background work for an account other than the owner goes back to that person only: their chat, the outside channel they asked from, and their bell. Never into Javis Core, never to the owner's Telegram.

### Security

- One account cannot read, mark or delete another account's notices, even with the id of the notice. Nor can it remove another person's notification device.
