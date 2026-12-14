---
bump: patch
title: Chat history opens fast no matter how many chats the store holds
---
## vi
### Cải thiện
- **Cột Lịch sử mở nhanh dù kho chat lớn cỡ nào.** Trước đây mỗi lần mở, máy phải rà toàn bộ cuộc trò chuyện (kể cả chat của khách với bot) nên càng dùng lâu càng chậm. Giờ máy chỉ đọc đúng số dòng đang hiện: kho 100.000 cuộc chat, cột Lịch sử của một cộng sự từ khoảng 255 ms còn dưới 10 ms.
- **Chuyển qua lại giữa các cộng sự không còn chữ "Đang tải".** Danh sách đã xem được giữ lại và hiện ngay, rồi tự làm mới ở phía sau.
- **Chấm chưa đọc và số đếm ở thanh bên cũng nhanh theo.** Số chat chưa đọc, số chat trong từng dự án và mục Lưu trữ không còn phụ thuộc tổng số chat.
- **Lần khởi động đầu sau khi cập nhật có thể lâu hơn vài giây** với kho rất lớn, vì máy dựng chỉ mục một lần. Các lần sau như bình thường.

## en
### Improved
- **The History column opens fast however large the chat store is.** Opening it used to walk every conversation (bot customer chats included), so it slowed down the longer Javis was in use. It now reads only the rows on screen: with 100,000 chats, one assistant's History went from about 255 ms to under 10 ms.
- **Switching between assistants no longer shows "Loading".** A list you already viewed is kept and shown at once, then refreshed in the background.
- **Unread dots and sidebar counts are fast too.** Unread counts, per-project chat counts and the Archive entry no longer depend on the total number of chats.
- **The first start after updating can take a few seconds longer** on a very large store, because the index is built once. Later starts are normal.
