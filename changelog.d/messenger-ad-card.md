---
bump: minor
title: Chats from a Facebook ad show the ad, and notifications stay out of the Mine tab
---
## vi
### Thêm mới
- **Khách nhắn từ quảng cáo Facebook thì Hộp thư hiện thẻ bài quảng cáo.** Đầu cuộc chat có ảnh và chữ của bài quảng cáo khách vừa bấm, giống Pancake. Bấm thẻ để mở bài trên Facebook, bấm nút bình luận để xem các bình luận dưới đúng bài đó ngay trong Hộp thư. WhatsApp cũng có thẻ này.

### Sửa lỗi
- **Bot không còn hỏi lại "anh muốn lấy loại nào" khi khách đến từ quảng cáo.** Trước đây Javis chỉ biết tên quảng cáo trong trình quản lý (kiểu "Quảng cáo Lượt tương tác mới"), nay đọc nội dung bài quảng cáo và đưa vào mọi lượt trả lời của cuộc chat đó, kể cả khi bấm A.I. trả lời từ Hộp thư.
- **Thông báo không còn bị biến thành nhiệm vụ trong tab Của tôi.** Webhook (đơn POS mới), bot khách (khách Messenger mới) và việc chạy nền từng "báo" bằng cách thêm việc kiểu "Xử lý đơn mới..." vào tab Của tôi. Nay tab đó chỉ nhận việc khi chính bạn giao trong lúc chat; tin cần báo đi vào chuông thông báo như bình thường.

## en
### Added
- **A chat opened from a Facebook ad shows the ad in the inbox.** The top of the chat has the picture and words of the ad the customer tapped, as Pancake does. Tap the card to open the post on Facebook, or the comment button to list the comments under that same post in the inbox. WhatsApp gets the card too.

### Fixed
- **The bot no longer asks which product a customer means when they came from an ad.** Javis only knew the ad's name in Ads Manager (such as "New engagement ad"); it now reads the ad's post and gives it to every reply in that chat, the inbox's A.I. reply included.
- **Notifications are no longer turned into tasks in the Mine tab.** Webhooks (a new POS order), customer bots (a new Messenger customer) and background jobs used to "notify" by adding items such as "Handle new order..." to the Mine tab. That tab now only takes tasks you assign in a chat yourself; news goes to the notification bell as usual.
