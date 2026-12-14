---
bump: patch
title: Claude Code plugin connections show on the Apps page, and Javis Gate writes to the starred brain
---
## vi
### Sửa lỗi
- **Kết nối từ plugin của Claude Code hiện đủ trên trang Ứng dụng.** Nguồn chạy bằng lệnh trên máy (thường do plugin cài) trước bị bỏ sót ở mục "Kết nối sẵn của Claude Code", và Javis cũng không biết để dùng. Giờ chúng hiện kèm lệnh chạy và trạng thái, và Javis gọi đúng tên công cụ của plugin có dấu gạch nối trong tên.

### Cải thiện
- **Javis Gate ghi vào brain có ngôi sao.** Bỏ ô "Brain mặc định cho Javis Gate": khi ChatGPT hay Claude không nêu tên brain, Gate dùng brain mặc định của bạn. Thẻ Javis Gate chỉ ghi "Ghi vào ★ tên brain", muốn đổi thì đánh sao brain khác.
- **AI bên ngoài không hỏi chọn brain mỗi lần ghi nữa.** Nó ghi vào brain mặc định và nói rõ đã ghi vào đâu; muốn brain khác thì cứ nói tên.

## en
### Fixed
- **Connections from Claude Code plugins show on the Apps page.** Sources that run as a local command (usually installed by a plugin) were missing from "Built-in connections of Claude Code", and Javis did not know it could use them. They now show with their command and status, and Javis names the tools of plugins with a hyphen in their name correctly.

### Improved
- **Javis Gate writes to your starred brain.** The "Default brain for Javis Gate" select is gone: when ChatGPT or Claude names no brain, the Gate uses your default brain. The Javis Gate card just says "Writes to ★ brain", and starring another brain changes it.
- **Outside AIs no longer ask which brain before every write.** They write to the default brain and say where; name another brain to use it.
