---
bump: patch
title: A full-access bot no longer forgets a staff message after a failed turn
---
## vi
### Sửa lỗi
- **Bot chăm khách mức Toàn quyền không còn quên tin nhân viên gửi tay khi một lượt bị hỏng.** Lượt bot trước không gửi được gì thì lượt sau được xem lại các tin nhân viên và chủ đã gửi trong chat riêng, nên không trả lời ngược với điều nhân viên vừa báo khách.

## en
### Fixed
- **A full-access customer bot no longer forgets a staff message when a turn fails.** When the bot's previous turn sent nothing, the next one is shown again what the staff and the owner wrote in the private chat, so it does not contradict what the staff just told the customer.
