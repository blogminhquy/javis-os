---
bump: patch
title: Invite links survive a reload, another browser and a new link in the same tab
---
## vi
### Sửa lỗi
- **Link mời không còn hỏng giữa chừng.** Tải lại trang, bấm "Mở bằng trình duyệt" từ Zalo, hay mở link mới ngay trong tab đang mở đều dùng được.
- **Link gửi ra ngoài dùng đúng địa chỉ** khi bạn đang bật truy cập từ xa bằng Cloudflare, kể cả khi chưa đặt tên miền trong Cài đặt.
### Cải thiện
- **Đặt xong mật khẩu thì trang hiện tên đăng nhập** để lần sau vào bằng máy khác. Ai mở lại link đã dùng thì có nút Đăng nhập, link bị cắt mất phần cuối thì trang nói rõ cách làm.

## en
### Fixed
- **Invite links no longer break half way.** Reloading the page, "Open in browser" from a chat app, and a new link opened in the same tab all work.
- **Links sent out carry the right address** while remote access through Cloudflare is on, even with no domain set in Settings.
### Improved
- **Once the password is set, the page shows the sign-in name** for the next device. Whoever opens a used link again gets a Sign in button, and a link that lost its end says what to do.
