---
bump: patch
title: Pages change at once, without the cross-fade
---
## vi
### Cải thiện
- **Chuyển trang nhanh hơn hẳn, nhất là trên điện thoại.** Bỏ hiệu ứng mờ dần khi đổi trang: trang mới hiện ngay thay vì chờ trình duyệt chụp lại cả màn hình. Đo trên điện thoại giả lập: từ khoảng nửa giây xuống dưới một phần mười giây mỗi lần chuyển.
- **Nền sao nghỉ hẳn khi không ai nhìn.** Đang ở trang quản lý thì màn chính không còn tự kiểm tra lại vài lần mỗi giây; quay về màn chính là nền vẽ lại ngay.

## en
### Improved
- **Changing page is much faster, most of all on a phone.** The cross-fade between pages is gone: the new page shows at once instead of waiting for the browser to snapshot the whole screen. Measured on a simulated phone: from about half a second down to under a tenth of a second per change.
- **The starfield rests completely while out of view.** With a management page in front, the home screen no longer checks again a few times a second; back on the home screen it draws again right away.
