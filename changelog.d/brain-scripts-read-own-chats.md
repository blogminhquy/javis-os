---
bump: patch
title: Scripts of a brain read their own customer chats again
---
## vi
### Sửa lỗi
- **Việc tự động chăm khách chạy lại.** Từ bản 0.791.0, việc định kỳ nào dùng script đọc hội thoại khách thì dừng với lỗi "unable to open database file". Giờ script đọc được hội thoại của bộ não mình như trước, không phải sửa gì. Hội thoại của bộ não khác vẫn kín.

## en
### Fixed
- **Automatic customer follow-up runs again.** Since 0.791.0, a scheduled job whose script reads customer chats stopped with "unable to open database file". Such a script now reads its own brain's chats as before, with nothing to change. The chats of other brains stay closed.
