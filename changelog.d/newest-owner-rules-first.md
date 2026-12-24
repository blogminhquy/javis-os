---
bump: patch
title: Assistants with many rules follow the newest ones first
---
## vi
### Sửa lỗi
- **Trợ lý nhiều luật nay làm theo lời dặn mới nhất.** Trước đây khi danh sách luật quá dài, trợ lý chỉ được nạp những luật cũ nhất, nên lời bạn vừa sửa có thể không có tác dụng. Cuộc gọi thoại với trợ lý cũng vậy. Nhắc lại một luật cũ thì nó thành luật mới nhất.
- **Luật cũ hơn dễ tìm lại hơn.** Mỗi tin nhắn kéo theo tối đa 12 luật cũ đúng chủ đề, và khi hai luật trái nhau thì luật mới thắng.
- **Luật phải có trong mọi lượt:** để vào một mục đầu bộ nhớ của trợ lý, tên mục kết thúc bằng `(luôn nạp)`.

## en
### Fixed
- **Assistants with many rules now follow your newest ones.** When the list grew too long, only the oldest rules were loaded, so a correction you had just given could have no effect. Voice calls with an assistant are fixed too. Say an old rule again and it becomes the newest one.
- **Older rules are easier to find again.** Each message brings along up to 12 older rules on its topic, and when two rules disagree the newer one wins.
- **Rules needed on every turn:** put them in a section at the top of the assistant's memory whose name ends with `(always)`.
