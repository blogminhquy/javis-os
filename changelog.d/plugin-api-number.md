---
bump: patch
title: Plugins get an API number, and a plugin built for a newer Javis is not loaded
---
## vi
### Cải thiện
- **Phần lõi mà plugin dựa vào giờ có một con số riêng.** Plugin ghi được trong `plugin.yaml` là nó cần số nào (`requires_api`). Plugin viết cho bản Javis mới hơn sẽ không được nạp, và thẻ của nó nói rõ là cần cập nhật Javis, thay vì nạp lên rồi lỗi giữa chừng.
- **Sửa lõi không còn lặng lẽ làm hỏng gói đã cài.** Javis có bộ kiểm tra tự báo khi một thứ plugin đang dùng bị bỏ hoặc đổi tên.

## en
### Improved
- **The part of Javis that plugins rely on now has its own number.** A plugin can state in `plugin.yaml` which number it needs (`requires_api`). A plugin written for a newer Javis is not loaded, and its card says Javis needs an update, instead of loading and failing halfway.
- **A change to Javis can no longer quietly break an installed pack.** A check now reports when something a plugin uses is removed or renamed.
