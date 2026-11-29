---
bump: patch
title: Muse agents run on the model they are set to
---
## vi
### Sửa lỗi
- **Cộng sự chạy Muse dùng đúng model đã chọn.** Trước đây mọi lượt đều bị ép về `muse-1`, nên cộng sự đặt `muse-wonder-1.0` gọi tool không được và việc nhóm báo lỗi "bỏ qua tool bắt buộc".
- **Muse gọi tool ổn định hơn.** Khi Muse trả lời bằng một khối JSON trần ở cuối câu thay vì khối quy ước, Javis vẫn nhận ra lệnh gọi tool, miễn là tên tool nằm trong danh sách được cấp.
- **Danh sách model của thẻ Muse lấy từ gateway**, nên model nào gateway công bố thì chọn được trên trang Model.

## en
### Fixed
- **Assistants on Muse use the model they are set to.** Every turn used to be forced to `muse-1`, so an assistant set to `muse-wonder-1.0` could not call tools and team jobs failed with "skipped the required tool".
- **Muse calls tools more reliably.** When Muse ends its reply with a bare JSON call instead of the agreed block, Javis still reads it, as long as the tool is one it was offered.
- **The Muse card's model list comes from the gateway**, so any model the gateway publishes can be picked on the Models page.
