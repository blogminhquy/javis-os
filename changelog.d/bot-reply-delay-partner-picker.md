---
bump: minor
title: Bots wait a random few seconds before replying; the bot form picks a partner from a search list
---
## vi
### Thêm mới
- **Bot trả lời sau vài giây ngẫu nhiên.** Mặc định chờ 3-10 giây, có hiện "đang soạn tin", trông giống người thật hơn và ít bị nền tảng nghi là bot. Mỗi bot chỉnh được khoảng này ở mục "Thời gian phản hồi ngẫu nhiên"; để 0 đến 0 là trả lời ngay.
- **Đang chờ mà bạn nhận cuộc chat thì bot không gửi nữa.** Chuyển cuộc chat sang "Tôi trả lời", hoặc nhân viên trả lời trong lúc bot chờ, thì câu của bot được bỏ đi.

### Cải thiện
- **Form bot: mục "Cộng sự" thay cho "Bot là ai".** Bỏ ô nhập tên, bot mới mang tên cộng sự (sửa bot cũ thì tên giữ nguyên; đổi sang cộng sự khác thì tên cũ vẫn là tên gọi, khách tag tên cũ bot vẫn nghe). Chọn cộng sự bằng ô tìm (gõ không dấu cũng được), cộng sự đã chọn hiện thành thẻ có ảnh đại diện. Chưa chọn cộng sự thì chưa tạo được bot.
- **Khối "Trả lời ở" gọn hơn.** Mỗi tài khoản là một thẻ có logo, tên và kênh, kèm số tài khoản và nút Đổi ở đầu mục.

## en
### Added
- **Bots reply after a random few seconds.** By default a bot waits 3-10 seconds while showing "typing", so it reads more like a person and looks less like a bot to the platform. Each bot can change this range under "Random reply time"; 0 to 0 answers at once.
- **Take a chat while the bot waits and it stays quiet.** Switching the chat to "I reply", or a staff member answering during the wait, drops the bot's reply.

### Improved
- **Bot form: a "Partner" section replaces "Who the bot is".** The name box is gone; a new bot carries its partner's name (an existing bot keeps its name, and moving it to another partner keeps the old name as a call name, so tags with it still reach the bot). Pick the partner from a search list (typing without diacritics works); the chosen one shows as a card with its face. A bot cannot be created without a partner.
- **A tidier "Answers on" block.** Each account is a chip with its logo, name and channel, with the account count and a Change button in the section header.
