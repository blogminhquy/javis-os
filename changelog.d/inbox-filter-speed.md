---
bump: patch
title: The bot inbox answers faster under a filter and stays light while it is open
---
## vi
### Cải thiện
- **Hòm thư bot khi đang lọc nhanh hơn.** Lọc theo bot, theo tài khoản, chưa đọc, cần trả lời hay tìm kiếm trước đây phải đọc hòm thư hai đến ba lượt cho một trang. Giờ mỗi trang chỉ đọc một lượt: với 100.000 hội thoại khách, lọc "cần trả lời" từ khoảng 200 ms còn 130 ms, lọc theo bot từ 205 ms còn 135 ms.
- **Hòm thư đang mở mà chưa có tin mới thì gần như không tốn sức máy.** Hòm thư tự hỏi lại mỗi 5 giây. Khi chưa có gì thay đổi, máy trả lại ngay phần đã đọc thay vì đọc lại từ đầu: mỗi lượt hỏi từ 85-220 ms còn khoảng 30-40 ms. Có tin mới hay bất kỳ thay đổi nào là đọc lại ngay, không chờ.

## en
### Improved
- **The bot inbox is faster under a filter.** Filtering by bot, by account, unread, needs reply or a search used to read the inbox two or three times for one page. Each page now reads it once: with 100,000 customer conversations, "needs reply" went from about 200 ms to 130 ms and one bot's chats from 205 ms to 135 ms.
- **An open inbox with no new message costs the machine almost nothing.** The inbox asks again every 5 seconds. While nothing has changed, the part already read is handed back instead of being read again: each request went from 85-220 ms to about 30-40 ms. A new message or any other change is read at once, with no delay.
