---
bump: minor
title: People other than the owner can set reminders, one-off jobs and loops from their chat
---
## vi
### Thêm mới
- **Thành viên tự đặt việc nền.** Khi gói quản lý người dùng cho phép, người không phải chủ nhờ Javis trong chat đặt nhắc hẹn và việc một lần; ở mức cao hơn thì đặt cả việc lặp trong bộ não riêng của mình.
- **Mục Việc nền của tôi** ở trang Tài khoản của thành viên: xem, bật tắt và huỷ đúng những việc của mình.

### Bảo mật
- Việc nền của thành viên luôn chạy dưới tên người đó, trên đúng đường chat bị giới hạn của họ: chỉ dùng các kết nối và mức được cấp, không có lệnh máy. Kết quả chỉ về khung chat của chính người đó (nơi nhận khác thì chỉ vào chuông của họ). Bị khoá, bị xoá hay bị rút quyền thì việc tự tạm dừng, không bao giờ chuyển sang chủ. Mỗi người tối đa 20 nhắc hẹn, 5 việc lặp, 20 việc chờ, một việc chạy một lúc, lặp thưa nhất 15 phút.
- **Model và gói của ai:** việc nền của thành viên chạy bằng model chính họ chọn (nếu được cấp), không thì bằng model việc nền chủ đặt ở trang Models, và luôn tiêu khoá API hoặc gói đăng ký của chủ. Gói đăng ký (Claude, ChatGPT, Grok, Antigravity) dùng cho việc của nhiều người là kiểu dùng chung tài khoản mà điều khoản của gói có thể không cho phép; nên đặt model việc nền là một khoá API.

## en
### Added
- **Members set their own background work.** When the user-management pack allows it, a person other than the owner asks Javis in chat for reminders and one-off jobs; at the higher level also loops, in their own sub brain.
- **My background work** on a member's Account page: see, switch and cancel their own items only.

### Security
- A member's background work always runs as that person, on their own confined chat path: only the connections and levels they were granted, no shell. Results go only to their own chats (any other recipient falls back to their bell). A lock, a removal or access taken back pauses the work; it is never handed to the owner. Each person keeps at most 20 reminders, 5 loops and 20 waiting jobs, runs one job at a time, and repeats no faster than every 15 minutes.
- **Whose model and plan:** a member's background work runs on the main model they picked (if granted), otherwise on the background model the owner set on the Models page, and always spends the owner's API key or subscription plan. A plan (Claude, ChatGPT, Grok, Antigravity) used for several people's work is shared-account use its terms may not allow; set the background model to an API key.
