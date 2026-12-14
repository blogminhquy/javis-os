---
bump: patch
title: Small fixes from the account and brain reviews
---

## vi

### Bảo mật

- **Trang trạng thái đăng nhập và trang kiểm tra sức khoẻ chỉ đưa chi tiết riêng của chủ máy cho chính chủ.** Tài khoản khác không còn thấy số mã khôi phục 2FA còn lại, bước cài đặt đang dở, hay đường dẫn cài đặt trên máy.
- **Đăng xuất bằng cookie cũ hoặc bịa ra không còn ghi gì xuống đĩa.** Đường đăng xuất mở cho mọi người, nên trước đây ai cũng có thể bắt máy ghi lại file phiên và file thông báo đẩy liên tục.

### Sửa lỗi

- **Brain nằm trên ổ khác, gắn vào thư mục brain bằng liên kết, giờ được tính là brain trong danh sách**, không bị ghi nhận nhầm là thư mục ở ngoài. Đường dẫn trèo ra ngoài qua liên kết đó bằng ".." vẫn bị coi là ở ngoài.
- **Sổ ghi thư mục ngoài danh sách được ghi ở một luồng riêng**, nên yêu cầu không phải chờ ổ đĩa, và lúc sổ được cắt bớt thì không mất hay hỏng dòng nào. Sổ cũng ghi người dùng của lượt khi lời gọi đến từ trung tâm kết nối.

### Cải thiện

- Lệnh cập nhật bản hợp đồng plugin từ chối lưu khi cùng một số phiên bản mà lại rút bớt thứ plugin đang dựa vào.
- Test trang bảo mật so với cookie thật mà trình duyệt giữ, thay vì so với khoá đã băm.
- Thông báo của test bảng phân quyền đường dẫn chỉ đúng lệnh cập nhật.

## en

### Security

- **The sign-in status and the health probe give the owner's own details only to the owner.** Another account no longer sees how many 2FA recovery codes are left, the setup step in progress, or the install paths on the machine.
- **Signing out with a stale or made-up cookie no longer writes to disk.** The sign-out route is open to anyone, so anyone could make the machine rewrite its session file and push file over and over.

### Fixed

- **A brain kept on another drive and linked into the brains folder now counts as a brain of the list**, instead of being recorded as a folder outside it. A path that climbs out through that link with ".." still counts as outside.
- **The record of folders outside the list is written by a thread of its own**, so a request never waits on the disk, and no line is lost or torn while the record is trimmed. It also records the user of the turn when the call comes through the connection hub.

### Improved

- Updating the stored plugin contract refuses to store a promise taken back under the same API number.
- The security tab test compares against the cookies the browsers really hold, not against hashed keys.
- The route access test names the right command to update its table.
