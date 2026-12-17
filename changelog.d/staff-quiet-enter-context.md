---
bump: patch
title: Bots stay quiet once staff answered, iPad Enter sends, bot context no longer cut short
---
## vi
### Sửa lỗi
- **Bot khách không còn trả lời chen ngang nhân viên.** Bot luôn kiểm lại ngay trước khi gửi, kể cả khi soạn lâu hơn thời gian chờ. Tin nhân viên về trước tin khách (bộ quét kênh đưa tin lệch thứ tự) giờ được xét lại khi tin khách tới, thay vì bị coi là tin chào tự động (#2524).
- **Dữ liệu tra cứu mỗi lượt của bot khách không còn bị cắt mất.** Trần nâng từ 900 lên 1.600 ký tự (mỗi dòng 1.200), và khi phải cắt thì máy chủ ghi lại một dòng (#2489).
- **Trên iPad gắn bàn phím rời, Enter gửi tin.** Javis tự nhận ra bàn phím thật; điện thoại vẫn như cũ, Enter xuống dòng. Cmd/Ctrl+Enter luôn gửi (#2486).

## en
### Fixed
- **Customer bots no longer answer over a staff member.** The bot checks again right before every send, even when composing took longer than the reply wait. A staff message that reaches Javis before the customer's message (a channel poller reading out of order) is judged again when the customer's message arrives, instead of being taken for an automatic greeting (#2524).
- **A customer bot's per-turn lookup data is no longer cut short.** The cap goes from 900 to 1,600 characters (1,200 per line), and a cut is logged once on the server (#2489).
- **On an iPad with a hardware keyboard, Enter sends.** Javis notices the real keyboard; phones keep Enter as a new line. Cmd/Ctrl+Enter always sends (#2486).
