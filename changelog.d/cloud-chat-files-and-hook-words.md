---
bump: patch
title: Cloud chats keep showing sent files and say when a project hook blocks a message
---
## vi
### Sửa lỗi
- **Mở lại chat chạy trên cloud vẫn thấy ảnh và tệp đã gửi.** Trước đây tải lại trang thì tin chỉ còn chữ. Tệp giữ 3 ngày như chat trên máy. Tin gửi trước bản này không lấy lại được.
- **Dự án tự chặn tin thì Javis nói rõ.** Khi một hook trong dự án chặn tin gửi cho Claude trên cloud, chat ghi lý do hook đưa ra và có nút mở chat mới, thay vì hiện một câu tiếng Anh như thể Claude trả lời.
- **Nút "Mở chat mới cùng dự án" dưới ô nhập không còn chuyển chat sang chạy trên máy.**

## en
### Fixed
- **Pictures and files you sent stay visible when you reopen a cloud chat.** Until now a reload left only the words. Files stay for 3 days, as in chats on this machine. Messages sent before this version cannot get theirs back.
- **Javis says so when a project blocks a message.** When a hook in the project refuses a message to Claude in the cloud, the chat gives the reason of the hook and a button for a new chat, instead of an English line that looked like an answer of Claude.
- **The "New chat with this project" button under the message box no longer moves the chat to this machine.**
