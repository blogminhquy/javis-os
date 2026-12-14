---
bump: patch
title: Keep accounts besides the owner's, and always ask them to sign in
---

## vi

### Cải thiện
- **Nền cho việc nhiều người dùng chung một máy Javis**: lõi giờ lưu được tài khoản của người khác ngoài chủ máy, mỗi người đăng nhập bằng tên và mật khẩu riêng trên cùng màn đăng nhập. Javis chưa có màn tạo tài khoản, phần đó thuộc gói cài thêm ra sau, nên máy một người không thay đổi gì.

### Bảo mật
- **Máy có người thứ hai thì luôn bắt đăng nhập**: kể cả khi mở ngay trên chính máy đó, và chủ máy không tắt đăng nhập được cho tới khi xoá các tài khoản kia.
- **Khoá hoặc xoá một tài khoản là có hiệu lực ngay**: các thiết bị đang đăng nhập của người đó bị đăng xuất, mã truy cập API của họ bị từ chối. Dữ liệu họ tạo vẫn còn.
- **Thiết bị của ai người đó quản**: thẻ Bảo mật chỉ liệt kê và đăng xuất thiết bị của chính tài khoản đang xem. Chủ máy đổi mật khẩu chỉ đăng xuất thiết bị của chủ máy.

## en

### Improved
- **Groundwork for several people sharing one Javis**: the core can now keep accounts besides the owner's, each signing in with its own name and password on the same sign-in screen. Javis has no screen that creates an account yet, that belongs to an add-on coming later, so a single-user install is unchanged.

### Security
- **An install with a second person always asks for sign-in**: also when opened on the machine itself, and the owner cannot turn sign-in off until those accounts are removed.
- **Locking or removing an account takes effect at once**: that person's signed-in devices are signed out and their API tokens are refused. What they created stays.
- **Each account manages its own devices**: the Security tab lists and signs out only the devices of the account looking at it. The owner changing their password signs out the owner's devices only.
