---
bump: patch
title: Chat history, the Partners page and the Chatbot inbox stay fast however much is stored
---
## vi
### Cải thiện
- **Cột Lịch sử mở nhanh dù kho chat lớn cỡ nào.** Trước đây mỗi lần mở, máy phải rà toàn bộ cuộc trò chuyện (kể cả chat của khách với bot) nên càng dùng lâu càng chậm. Giờ máy chỉ đọc đúng số dòng đang hiện: kho 100.000 cuộc chat, cột Lịch sử của một cộng sự từ khoảng 255 ms còn dưới 10 ms.
- **Chuyển qua lại giữa các cộng sự không còn chữ "Đang tải".** Danh sách đã xem được giữ lại và hiện ngay, rồi tự làm mới ở phía sau.
- **Trang Cộng sự mở nhanh hơn.** Danh sách cộng sự, chấm chưa đọc và số việc của từng cộng sự trước đây đều rà cả kho chat mỗi lần mở trang. Với kho 100.000 cuộc chat, mỗi lượt từ 100-330 ms còn khoảng 6-13 ms.
- **Hòm thư bot (trang Chatbot) mở nhanh dù có bao nhiêu khách.** Trước đây mỗi lần mở, máy đếm lại toàn bộ hội thoại ba lượt và xếp lại tất cả chỉ để hiện 40 dòng. Giờ các con số được giữ sẵn và danh sách đọc theo đúng thứ tự: kho 100.000 hội thoại khách, lần mở đầu từ khoảng 420 ms còn khoảng 90 ms, kéo xuống trang kế khoảng 13 ms, danh sách tài khoản bot từ 80 ms còn 8 ms.
- **Chấm chưa đọc và số đếm ở thanh bên cũng nhanh theo.** Số chat chưa đọc, số chat trong từng dự án và mục Lưu trữ không còn phụ thuộc tổng số chat.
- **Lần khởi động đầu sau khi cập nhật có thể lâu hơn vài giây** với kho rất lớn, vì máy dựng chỉ mục một lần. Các lần sau như bình thường.

## en
### Improved
- **The History column opens fast however large the chat store is.** Opening it used to walk every conversation (bot customer chats included), so it slowed down the longer Javis was in use. It now reads only the rows on screen: with 100,000 chats, one assistant's History went from about 255 ms to under 10 ms.
- **Switching between assistants no longer shows "Loading".** A list you already viewed is kept and shown at once, then refreshed in the background.
- **The Partners page opens faster.** The assistant list, the unread dots and each assistant's job counts all used to walk the whole chat store every time the page opened. With 100,000 chats, each request went from 100-330 ms to about 6-13 ms.
- **The bot inbox (Chatbot page) opens fast however many customers you have.** Opening it used to count every conversation three times and sort all of them to show 40 rows. The numbers are now kept ready and the list is read in order: with 100,000 customer conversations, the first load went from about 420 ms to about 90 ms, the next page takes about 13 ms, and the bot account list went from 80 ms to 8 ms.
- **Unread dots and sidebar counts are fast too.** Unread counts, per-project chat counts and the Archive entry no longer depend on the total number of chats.
- **The first start after updating can take a few seconds longer** on a very large store, because the index is built once. Later starts are normal.
