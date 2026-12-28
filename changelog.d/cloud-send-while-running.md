---
bump: minor
title: Send more to a cloud chat while it runs, with a quieter bar
---
## vi
### Thêm mới
- **Gửi thêm lệnh khi chat trên cloud đang chạy.** Với Claude, tin vào thẳng phiên đang làm: Claude đọc ở bước kế tiếp, hoặc làm ngay sau đó. Codex chưa nhận tin giữa chừng, nên Javis giữ tin lại rồi chạy ngay khi xong lượt. Bấm **Gửi ngay** để ngắt lượt đang chạy và làm tin đó trước.
- **Gửi được nhiều tin và cả ảnh, tệp.** Tin đang chờ thu hồi được, và không mất khi tải lại trang hay khi Javis khởi động lại. Tin có ảnh gửi Claude cũng chờ xong lượt rồi mới chạy.
### Cải thiện
- **Bỏ dòng thông báo dưới ô nhập khi đang chạy trên cloud.** Thay vào đó là một icon ở cuối thanh **Trên cloud**, bấm để mở đúng phiên bên Claude. Với Codex, icon mở trang Codex của ChatGPT. Nhánh, CI và nút xem thay đổi nằm trong bảng mở từ **Trên cloud**. Dòng đó giờ chỉ hiện khi có lỗi hoặc có việc cần bạn làm.

## en
### Added
- **Send more while a cloud chat is running.** With Claude, the message goes straight into the session at work: Claude reads it at its next step, or handles it right after. Codex takes no message halfway, so Javis holds it and runs it as soon as the turn ends. Press **Send now** to cut the running turn short and have it done first.
- **Several messages, pictures and files too.** A message that still waits can be taken back, and it survives a reload of the page or a restart of Javis. A message with pictures for Claude also waits for the turn to end.
### Improved
- **No more notice under the message box while a cloud chat runs.** One icon at the end of the **Cloud** bar opens that very session on Claude instead. With Codex it opens the Codex page of ChatGPT. The branch, CI and the changes are in the panel behind **Cloud**. The line now appears only when something went wrong or needs you.
