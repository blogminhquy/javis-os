---
bump: patch
title: Cancelled goals and replaced jobs no longer wait for the owner
---
## vi
### Sửa lỗi
- **Mục tiêu đã huỷ hoặc đã xong không còn chờ bạn.** Yêu cầu ghi file và câu hỏi còn treo của mục tiêu đó được đóng luôn, và Javis không nhắn hỏi thêm về nó. Những cái còn sót từ bản cũ được dọn khi cập nhật.
- **Giao lại một việc đang kẹt thì thẻ cũ tự rời bảng.** Javis lưu trữ thẻ kẹt khi tạo việc mới thay nó, việc nào đang chờ thẻ cũ thì chờ việc mới. Chỉ thay được việc của chính người giao, trong cùng bộ não. Script gọi API dùng trường `supersedes`.

## en
### Fixed
- **A cancelled or finished goal no longer waits for you.** Its open file request and questions are closed with it, and Javis sends no more questions about it. Leftovers from older versions are cleaned up on update.
- **Queueing a stuck job again takes the old card off the board.** Javis archives the stuck card when it creates the job that replaces it, and jobs waiting for the old card wait for the new one. Only the requester's own jobs in the same brain can be replaced. Scripts using the API pass `supersedes`.
