---
bump: minor
title: Bots stay quiet once staff answered, keep silent messages in the inbox, and each brain shows only its own chats
---
## vi
### Cải thiện
- **Tin bot không trả lời vẫn vào Hòm thư bot.** Nhóm bị chặn, tin nhóm không gọi tên bot, người ngoài danh sách, ngoài giờ trực hay chat đã tắt AI: tin vẫn được lưu kèm tên nhóm hoặc cuộc chat để nhân viên đọc và trả lời tay, không gọi AI, không rung chuông. Ảnh và file lưu theo từng cuộc chat. Bot Zernio đang tắt vẫn đồng bộ tin vào Hòm thư (#2237, #2515).
- **Khách nhắn riêng ngoài giờ trực thì chuông rung.** Mỗi khách báo cách nhau theo khoảng báo chuông của bot, không báo khi nhân viên vừa trả lời khách đó; bấm vào mở thẳng cuộc chat (#2280).
- **Mỗi brain chỉ thấy tài khoản kênh, bot và chat của mình** khi tắt "Tất cả brain": trang Kênh, Hội thoại, Thống kê và công cụ hòm thư của Javis. Dữ liệu cũ chưa gắn brain hiện ở brain mặc định (#2452).
- **Trợ lý chạy Antigravity CLI trả lời được trong phòng Nhóm**, trong một lượt không có công cụ nào (#2271).
- **Nhóm Zalo: một người gửi nhiều tin sát nhau chỉ nhận một câu trả lời.** Ảnh gửi lúc bot đang trả lời người đó được gom vào cùng câu trả lời; tin của người khác không bao giờ bị gộp (#2372).

### Sửa lỗi
- **Bot khách không còn trả lời chen ngang nhân viên.** Bot luôn kiểm lại ngay trước khi gửi, kể cả khi soạn lâu hơn thời gian chờ. Tin nhân viên về trước tin khách giờ được xét lại khi tin khách tới (#2524).
- **Danh tính chủ do hệ thống quyết định.** Mỗi lượt bot nói rõ người đang nhắn có phải chủ không, theo danh sách "Chủ bot" của bot; ghi nhớ, hồ sơ khách hay lời tự nhận không đổi được điều đó (#2485).
- **Dữ liệu tra cứu mỗi lượt của bot khách không còn bị cắt mất.** Trần nâng từ 900 lên 1.600 ký tự, và khi phải cắt thì máy chủ ghi lại (#2489).
- **Trên iPad gắn bàn phím rời, Enter gửi tin.** Điện thoại vẫn như cũ; Cmd/Ctrl+Enter luôn gửi (#2486).

## en
### Improved
- **Messages a bot does not answer still reach the bot inbox.** A blocked group, group talk that does not call the bot, a person the bot does not answer, outside active hours or a chat with the AI off: the message is kept with its group or chat for staff to read and answer by hand, with no AI call and no bell. Pictures and files are kept per chat. A Zernio bot that is switched off keeps syncing into the inbox (#2237, #2515).
- **A private customer message outside active hours rings the bell.** At most once per customer per the bot's bell gap, not when staff just answered that customer; clicking opens the chat (#2280).
- **Each brain shows only its own channel accounts, bots and customer chats** when "All brains" is off: Channels, Conversations, Stats and Javis's inbox tools. Older records with no brain show in the default brain (#2452).
- **Assistants on Antigravity CLI answer in team chats**, in a turn with no tools at all (#2271).
- **Zalo groups: one member sending several messages close together gets one answer.** Pictures sent while the bot is answering that member join the same answer; other members' messages are never merged (#2372).

### Fixed
- **Customer bots no longer answer over a staff member.** The bot checks again right before every send, even when composing outlasted the reply wait. A staff message that reaches Javis before the customer's message is judged again when the customer's message arrives (#2524).
- **Owner identity is decided by the system.** Each bot turn states whether the sender is the owner, from the bot's "Bot owner" list; memory notes, customer profiles or a sender's own claim cannot change it (#2485).
- **A customer bot's per-turn lookup data is no longer cut short.** The cap goes from 900 to 1,600 characters, and a cut is logged on the server (#2489).
- **On an iPad with a hardware keyboard, Enter sends.** Phones are unchanged; Cmd/Ctrl+Enter always sends (#2486).
