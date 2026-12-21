---
bump: patch
title: Quick partner switches no longer carry other partners' reads
---
## vi
### Sửa lỗi
- **Bấm nhanh qua nhiều cộng sự không còn kéo theo yêu cầu thừa.** Sau bản 0.776.5, mỗi cộng sự vừa bấm lướt qua vẫn để lại một yêu cầu đọc trong lần mở hội thoại kế tiếp. Giờ lần mở kế tiếp chỉ đọc đúng hội thoại đang mở.

### Bảo mật
- **Đăng xuất thì trình duyệt xoá các hội thoại đã lưu tạm.** Trước đó, trên máy dùng chung, nút đăng xuất trong cửa sổ Cài đặt vẫn để lại bản sao hội thoại lưu trong trình duyệt, và cả hai nút đăng xuất (cửa sổ Cài đặt và trang Tài khoản) đều để lại các tin nhắn gần nhất của khung chat chính, cộng sự đang xem và hội thoại gần nhất của từng cộng sự. Giờ những thứ đó được xoá khi đăng xuất. Vài ghi nhớ nhỏ khác, như mục tiêu của hội thoại, vẫn còn lại. Dữ liệu trên máy chủ không đổi.

## en
### Fixed
- **Quick clicks across partners no longer bring extra requests along.** After 0.776.5, every partner clicked past still left one read in the next chat open. The next open now reads only the chat being opened.

### Security
- **Signing out removes the chats kept in the browser.** On a shared machine, the sign-out button in the Settings window used to leave the chat copies kept in the browser, and both sign-out buttons (the Settings window and the Account page) left the main chat's latest messages, the partner on screen and each partner's last chat. These are now removed on sign-out. A few smaller notes, such as a chat's goal, still stay. Nothing changes on the server.
