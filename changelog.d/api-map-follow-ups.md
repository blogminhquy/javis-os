---
bump: patch
title: Custom API maps stay accurate after a refresh or a delete
---
## vi
### Sửa lỗi
- **Làm mới bản đồ API bỏ đúng dấu "bị cắt bớt".** File mô tả đọc lại đầy đủ thì thẻ không còn báo bản đồ bị cắt từ lần đọc trước.
- **Xoá kết nối API tuỳ chỉnh không để lại bản đồ sót.** Kể cả khi xoá lúc Javis còn đang đọc file mô tả của nó.
- **Lệnh ghi bị chặn không ăn vào trần 10 phút.** Một loop ở mức giới hạn thử ghi rồi bị chặn sẽ không còn làm script của bạn bị từ chối ghi trên cùng kết nối.

### Cải thiện
- **Thẻ nói rõ khi bạn tự đặt cách gửi key.** Menu kết nối hiện "Cách gửi key: bạn tự đặt" thay vì bỏ trống, và (i) ghi rõ API GraphQL cần Toàn quyền kể cả khi chỉ đọc.

## en
### Fixed
- **Refreshing an API map clears the "truncated" mark.** Once the description reads in full, the card no longer reports the map as cut from an earlier read.
- **Deleting a custom API connection leaves no map behind.** Even when it is deleted while Javis is still reading its description.
- **Refused writes no longer count toward the 10-minute cap.** A limited loop whose writes are refused no longer gets your own scripts refused on the same connection.

### Improved
- **The card says when you set the key format yourself.** The connection menu shows "Key format: set by you" instead of nothing, and the (i) notes that a GraphQL API needs Full access even to read.
