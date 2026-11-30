---
bump: patch
title: Message privately opens a private chat, agent reply cards send straight to the customer
---
## vi
### Cải thiện
- **Thẻ Tin gửi khách trong Bàn với Agent gửi được luôn.** Sửa chữ ngay trong thẻ rồi bấm Gửi khách, không phải đưa vào ô trả lời nữa. Gửi xong thẻ mờ đi, kèm dấu Đã gửi khách và giờ gửi.
- **Nút Nhắn riêng dưới bình luận mở hẳn khung chat riêng.** Chưa có chat riêng thì khung vẫn chuyển sang chat riêng với người đó, ghi rõ chưa nhắn riêng (cả bạn lẫn A.I.) và có ô gõ tin đầu tiên, tách khỏi ô trả lời bình luận. Mũi tên ở đầu khung đưa về bình luận.

### Sửa lỗi
- **Bot trả lời bình luận không còn nói là đã nhắn riêng.** Bot không tự nhắn riêng được, nên giờ được dặn không bao giờ nói đã gửi gì qua Messenger, chỉ mời khách nhắn tin cho Trang.

## en
### Improved
- **The agent's message cards send straight to the customer.** Edit the words in the card, then Send to customer, with no detour through the reply box. Once sent the card fades and shows Sent to the customer with the time.
- **Message privately under a comment opens a private chat.** With no private chat yet, the pane still turns into the private chat with that person, says no private message was sent (by you or the A.I.) and has a box for the first one, apart from the comment's reply box. The arrow at the top returns to the comment.

### Fixed
- **Comment bots no longer say they messaged privately.** A bot cannot send a private message, so it is now told never to claim it sent anything on Messenger, only to invite the customer to message the Page.
