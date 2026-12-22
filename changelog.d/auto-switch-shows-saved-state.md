---
bump: patch
title: The Auto switch on a partner card changes as soon as it is saved
---
## vi
### Sửa lỗi
- **Công tắc Auto ở trang Cộng sự đổi ngay khi lưu xong.** Trước đây máy chủ đã lưu nhưng công tắc vẫn hiện trạng thái cũ, chờ tải lại cả danh sách mới đổi. Máy chủ chậm thì chờ vài giây, lượt tải lại hỏng thì công tắc đứng yên như chưa bấm.
- **Lượt tải về trễ không còn đưa công tắc về trạng thái cũ.** Khi bấm Auto cho vài cộng sự liền nhau, một lượt tải danh sách cũ về sau có thể đè lên trạng thái mới hơn.
- **Trình duyệt chặn câu hỏi xác nhận thì trang nói rõ.** Khi bật Auto mà trình duyệt không hiện hộp hỏi lại, trước đây không có gì xảy ra. Giờ có một dòng báo lý do và cách xử lý: tải lại trang rồi thử lại.

## en
### Fixed
- **The Auto switch on the Partners page changes as soon as it is saved.** The server had saved it, but the switch kept showing the old state until the whole list was read again. On a slow server that took seconds, and when that read failed the switch stayed put as if nothing had been pressed.
- **A late list read no longer puts a switch back to its old state.** When Auto was switched for several partners in a row, an older read of the list arriving last could overwrite the newer state.
- **The page says so when the browser blocks the confirmation question.** Turning Auto on did nothing at all when the browser did not show the question. A line now gives the reason and the way out: reload the page and try again.
