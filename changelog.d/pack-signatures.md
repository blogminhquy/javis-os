---
bump: minor
title: Signed Store packs and a way back to the previous version
---
## vi
### Thêm mới
- **Quay lại bản trước của một gói.** Cập nhật gói xong, bản cũ được giữ lại; thẻ gói trên Store có nút "Quay lại bản trước", bấm lần nữa là lên lại bản mới.
- **Cập nhật hỏng thì tự trả lại bản đang chạy**, không để gói nửa vời.

### Bảo mật
- **Sẵn sàng cho gói có chữ ký.** Khi Javis có khoá của kho, gói từ Store sai hoặc thiếu chữ ký không được cài và được ghi vào nhật ký bảo mật. Hiện chưa có khoá nào nên Store chạy như cũ.

## en
### Added
- **Go back to a pack's previous version.** An update now keeps the old version; the pack's Store card has a "Back to the previous version" button, and pressing it again moves forward.
- **A failed update puts the running version back** by itself instead of leaving the pack half installed.

### Security
- **Ready for signed packs.** Once Javis holds the store's key, a Store pack with a wrong or missing signature is not installed and is written to the security log. No key ships yet, so the Store works as before.
