---
bump: patch
title: The Store no longer calls a pack the latest when it could not check
---
## vi
### Sửa lỗi
- **Javis Store không còn báo nhầm "đang là bản mới nhất".** Khi mã của gói trả phí hết hiệu lực, thẻ gói nói rõ cần đăng nhập lại để lấy bản mới, kèm nút Đăng nhập lại, và cập nhật được ngay sau khi đăng nhập. Mất mạng thì thẻ báo chưa kiểm tra được.

## en
### Fixed
- **The Javis Store no longer says "this is the latest" by mistake.** When the code of a paid pack stops working, its card says to sign in again to get new versions, with a Sign in again button, and you can update right after signing in. Without a network the card says it could not check.
