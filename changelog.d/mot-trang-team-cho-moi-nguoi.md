---
bump: minor
title: One Team page for the owner and for the people a plugin adds
---
## vi
### Thêm mới
- **Trang Team dùng chung cho cả công ty.** Máy có gói thêm nhân viên (Javis Business) thì nhân viên có mục Team trong menu, cùng trang, cùng khung chat với chủ. Máy không có gói như vậy thì trang Team giữ nguyên.
- **Thêm người vào team ngay trên trang Team.** Tab Team có danh sách người, nút Thêm người, đặt trưởng nhóm, cho ra khỏi team. Team chỉ có người, không có cộng sự AI, cũng tạo được.
- **Nhắn tin có tệp, trả lời, nhắc tên, tìm kiếm, tắt báo và gỡ tin cho mọi người trong team.** Ai làm được gì do quyền trong team quyết định, người mới vào chỉ đọc được tin từ lúc vào.
- **Nhân viên giao việc cho nhau ngay trong khung chat team.** Nút cộng cạnh ô nhắn, chọn Giao cho thành viên; việc hiện thành thẻ trong chat và nằm ở trang Nhiệm vụ của người nhận.
- **Cộng sự AI trả lời nhân viên khi được gọi bằng @.** Câu trả lời chạy theo quyền và AI của chính người hỏi, có ghi rõ dưới tin. Cộng sự chỉ tra cứu và trả lời, không tự làm việc ra ngoài.
- **Plugin phân quyền giữ được người của team.** Thêm loại câu hỏi `team`, `ctx.teams()`, `ctx.register_team_people()` và chỗ vẽ `team.settings` trong cài đặt team.

### Cải thiện
- **Phần tạo team chỉ tải khi mở trang Team**, trang chính nhẹ hơn một chút lúc khởi động.

## en
### Added
- **One Team page for the whole company.** With a plugin that adds staff (Javis Business), staff have Team in their menu: the same page and the same chat as the owner. Without such a plugin the Team page stays as it was.
- **Add people to a team right on the Team page.** The Team tab lists the people, with Add people, Make team lead and Remove from team. A team of people only, with no AI assistant, can be made too.
- **Files, replies, mentions, search, mute and taking a message down for everybody in a team.** What each person may do follows their rights in the team, and somebody new reads only from the moment they joined.
- **Staff give each other tasks right in the team chat.** The plus button by the message box, then Give a member a task; it shows as a card in the chat and on the Tasks page of whoever got it.
- **AI assistants answer staff who mention them with @.** The answer runs with the rights and the AI of whoever asked, and says so under the message. The assistant only looks things up and answers; it does nothing outside.
- **A permission plugin can keep the people of a team.** New question kind `team`, `ctx.teams()`, `ctx.register_team_people()` and the place `team.settings` in a team's settings.

### Improved
- **The create-team box loads with the Team page**, so the app starts a little lighter.
