---
bump: minor
title: The inbox agent chat only reads, and a reply sent from its card can teach the bot
---
## vi
### Bảo mật
- **Bàn với Agent giờ chỉ đọc.** Trong khung Bàn với Agent ở hộp thư, tin của khách nằm chung một lượt với lời bạn, mà trước đây Agent ở khung này có đủ công cụ như khi chat riêng: gửi tin, ghi file, chạy lệnh, giao việc, đặt lịch. Một tin khách viết khéo có thể xui Agent làm những việc đó. Nay ở khung này Agent chỉ đọc: tài liệu, file trong brain, dữ liệu qua kết nối ở mức chỉ đọc. Như bot trả lời khách, nó cũng không đọc web, không mở trang bằng tài khoản đã đăng nhập của bạn và không xem chat của khách khác. Claude Code, ChatGPT và các engine API được khoá ở mọi lớp; Grok Build và Antigravity khoá công cụ riêng bằng cờ của chính CLI nên chưa chắc bằng. Việc cần làm vẫn đi qua thẻ tin và thẻ bài học do bạn bấm. Muốn Agent làm việc với đủ công cụ thì mở một cuộc chat mới với nó ở trang Cộng sự.
- **Khung Bàn với Agent không còn tự lưu ghi chú của Agent.** Những dòng Agent tự ghi để nhớ trong lượt bàn trước đây được lưu vào trí nhớ chat riêng của nó, mà bot trả lời khách không đọc chỗ đó. Nay ở khung này bot chỉ giữ những gì bạn bấm lưu hoặc tick.

### Thêm mới
- **Thẻ tin trong Bàn với Agent có ô "Bot học câu này".** Như bản nháp ở ô trả lời: tick sẵn, gửi xong thì câu vừa gửi vào tài liệu của Agent, kèm câu khách hỏi và lời bạn vừa dặn Agent, để lần sau bot trả lời giống vậy. Bỏ tick nếu là chuyện riêng của khách này. Thông báo sau khi gửi nói rõ bot đã học được hay chưa.

## en
### Security
- **The inbox agent chat now only reads.** In the agent panel of the inbox, the customer's messages share a turn with your words, and the agent there had every tool of a private chat: sending, writing files, running commands, queuing work, setting reminders. A cleverly written customer message could talk it into one of those. Now the agent in this panel only reads: documents, files of the brain, connections at read level. Like the bot answering customers, it also reads no web page, opens no page signed in as you and sees no other customer's chat. Claude Code, ChatGPT and the API engines are locked at every layer; Grok Build and Antigravity lock their own tools with their CLI's flags, which is less certain. What needs doing still goes through the message and lesson cards you click. For an agent with every tool, start a new chat with it on the Partners page.
- **The inbox agent chat no longer stores the agent's own notes.** Notes the agent wrote to remember during a discussion used to go into its private chat memory, which the bot answering customers never reads. In this panel the bot now keeps only what you save or tick.

### Added
- **A message card in the inbox agent chat has "Bot learns this".** As on the reply box draft: ticked by default, and once sent the reply goes into the agent's documents with the customer's question and what you had just told the agent, so the bot answers that way next time. Untick it for this customer only. The notice after sending says whether the bot learned it.
