---
bump: minor
title: Files sent in chat are kept apart for each account
---
## vi
### Bảo mật
- **File gửi vào khung chat giờ tách riêng theo từng người.** Mỗi tài khoản ngoài chủ máy có một ngăn riêng trong
  thư mục tạm. Cuộc trò chuyện của người này không đọc, không mở lại, không kéo được file của người khác vào nhóm
  hay dự án, kể cả khi biết đúng tên file. Chủ máy vẫn dùng thư mục cũ như trước.
- **File tải lên của tài khoản khác có giới hạn.** Mỗi file tối đa 25MB, mỗi người tối đa 200MB trong mấy ngày gần
  nhất, nên không ai làm đầy ổ đĩa máy chủ được. File của chủ máy không bị giới hạn.

### Cải thiện
- **Tài khoản được cấp quyền có thể gửi file vào khung chat của mình.** Javis đọc được file đó trong cuộc trò
  chuyện của chính họ. Khi chủ máy xoá cuộc trò chuyện đó, file trong ngăn của họ đi theo.

## en
### Security
- **Files sent in chat are now kept apart for each person.** Every account besides the owner has its own part of
  the upload folder. One person's chat cannot read, open again, or pull another person's file into a team or a
  project, even with the exact file name. The owner keeps the same folder as before.
- **Uploads of other accounts are capped.** At most 25MB a file and 200MB a person over the last few days, so nobody
  can fill the server's disk. The owner's uploads have no cap.

### Improved
- **An account that is granted it can send files in its own chat.** Javis reads such a file in that person's own
  chat. When the owner deletes that chat, the files in their part go with it.
