---
bump: patch
title: Keep the model selected before the first chat message
---
## vi
### Sửa lỗi
- **Hội thoại mới hiện ngay model bạn chọn**, kể cả khi model mặc định đã hết lượt. Javis đợi lưu lựa chọn rồi mới gửi tin đầu. Khi bạn chưa chọn, Javis ưu tiên model còn dùng được mà bạn chọn nhiều nhất trong 30 hội thoại gần đây có chọn tay ở cùng bộ não. Các lần tự chuyển dự phòng không được tính.

## en
### Fixed
- **New chats show your model selection immediately**, even when the default model is out of quota. Javis saves your choice before sending the first message. Until you choose, it prefers the available model you picked most often in the last 30 chats with a manual selection in the same brain. Automatic fallbacks do not count.
