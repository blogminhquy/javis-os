---
bump: minor
title: Javis Store updates every pack in one go and its update notice reaches the bell
---
## vi
### Thêm mới
- **Nút "Cập nhật tất cả" trong Javis Store.** Khi từ 2 gói đã cài có bản mới, băng báo ở đầu trang Store có thêm một nút. Bấm vào là thấy danh sách từng gói kèm số bản cũ và bản mới, gói nào có chạy mã đều ghi rõ, xác nhận một lần là Javis cập nhật lần lượt hết.
- **Gói đang bật vẫn bật, gói đang tắt vẫn tắt.** Gói thay cho một gói khác thì danh sách ghi rõ tên gói bị thay. Gói nào tải về khác với thông tin kho công bố, hoặc có trợ lý nằm ở bộ não khác, thì Javis bỏ qua riêng gói đó và nói lý do ngay trong danh sách, các gói còn lại vẫn cập nhật.

### Sửa lỗi
- **Thông báo "Store có bản mới" không còn bị lọc mất.** Trước đây nếu nhóm "Cập nhật" đặt ở mức "Đáng chú ý trở lên" thì thông báo này bị xếp vào mục đã lọc và coi như đã đọc. Giờ nó hiện ở chuông như bình thường. Bản mới nào từng bị lọc sẽ được báo lại một lần.
- **Để dashboard mở cả ngày vẫn nhận được thông báo bản mới.** Trước đây Javis chỉ kiểm lúc tải lại trang. Giờ nó kiểm cả khi trang đang mở, vẫn tối đa 6 giờ một lần và không chạy gì khi không ai mở Javis.

## en
### Added
- **An "Update all" button in the Javis Store.** When two or more installed packs have a new version, the banner at the top of the Store gets one more button. It lists every pack with its old and new version, marks the ones that run code, and after one confirm Javis updates them one after another.
- **Packs that are on stay on, packs that are off stay off.** A pack that replaces another one names the replaced pack in the list. A pack whose download differs from what the store lists, or whose assistants live in another brain, is skipped on its own with the reason shown in the list, and the other packs still update.

### Fixed
- **The "Store has updates" notice is no longer filtered away.** With the "Updates" group set to "Important and up" the notice was filed under Filtered and counted as read. It now shows in the bell as usual. A new version that was filtered before is announced once more.
- **A dashboard left open all day still gets the update notice.** Javis only checked when the page was reloaded. It now also checks while the page is open, still at most once every 6 hours and never when nobody has Javis open.
