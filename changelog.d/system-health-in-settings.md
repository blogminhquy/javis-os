---
bump: minor
title: System health is back, in Settings, and two unused files no longer load at start
---

## vi

### Thêm mới
- Cài đặt, tab Cập nhật có nút **Xem sức khoẻ hệ thống**: quét lỗi của việc nền trong 24 giờ qua (gom theo nguyên nhân) và xem danh sách lỗi giao diện mà trình duyệt của người dùng gửi về, kèm nút xoá danh sách. Hai phần này vốn nằm ở trang Công việc cũ, từ khi có trang Nhiệm vụ thì không còn chỗ nào mở được. Sự cố đang mở vẫn xem và đóng ở trang Nhiệm vụ.

### Cải thiện
- Hai file không còn trang nào dùng thôi tải mỗi lần mở app, mã lúc mở app nhẹ thêm 16 KB. Phần sức khoẻ hệ thống chỉ tải và chỉ hỏi máy chủ khi bạn bấm mở.
- Bỏ form tự thêm theo dõi trang bằng tay của trang Việc định kỳ cũ (đã không mở được từ lâu). Theo dõi trang vẫn tạo bằng lời trong chat, kể cả trang cần đăng nhập, và vẫn canh ngay, tạm dừng, xoá ở trang Nhiệm vụ.

## en

### Added
- Settings, the Updates tab, has a **Show system health** button: it scans the background failures of the last 24 hours (grouped by cause) and lists the interface errors that users' browsers sent back, with a button to clear the list. Both used to live on the old Work page, and nothing could open them since the Tasks page replaced it. Open incidents are still listed and closed on the Tasks page.

### Improved
- Two files that no page used any more no longer load every time the app opens, so start-up code is 16 KB lighter. System health loads, and asks the server, only when you open it.
- The hand-made page watch form of the old Recurring work page is removed (it could not be opened for a long time). A page watch is still created by asking in chat, also for a page that needs a sign-in, and is still checked, paused and deleted on the Tasks page.
