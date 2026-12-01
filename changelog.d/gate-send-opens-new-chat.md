---
bump: patch
title: A job sent through Javis Gate opens its own chat instead of landing in the chat you have open
---
## vi
### Sửa lỗi
- **Việc Claude hay ChatGPT gửi qua Javis Gate giờ mở hội thoại mới.** Trước đây tool gửi bắt buộc phải chọn một hội thoại có sẵn, nên AI bên ngoài lấy luôn hội thoại mới nhất và tin chen vào khung chat đang mở dù không liên quan. Nay việc mới tự mở một hội thoại riêng có tên; chỉ khi chủ chỉ đúng hội thoại nào thì mới gửi vào hội thoại đó.

## en
### Fixed
- **Jobs Claude or ChatGPT send through Javis Gate now open a new chat.** The send tool used to require an existing chat, so the outside AI picked the newest one and the message landed in the chat you had open, unrelated or not. A new job now opens its own named chat; it goes into an existing chat only when that chat is the one meant.
