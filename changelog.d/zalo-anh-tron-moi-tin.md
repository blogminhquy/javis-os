---
bump: patch
title: A Zalo group bot set to Every message answers photos sent with no words
---
## vi
### Sửa lỗi
- **Bot nhóm Zalo ở chế độ Mọi tin trả lời cả ảnh gửi không kèm chữ.** Trước đây ảnh trơn trong nhóm chỉ được nhớ cho tin người đó nhắn sau, ở mọi chế độ, nên bot im khi khách chỉ gửi ảnh. Nay một người gửi liền nhiều ảnh thì bot chờ người đó ngừng gửi 20 giây rồi trả lời một lần; người đó nhắn chữ trong lúc chờ thì bot trả lời tin chữ kèm ảnh, không trả lời hai lần. Các chế độ khác giữ nguyên.

## en
### Fixed
- **A Zalo group bot set to Every message answers photos sent with no words.** Before, a plain group photo was only remembered for that person's next message, in every mode, so the bot stayed silent when a customer sent only photos. Now several photos in a row from one person get one answer once they have stopped for 20 seconds; a message from them meanwhile is answered with the photo attached, never twice. Other modes are unchanged.
