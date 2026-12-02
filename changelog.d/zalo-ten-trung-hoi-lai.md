---
bump: patch
title: Zalo messages no longer go to someone whose name only partly matches
---
## vi
### Sửa lỗi
- **Nhắn Zalo theo tên không còn gửi nhầm người có tên na ná.** Trước đây bảo Javis nhắn "Quý" thì có thể tin đi tới "Quỳnh" vì tên này chứa mẩu chữ đó. Javis giờ chạy javis-zalo 1.15.0: kết quả tìm theo tên ghi rõ khớp đúng cả tên, đúng nguyên chữ hay chỉ một mẩu chữ, và Javis chỉ gửi khi có đúng một cuộc chat an toàn, còn lại thì hỏi anh chị chọn ai. Kết nối Zalo cũ tự chuyển sang bản mới, không cần cài lại.

## en
### Fixed
- **A Zalo message sent by name no longer reaches someone with a similar name.** Asking Javis to message "Quy" could reach "Quynh", whose name contains those letters. Javis now runs javis-zalo 1.15.0: a name search says whether each hit matched the whole name, whole words or only part of a word, and Javis sends only when exactly one chat is safe; otherwise it asks you which one. Existing Zalo connections move to the new version on their own, no reinstall.
