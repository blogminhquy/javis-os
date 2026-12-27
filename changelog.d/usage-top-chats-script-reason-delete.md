---
bump: patch
title: The Usage page lists the chats that used the most tokens, and a blocked script says why
---

## vi

### Cải thiện

- Trang Mức dùng có thêm bảng "Đoạn chat ngốn nhất", bấm vào tên là mở đúng đoạn đó. Không có nút bật tắt nào phải chỉnh (#2659).
- Script chạy theo lịch mà mở dữ liệu của bộ não khác giờ báo rõ là do các bộ não đóng với nhau và phải làm gì, thay vì chỉ hiện lỗi SQLite khó hiểu (#2743).

### Sửa lỗi

- Xoá một kết nối (ví dụ Zalo tên "shop") không còn xoá nhầm phiên đăng nhập của kết nối có tên gần giống ("shop 2").

## en

### Improved

- The Usage page has a new table, "Hungriest chats"; tap a name to open that chat. There is no switch to set (#2659).
- A scheduled script that opens the data of another brain now says that brains are closed to each other and what to do, instead of only an unclear SQLite error (#2743).

### Fixed

- Deleting a connection (a Zalo account named "shop", say) no longer deletes the sign-in of one with a similar name ("shop 2").
