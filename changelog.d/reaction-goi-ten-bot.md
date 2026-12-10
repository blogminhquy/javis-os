---
bump: patch
title: A reaction on a message that names the bot no longer gets an instant reply
---
## vi
### Sửa lỗi
- **Khách thả cảm xúc vào một tin có nhắc tên bot thì bot không còn trả lời ngay mà không hỏi bộ phán xử.** Tên bot nằm trong đoạn trích tin được thả cảm xúc không còn bị coi là khách gọi bot; bộ phán xử vẫn quyết mọi lượt thả cảm xúc như trước (#2249).

## en
### Fixed
- **A customer's reaction on a message that names the bot no longer makes the bot reply without asking the judge.** The bot's name inside the reacted message's quote is no longer read as a call; the judge still decides every reaction, as before (#2249).
