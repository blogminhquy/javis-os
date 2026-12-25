---
bump: patch
title: Reconnect shows the QR code on every connection that signs in by QR
---
## vi
### Sửa lỗi
- **Kết nối từ Kho đăng nhập bằng mã QR nay đăng nhập lại được ngay trên thẻ.** Trước đây chỉ Zalo có mã QR, các kết nối khác mở ra khung đổi key trống. Quét xong thì chính kết nối đó sống lại, tên, quyền và công cụ đã chặn giữ nguyên.
- **Quét nhầm tài khoản khác hoặc huỷ giữa chừng thì không mất gì.** Javis báo rõ và phiên đăng nhập cũ còn nguyên.
- **Đèn trạng thái được kiểm lại ngay sau khi quét,** cả với Zalo.

## en
### Fixed
- **Store connections that sign in by QR code can now sign in again right from their card.** Only Zalo showed the QR code before, the others opened an empty key form. After the scan that same connection works again, with its name, permissions and blocked tools kept.
- **Scanning another account or cancelling loses nothing.** Javis says so, and the old session stays as it was.
- **The status light is checked again right after the scan,** for Zalo too.
