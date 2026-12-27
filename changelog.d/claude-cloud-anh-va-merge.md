---
bump: minor
title: Claude cloud chats take images, cloud pull requests merge from the chat, and chat images are compressed
---

## vi

### Thêm mới

- **Gửi ảnh cho Claude trên cloud.** Dán hoặc đính kèm ảnh ở tin đầu và các tin sau, Claude xem được ngay trong phiên. Mỗi tin khoảng 3 MB ảnh, Javis tự thu nhỏ khi ảnh nặng.
- **Nút Merge PR ngay trong chat cloud.** CI đạt thì bấm một lần là gộp. CI chưa đạt hoặc PR xung đột thì Javis nói rõ lý do.

### Cải thiện

- **Ảnh trong khung chat nhẹ hơn hẳn.** Javis đổi ảnh sang WebP, cạnh dài tối đa 1920, trước khi tải lên và lưu. Ảnh GIF và SVG giữ nguyên.
- **Đăng ảnh WebP lên Trang Facebook.** Javis tự chuyển sang JPEG hoặc PNG trước khi đăng.

## en

### Added

- **Send images to Claude in the cloud.** Paste or attach them in the first message or any later one, and Claude sees them in the session. About 3 MB of images per message, Javis shrinks heavy ones for you.
- **Merge PR button in cloud chats.** Once CI has passed, one press merges. If CI has not passed or the PR has conflicts, Javis tells you why.

### Improved

- **Chat images are much lighter.** Javis turns them into WebP, longest edge 1920, before they are uploaded and stored. GIF and SVG images stay as they are.
- **Post WebP images to a Facebook Page.** Javis converts them to JPEG or PNG first.
