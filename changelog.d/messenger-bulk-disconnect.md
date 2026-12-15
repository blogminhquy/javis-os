---
bump: minor
title: Disconnect several Facebook Pages at once, and pick Messenger or Messenger + Instagram before logging in
---
## vi
### Thêm mới
- **Gỡ nhiều Fanpage một lượt.** Cửa sổ Fanpage đã kết nối có ô tích ở mỗi Trang, ô "Chọn tất cả" và nút "Gỡ đã chọn". Chọn tất cả chỉ tích các Trang đang hiện theo ô tìm, nên tìm một App ID rồi chọn tất cả là gỡ đúng các Trang của App đó. Cuối cùng báo bao nhiêu Trang đã gỡ, bot nào đã tắt và Trang nào lỗi.
- **Nút Nối Instagram trên từng Trang** chưa gắn Instagram: mở sẵn form kết nối với App của Trang và lựa chọn Messenger + Instagram.

### Cải thiện
- **Form kết nối Meta gọn lại.** Chọn "Nối những gì" bằng hai thẻ: Messenger (mọi app dùng được, chọn sẵn) hoặc Messenger + Instagram, rồi một nút Đăng nhập Facebook. App Meta mới chưa có quyền Instagram không còn bị Facebook báo "Invalid Scopes" ngay lần đăng nhập đầu. Bỏ nút Huỷ (đã có dấu X), "Dán token" thành dòng chữ nhỏ.
- **Đăng nhập lại không đổi chế độ bình luận** của Trang đã nối: ô Bình luận Fanpage trong form chỉ áp cho Trang mới, nên chuyển Trang sang App khác hay thêm Instagram không làm mất lựa chọn trên từng thẻ.

## en
### Added
- **Disconnect several Facebook Pages at once.** The connected Pages dialog has a tick box on each Page, a "Select all" box and a "Disconnect selected" button. Select all ticks only the Pages the search shows, so searching an App ID then selecting all removes just that app's Pages. The end shows how many were removed, which bots switched off and which Pages failed.
- **A Connect Instagram button on each Page** without Instagram: it opens the connect form with the Page's app and Messenger + Instagram already picked.

### Improved
- **A tidier Meta connect form.** "What to connect" is two choice cards: Messenger (works with any app, picked by default) or Messenger + Instagram, then one Log in with Facebook button. A new Meta app without Instagram permissions no longer gets "Invalid Scopes" from Facebook on its very first login. The Cancel button is gone (the dialog has its X) and "Paste a token" is a small link.
- **Logging in again keeps each connected Page's comment mode**: the form's comment picker applies to new Pages only, so moving Pages to another app or adding Instagram keeps what each card says.
