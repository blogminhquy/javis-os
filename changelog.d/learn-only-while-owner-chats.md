---
bump: minor
title: Self-learning runs only while the owner chats, and skips chatbot customers
---
## vi
### Cải thiện
- **Tự học chỉ chạy khi bạn đang chat.** Không còn đồng hồ tự mở mẻ học 15 phút sau khi bạn rời đi. Bạn nhắn lại sau một lúc nghỉ thì Javis học cả cuộc trò chuyện trước, chat liền một mạch thì 2 tiếng học một lần, nói "ghi nhớ giúp" thì học ngay. Không ai nhắn thì Javis không gọi model nào để học, kể cả khi chạy cả đêm trên VPS. Áp dụng cho mọi model, không riêng Claude. Hàng chờ học được lưu xuống đĩa, nên bấm Cập nhật cũng không mất phần chưa học.
- **Không học hội thoại của khách với chatbot.** Tự học chỉ đọc tin bạn tự nhắn; thông tin khách vẫn do hồ sơ khách hàng của chatbot lo. Nút **Học ngay** cũng không bao giờ lấy nhầm hội thoại của khách.

## en
### Improved
- **Self-learning runs only while you chat.** No timer starts a batch 15 minutes after you leave any more. When you write again after a pause, Javis learns the earlier conversation; chatting without a pause it learns every 2 hours; "remember this" is learned at once. With nobody writing, Javis calls no model to learn, even running all night on a VPS. This holds for every model, not only Claude. The queue is saved to disk, so pressing Update loses nothing that was waiting.
- **Customer chats with a chatbot are not learned.** Self-learning reads only your own messages; customers stay with the chatbot's customer profiles. **Learn now** never picks a customer's chat either.
