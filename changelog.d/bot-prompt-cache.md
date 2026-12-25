---
bump: patch
title: Customer bots reuse the cached prompt instead of paying for it again every message
---
## vi
### Cải thiện
- **Bot trả lời khách tốn ít hạn mức hơn.** Phần hướng dẫn của bot nay giống hệt nhau ở mọi tin và mọi khách, nên bộ não đọc lại bản đã lưu tạm thay vì nạp lại từ đầu mỗi tin. Tài liệu tra được, hồ sơ khách và tag Zalo vẫn tới bot như trước, đi kèm từng tin và khách không giả mạo được.

### Sửa lỗi
- **Bot Toàn quyền dùng đúng tài liệu của tin đang hỏi.** Trên bộ não giữ nguyên hướng dẫn của tin đầu, tài liệu và hồ sơ khách nay đi theo từng tin.

## en
### Improved
- **Customer bots use less of your plan.** A bot's instructions are now identical for every message and every customer, so the brain reads its cached copy instead of loading them again each time. Documents found, customer profiles and Zalo tags still reach the bot, with each message, and a customer cannot fake them.

### Fixed
- **Full access bots use the documents of the current message.** On brains that keep the first message's instructions, documents and the customer profile now travel with each message.
