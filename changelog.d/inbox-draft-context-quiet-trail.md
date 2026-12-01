---
bump: patch
title: Inbox A.I. drafts read the whole chat, a dropped draft keeps its order, the tool trail is off by default
---
## vi
### Sửa lỗi
- **Nút A.I. trả lời đọc cả cuộc chat.** Khi bạn hoặc bot đã nhắn sau tin cuối của khách, bản nháp viết tiếp từ tin mới nhất trong cuộc chat, không trả lời lại một tin cũ của khách như thể khách vừa gửi.
- **Bỏ bản nháp không còn mất câu lệnh.** Câu lệnh bạn gõ cho A.I. quay lại khung nhập (nếu khung đang trống) để sửa và bấm lại ngay.
- **Dòng công cụ dưới câu trả lời tắt sẵn.** Telegram, Zalo, Discord, Slack và các kênh chat của bạn không còn dòng "⚙ Chạy lệnh · 12s" dưới mỗi tin, trừ khi bạn bật lại ở trang Kênh.

## en
### Fixed
- **The A.I. reply button reads the whole chat.** When you or the bot wrote after the customer's last message, the draft continues from the newest message instead of answering an old customer message as if it had just arrived.
- **Dropping a draft keeps its order.** The order you typed for the A.I. goes back into the composer (when it is empty), ready to adjust and ask again.
- **The tool trail under answers is off by default.** Telegram, Zalo, Discord, Slack and your other chat channels no longer show the line naming the tools used under each message unless you turn it back on in the Channels page.
