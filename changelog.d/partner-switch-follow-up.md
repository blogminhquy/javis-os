---
bump: patch
title: Quick partner switches no longer carry other partners' reads
---
## vi
### Sửa lỗi
- **Bấm nhanh qua nhiều cộng sự không còn kéo theo yêu cầu thừa.** Sau bản 0.776.5, mỗi cộng sự vừa bấm lướt qua vẫn để lại một yêu cầu đọc trong lần mở hội thoại kế tiếp. Giờ lần mở kế tiếp chỉ đọc đúng hội thoại đang mở.
- **Đăng xuất thì trình duyệt quên hội thoại gần nhất của từng cộng sự.** Trước đó danh sách này (chỉ gồm mã hội thoại, không có nội dung) còn nằm lại trên máy dùng chung.

## en
### Fixed
- **Quick clicks across partners no longer bring extra requests along.** After 0.776.5, every partner clicked past still left one read in the next chat open. The next open now reads only the chat being opened.
- **Signing out makes the browser forget each partner's last chat.** That list (chat ids only, no content) used to stay behind on a shared machine.
