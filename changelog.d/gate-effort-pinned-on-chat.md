---
bump: patch
title: Javis Gate effort now sticks to the conversation, like the model
---
## vi
### Sửa lỗi
- **ChatGPT, Claude hay AI khác đổi effort qua Javis Gate là đổi thật và giữ nguyên.** Trước đây effort AI đó chọn chỉ tính cho đúng một tin, nên chip Effort trên khung chat vẫn hiện mức cũ, tin sau quay về mức cũ, và AI hỏi lại cũng thấy mức cũ. Giờ effort được ghim cho hội thoại đó giống như model: chip hiện đúng mức mới, các tin sau giữ nguyên, bạn đổi lại trên chip được. AI gửi `default` là hội thoại theo lại cài đặt. Các hội thoại khác và cài đặt chung không đổi.

## en
### Fixed
- **An effort ChatGPT, Claude or another AI sets through Javis Gate now really changes and stays.** The effort used to count for one message only, so the chat's Effort chip kept showing the old level, the next message went back to it, and the AI asking again saw the old level too. It is now pinned on that conversation, like the model: the chip shows the new level, later messages keep it, and you can change it back on the chip. The AI can send `default` to make the chat follow its settings again. Other chats and the shared settings do not change.
