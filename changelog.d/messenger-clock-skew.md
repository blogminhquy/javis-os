---
bump: patch
title: Messenger bot keeps answering when the server clock is off
---
## vi
### Sửa lỗi
- **Bot Messenger không còn im lặng khi đồng hồ máy chủ chạy sai giờ.** Trước đây máy chủ nhanh hơn giờ chuẩn quá một tiếng thì bot coi mọi tin của khách là tin cũ, chỉ ghi vào Hộp thư mà không trả lời. Giờ Javis tự so với giờ của Facebook để bot vẫn trả lời, và thẻ bot cùng mục kiểm tra Messenger nhắc bạn bật tự đồng bộ giờ khi lệch quá 5 phút.

## en
### Fixed
- **The Messenger bot no longer goes quiet when the server clock is wrong.** A server clock more than an hour fast made the bot treat every customer message as old, filing it in the inbox without an answer. Javis now checks its clock against Facebook's so the bot keeps answering, and the bot card and the Messenger check ask you to turn on automatic time sync when the clock is off by more than 5 minutes.
