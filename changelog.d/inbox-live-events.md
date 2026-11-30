---
bump: minor
title: The inbox reloads when a chat changes instead of every 5 seconds
---
## vi
### Cải thiện
- **Hộp thư chỉ tải lại khi có chuyện mới.** Trước đây trang Hội thoại tải lại danh sách và cuộc chat đang mở mỗi 5 giây dù không có gì đổi. Giờ server báo ngay khi một cuộc chat đổi (tin khách, tin bot, gắn nhãn, ghim, ẩn, đổi tên...) và trang chỉ tải đúng lúc đó, ở mọi kênh: Zalo, Zalo OA, Messenger, Threads, Telegram, Slack, WhatsApp, WeChat, Lark và API. Vẫn có một lần làm mới dự phòng mỗi phút, và khi mất kết nối thì quay về nhịp 5 giây như cũ.

## en
### Improved
- **The inbox reloads only when something changes.** The Conversations page used to reload its list and the open chat every 5 seconds, changed or not. Now the server says the moment a chat changes (a customer message, a bot answer, a tag, a pin, a hide, a rename...) and the page reloads only then, on every channel: Zalo, Zalo OA, Messenger, Threads, Telegram, Slack, WhatsApp, WeChat, Lark and API. A safety refresh still runs once a minute, and while the connection is down the page polls every 5 seconds as before.
