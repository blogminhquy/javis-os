---
bump: patch
title: A coworker at work can still read Javis's settings after a save
---
## vi
### Sửa lỗi
- **Cộng sự không còn mất quyền đọc cài đặt giữa chừng.** Từ bản 0.791.0, trên bản Docker và một số máy Linux, mỗi lần Javis
  lưu cài đặt thì cộng sự đang làm dở nhận "Permission denied" với tệp cài đặt cho tới hết lượt, nên việc cần kết nối của
  Javis, như đẩy bài lên GitHub, bị hỏng ở bước cuối. Giờ lượt đang chạy đọc được luôn bản vừa lưu. Bộ não khác và kho chung
  vẫn đóng, và cộng sự chỉ được đọc tệp cài đặt, không sửa được.

## en
### Fixed
- **A coworker no longer loses the settings in the middle of its work.** Since 0.791.0, on the Docker image and some Linux
  machines, every time Javis saved its settings a coworker already at work got "Permission denied" on the settings file until
  its turn ended, so work that needs a connection of Javis's, such as pushing an article to GitHub, failed at the last step.
  A running turn now reads the version just saved. Other brains and the shared stores stay closed, and a coworker can only
  read the settings file, not change it.
