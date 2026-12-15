---
bump: minor
title: Files sent in chat are kept apart for each account
---
## vi
### Bảo mật
- **File gửi vào khung chat giờ tách riêng theo từng người.** Mỗi tài khoản ngoài chủ máy có một ngăn riêng trong
  thư mục tạm. Cuộc trò chuyện của người này không đọc, không mở lại, không kéo được file của người khác vào nhóm
  hay dự án, kể cả khi biết đúng tên file. Chủ máy vẫn dùng thư mục cũ như trước.

### Cải thiện
- **Tài khoản được cấp quyền có thể gửi file vào khung chat của mình.** Javis đọc được file đó trong cuộc trò
  chuyện của chính họ. Xoá cuộc trò chuyện thì file trong ngăn của họ đi theo.

## en
### Security
- **Files sent in chat are now kept apart for each person.** Every account besides the owner has its own part of
  the upload folder. One person's chat cannot read, open again, or pull another person's file into a team or a
  project, even with the exact file name. The owner keeps the same folder as before.

### Improved
- **An account that is granted it can send files in its own chat.** Javis reads such a file in that person's own
  chat. Deleting the chat removes the files from their part with it.
