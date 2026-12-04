---
bump: patch
title: Video renders queue up instead of freezing a Docker server
---
## vi
### Sửa lỗi
- **Render nhiều video cùng lúc không còn làm treo máy chủ Docker.** Mỗi lần chỉ 2 lệnh xuất video chạy, các lệnh sau tự xếp hàng. Lệnh nhẹ như cắt khung hình hay đổi âm thanh vẫn chạy ngay.
- Khi hết RAM, ffmpeg bị dừng trước, Javis vẫn trả lời được. Đổi số lệnh chạy cùng lúc bằng biến `JAVIS_FFMPEG_MAX`.

## en
### Fixed
- **Rendering several videos at once no longer freezes a Docker server.** Only 2 video encodes run at a time and the rest queue up. Light calls such as grabbing a frame or converting audio still run right away.
- When memory runs out, ffmpeg is stopped first and Javis keeps answering. Change how many encodes run at once with `JAVIS_FFMPEG_MAX`.
