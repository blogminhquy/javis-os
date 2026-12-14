---
bump: patch
title: The user management plugin is found after a restart, and a turned-off one stops answering
---

## vi

### Sửa lỗi

- Ngay sau khi khởi động lại hay cập nhật, tài khoản phụ đăng nhập đúng mật khẩu không còn bị báo "đang tạm dừng": Javis nạp plugin quản lý người dùng trước khi kết luận là chưa có.
- Tắt, gỡ hay cập nhật gói quản lý người dùng sang bản bị từ chối thì gói đó thôi trả lời câu hỏi quyền ngay lần hỏi kế tiếp, không đợi khởi động lại.
- Một plugin ghi `requires_api: .inf` không còn làm hỏng trang Plugin và việc nạp plugin.
- Plugin cần Javis mới hơn không còn hiện là "đang nạp" trên thẻ.
- Nút "Chạy ngay" trên việc của tài khoản đang tạm dừng nói đúng lý do thay vì "hàng việc đang đầy", và nút đẩy hàng việc bỏ qua việc đó để chạy việc kế tiếp.
- Việc mới của chủ không còn bị gộp vào việc cùng tên của một tài khoản đang tạm dừng.

## en

### Fixed

- Right after a restart or an update, a secondary account signing in with the right password is no longer told it is "paused": Javis loads the user management plugin before deciding there is none.
- Turning off, removing or updating the user management pack to a refused version makes it stop answering permission questions at the next question, without waiting for a restart.
- A plugin stating `requires_api: .inf` no longer breaks the Plugins page and plugin loading.
- A plugin that needs a newer Javis no longer shows as loaded on its card.
- "Run now" on a job of an account on hold gives the real reason instead of "the queue is full", and the queue nudge skips that job to start the next one.
- A new job of the owner is no longer merged into a job with the same title of an account on hold.
