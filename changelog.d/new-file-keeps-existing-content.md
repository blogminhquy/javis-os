---
bump: patch
title: Creating or renaming a file no longer replaces another file of the same name
---
## vi
### Sửa lỗi
- **Tạo tệp mới trùng tên không còn xoá trắng tệp cũ.** Trước đây bấm "Tệp mới" rồi gõ đúng tên một tệp đang có thì tệp đó mất hết nội dung mà không hỏi lại. Giờ Javis báo tên đã có ngay trong ô đặt tên và giữ nguyên tệp cũ.
- **Đổi tên trùng tên tệp khác không còn làm mất tệp kia.** Javis từ chối và mời đặt tên khác, cả ở trang Tệp lẫn cây ghi chú.
- **Tạo thư mục, tạo tệp, đổi tên báo lỗi rõ ràng.** Ô đặt tên là hộp của Javis thay cho hộp hỏi của trình duyệt, lỗi hiện ngay tại chỗ và giữ lại tên đang gõ.

## en
### Fixed
- **A new file with a name already in use no longer wipes the old file.** "New file" followed by the name of an existing file used to empty that file without asking. Javis now says the name is taken, right in the name box, and leaves the old file alone.
- **Renaming onto another file's name no longer destroys that file.** Javis refuses and asks for another name, on the Files page and in the notes tree.
- **New folder, new file and rename now say what went wrong.** The name box is Javis's own dialog instead of the browser prompt; an error shows in place and keeps what was typed.
