---
bump: patch
title: Download the full update history once on desktop installs
---
## vi
### Sửa lỗi
- **Bản cài trên máy tính không còn tải lẻ từng phần lịch sử từ máy chủ phát hành.** Bộ cài Windows và macOS tải Javis ở dạng gọn, nên mỗi lần xem lại lịch sử thay đổi là hàng nghìn lượt tải nhỏ. Giờ Javis tự tải nốt phần còn thiếu một lần duy nhất (khoảng 100 MB, chạy ngầm vài phút sau khi khởi động), sau đó không cần hỏi máy chủ nữa. Bản Docker không bị ảnh hưởng.

## en
### Fixed
- **Desktop installs no longer fetch their history from the release server piece by piece.** The Windows and macOS installers download Javis in a compact form, so every look at the change history meant thousands of small downloads. Javis now downloads the missing part once (about 100 MB, in the background a few minutes after it starts) and does not need to ask the server again. Docker installs are not affected.
