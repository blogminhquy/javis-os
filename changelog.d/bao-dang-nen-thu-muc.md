---
bump: patch
title: A folder download says it is zipping until the download starts
---
## vi
### Sửa lỗi
- **Tải cả thư mục giờ có báo "Đang nén" suốt thời gian chờ.** Trước đây sau khi bấm tải thư mục, màn hình không báo gì cho tới khi file .zip bắt đầu tải về. Với thư mục lớn, quãng chờ đó có thể kéo dài vài chục giây tới vài phút, trông như bấm hụt. Trên điện thoại còn tệ hơn vì nút nằm trong menu đã đóng. Giờ cuối màn hình hiện một dòng báo có số file và dung lượng, và tự tắt khi file bắt đầu tải. Áp dụng cho cả ba chỗ tải thư mục: thanh nút trang Tệp tin, hàng thư mục trong danh sách, và menu ở cây thư mục.

## en
### Fixed
- **A folder download now says "Zipping" for the whole wait.** After you asked for a folder, the screen said nothing until the .zip started to download. For a large folder that wait can be tens of seconds to a few minutes, and it looked like a lost tap. A phone was worse, because the button sits inside a closed menu. A line at the bottom of the screen now gives the file count and the size, and goes away when the download starts. It covers all three places that download a folder: the Files toolbar, a folder row in the list, and the menu in the folder tree.
