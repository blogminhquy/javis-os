---
bump: minor
title: The inbox says when a bot's answer did not reach the customer
---
## vi
### Thêm mới
- **Biết ngay câu nào của bot chưa tới khách.** Khi Messenger, WhatsApp, Telegram, Zalo OA, Zalo Bot, Slack, Discord, Lark, Threads hay WeChat từ chối tin của bot, câu đó trong Hộp thư có dấu đỏ kèm lý do. Gửi dở một nửa hoặc chưa rõ khách nhận chưa cũng nói rõ. Cuộc chat có câu cuối chưa gửi được thì quay lại nhóm cần trả lời. Trước đây câu ấy trông như đã gửi, còn khách thì vẫn chờ.
- **Chuông báo khi bot không gửi được**, mỗi bot tối đa một lần trong 3 giờ, kèm số câu lỗi từ lần báo trước. Khách chặn Trang hay chặn bot thì chỉ đánh dấu, không báo chuông.

### Sửa lỗi
- **Messenger nói đúng lý do khi app khác đang giữ cuộc chat**, thay cho câu chung chung về thiếu quyền. Nhật ký máy chủ có thêm mã lỗi chi tiết của Meta để tra cứu, và ghi cả khi ảnh hay file gửi hỏng.
- **Khởi động lại Javis không còn làm bot chen vào lời nhân viên.** Nhân viên vừa trả lời khách thì sau khi Javis cập nhật hay khởi động lại, bot vẫn nhường nốt số phút đã đặt.

## en
### Added
- **See at once which bot answer did not reach the customer.** When Messenger, WhatsApp, Telegram, Zalo OA, Zalo Bot, Slack, Discord, Lark, Threads or WeChat refuses a bot's message, that answer is marked in red in the inbox with the reason. An answer that went out only half way, or whose outcome is unclear, says so too. A chat whose last answer was refused goes back to the ones that need a reply. Before, it looked sent while the customer kept waiting.
- **The bell rings when a bot cannot deliver**, at most once per bot in 3 hours, with how many more failed since. A customer who blocked the Page or the bot is only marked, without a bell.

### Fixed
- **Messenger gives the right reason when another app holds the chat**, instead of a general line about permissions. The server log now has Meta's detailed error codes, also when a photo or a file fails.
- **Restarting Javis no longer makes the bot talk over a staff member.** When someone on your team has just answered a customer, the bot still stays out for the minutes you set after an update or a restart.
