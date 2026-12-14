---
bump: patch
title: Windows no longer pops "Can not find script file" every minute after Javis is removed or moved
---
## vi
### Sửa lỗi
- **Hết cửa sổ "Can not find script file ... javis-watchdog.vbs" bật lên mỗi phút trên Windows.** Gỡ Javis giờ xoá luôn tác vụ canh server trong Task Scheduler. Tác vụ cũ hoặc đang trỏ vào thư mục cũ được Javis tự đăng ký lại khi khởi động, và nếu tệp chạy bị mất (xoá thư mục, phần mềm diệt virus cách ly) thì Windows lặng lẽ bỏ qua thay vì hiện hộp lỗi.

## en
### Fixed
- **No more "Can not find script file ... javis-watchdog.vbs" box every minute on Windows.** Uninstalling Javis now also removes its watchdog task in Task Scheduler. An old task, or one pointing at a folder Javis no longer runs from, is registered again when Javis starts, and if the runner script goes missing (folder deleted, antivirus quarantine) Windows skips it quietly instead of showing an error box.
