---
bump: patch
title: An assistant with Auto on stays inside its own role
---
## vi
### Sửa lỗi
- **Trợ lý bật Auto không còn làm việc ngoài vai.** Trước đây mỗi lần tự thức, trợ lý nào cũng quét mọi nguồn đã kết nối và đọc chung chuyện bạn vừa bàn với Javis, nên trợ lý vai hẹp hay nhặt việc của trợ lý khác rồi báo cáo ngày này qua ngày khác. Giờ vai của trợ lý là ranh giới của lượt tự thức.
- **Việc ngoài vai chỉ được nhắc một câu khi sắp gây hại.** Trợ lý không tự làm, không tự hẹn giờ kiểm lại cho việc đó. Muốn trợ lý lo thêm việc gì, ghi vào dòng Vai trò của nó.

## en
### Fixed
- **An assistant with Auto on no longer does work outside its role.** Before, every assistant scanned every connected source on each self-wake and read the same talk you had with Javis, so a narrow assistant picked up another one's work and reported on it day after day. The assistant's role is now the boundary of a self-wake.
- **Work outside the role gets one sentence, and only when harm is near.** The assistant does not act on it or set a check-back for it. To have an assistant look after more, write it into its Role line.
