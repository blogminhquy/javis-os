---
bump: patch
title: Prevent cached Zalo reads from blocking outgoing messages
---
## vi
### Sửa lỗi
- **Đọc lịch sử Zalo đã lưu không còn làm gián đoạn việc gửi tin xác nhận đơn hàng.** Việc đọc lịch sử đã lưu và gửi tin có giới hạn tần suất riêng.

## en
### Fixed
- **Reading cached Zalo history no longer blocks order confirmations.** Cached reads and outgoing messages now have separate rate limits.
