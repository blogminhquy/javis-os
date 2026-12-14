---
bump: patch
title: Customer bots answer on Antigravity CLI again, inside a session of their own
---
## vi
### Sửa lỗi
- **Bot trả lời khách lại chạy được trên Antigravity CLI, trong một phiên riêng chỉ có quyền của bot.** Bản trước chặn hẳn Antigravity cho bot ở mức Chỉ đọc, Đọc tài liệu và Được ghi rồi chuyển sang model khác. Nay bot giữ đúng model chủ đã chọn, chỉ bị siết quyền ngay trên model đó: chỉ thấy công cụ hub của chính nó (đúng brain, đúng mức), MCP dùng chung của máy được thay bằng máy chủ rỗng, công cụ đọc file và chạy lệnh riêng của CLI bị từ chối. Nếu model vẫn với tới công cụ riêng đó, lượt bị cắt trước khi khách nhận được gì, rồi hỏi lại một lần trên cùng model. Bot cần bản `agy` có lệnh `acp`, thiếu thì thẻ bot nói rõ cần cập nhật. Bot Toàn quyền vẫn chạy như kênh của chủ.

## en
### Fixed
- **Customer bots answer on Antigravity CLI again, in a session of their own with only the bot's rights.** The previous release kept Antigravity away from Read-only, Read-documents and Can-write bots and moved them to another model. A bot now keeps the model the owner picked and is held to its own rights on it: it sees only its own hub tools (its brain, its level), the machine's shared MCP servers are replaced by empty ones, and the CLI's own file and terminal tools are refused. If the model still reaches for one, the turn is cut before the customer gets anything and asked again once on the same model. Bots need an `agy` with the `acp` command; without it the bot card says to update. Full-access bots run on the owner's path as before.
