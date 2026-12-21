---
bump: minor
title: Invite and reset links can go straight to the person's own linked chat
---
## vi
### Thêm mới
- **Link đặt mật khẩu gửi thẳng vào Telegram hay Zalo của chính người đó.** Gói quản lý người dùng giờ nhờ Javis gửi link mời hay link đặt lại mật khẩu vào chat riêng người đó đã gắn với bot của chủ, nên người bấm đặt lại không bao giờ thấy link. Không gửi được thì không tạo link nào và mật khẩu cũ còn nguyên.
- **Gói có thể để lại thông báo trong chuông của một người.** Chỉ người đó thấy, chủ máy không thấy.

### Sửa lỗi
- **Kết quả việc nền của nhân viên giờ tới được Telegram hay Zalo đã gắn của họ.** Trước đây nó bị chặn vì chat đó không nằm trong danh sách của chủ, nên chỉ nằm trong chuông.

## en
### Added
- **Password links go straight to the person's own Telegram or Zalo.** A user-management pack can now have Javis send an invite or reset link to the private chat that person linked with the owner's bot, so whoever pressed reset never sees the link. If it cannot be sent, no link is made and the old password stays.
- **A pack can leave a notice in one person's bell.** Only that person sees it, not the owner.

### Fixed
- **Background results of other accounts now reach their linked Telegram or Zalo chat.** They were refused because that chat is not on the owner's list, so they only showed in the bell.
