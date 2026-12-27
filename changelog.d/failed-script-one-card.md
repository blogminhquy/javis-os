---
bump: patch
title: A scheduled script that fails says why first, and keeps one card instead of one per run
---

## vi

### Cải thiện

- **Script theo lịch bị lỗi giờ nói nguyên nhân trước:** tin báo mở đầu bằng lý do, ví dụ "Script canh-don.py chạy lỗi: khóa shop hết hạn", và nói rõ lỗi nằm ở script chứ không phải Javis hỏng. Phần chi tiết kỹ thuật gấp lại bên dưới, bấm vào mới mở.
- **Lỗi lặp lại chỉ còn một thẻ trong chuông:** trước đây script chạy mỗi 10 phút mà lỗi thì cứ 10 phút lại thêm một tin. Giờ thẻ cũ tự ghi "8 lần, gần nhất 11:20". Khung chat và Telegram được báo một lần, rồi nhắc lại sau gần một ngày nếu vẫn lỗi. Lỗi đổi nguyên nhân, bạn vừa sửa script hoặc tự bấm chạy thì Javis báo ngay.
- Khi script chạy lại được, thẻ lỗi tự đổi thành "đã chạy lại được" và thôi nhắc.

## en

### Improved

- **A scheduled script that fails says why first:** the message opens with the reason, for example "Script watch.py failed: the shop key expired", and says the error is in the script, not in Javis. The technical details fold away underneath; press to open them.
- **A failure that repeats is one card in the bell:** a script running every 10 minutes used to add a message every 10 minutes. Now the card counts, "8 times, last at 11:20". The chat and Telegram hear it once, then again after almost a day if it still fails. A new reason, an edited script or a run you start yourself is told at once.
- When the script works again its card says so and stops asking.
