---
bump: minor
title: Goals run by themselves with one status line in chat and no approval steps
---
## vi
### Thêm mới
- **Dừng, tạm dừng, làm tiếp việc nền bằng lời nói.** Nhắn "tạm dừng việc đó", "làm tiếp đi" hay "hủy việc đó" là Javis làm theo, không cần tìm nút.

### Sửa lỗi
- **Hết cảnh kẹt "Đường file sản phẩm không hợp lệ".** Javis chọn sai chỗ lưu thì tự đổi sang thư mục `exports/` rồi làm tiếp. Việc cũ đang kẹt vì lỗi này, hay đang chờ bấm Cho phép, cũng tự chạy lại.

### Cải thiện
- **Thẻ mục tiêu trong chat chỉ còn một dòng.** Dòng đó ghi việc gì và đang ở trạng thái nào. Bấm mũi tên mới mở chi tiết. Thẻ cũ của cùng một việc tự ẩn.
- **Không còn bước nào chờ bạn duyệt.** Bỏ nút "Đúng ý / Chưa đúng ý" và bước "Cho phép ghi file". Javis nhận việc là làm luôn ở nền, có sản phẩm là báo xong và nói rõ phần nào Javis không tự kiểm được. Chưa đúng ý thì bạn nhắn trong chat hoặc hủy.

## en
### Added
- **Stop, pause and continue background work in words.** Say "pause that", "carry on" or "cancel that" and Javis does it, no button to hunt for.

### Fixed
- **No more getting stuck on "The output file path is not valid".** When Javis picks a place it may not write, it moves the file to the `exports/` folder by itself and carries on. Older work stuck on this, or still waiting for an Allow click, starts again on its own.

### Improved
- **The goal card in chat is now one line.** It says what the work is and what state it is in. The arrow opens the details. Older cards of the same work hide themselves.
- **Nothing waits for your approval any more.** The "That's right / Not quite" buttons and the "Allow writing the file" step are gone. Javis takes the work and runs it in the background, reports done once the output exists, and says plainly which part it could not check itself. If it is not right, say so in chat or cancel.
