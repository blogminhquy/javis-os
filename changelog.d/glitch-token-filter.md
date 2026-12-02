---
bump: patch
title: Bots no longer post junk Chinese gambling and porn tokens
---
## vi
### Sửa lỗi
- **Bot không còn chèn tên app cờ bạc hay web đen tiếng Trung vào câu trả lời.** Model đời GPT-4o trở về sau thỉnh thoảng nhả bừa một cụm chữ Hán rác (ví dụ tên app cờ bạc "彩神争霸电脑版"), nhất là khi câu trả lời rất ngắn. Javis nay xoá các cụm đó trước khi gửi ra mọi kênh (Zalo, Telegram, Messenger, hòm thư, nhắc việc, kết quả việc nền) và trước khi ghi vào lịch sử. Chữ Hán bình thường giữ nguyên. Câu trả lời chỉ toàn rác thì tính là lượt lỗi, không gửi gì cho khách.

## en
### Fixed
- **Bots no longer slip Chinese gambling-app or porn-site names into an answer.** Models of the GPT-4o family and later now and then emit a junk Chinese token at random (for example the gambling app "彩神争霸电脑版"), mostly at the end of a very short answer. Javis now removes these strings before an answer goes to any channel (Zalo, Telegram, Messenger, inbox, reminders, background results) and before it is stored. Ordinary Chinese text is kept. An answer made of nothing but junk counts as a failed turn, so the customer receives nothing.
