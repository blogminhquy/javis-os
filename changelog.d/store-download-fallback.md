---
bump: patch
title: Installing from the store works with a stale saved token or one store home down
---
## vi
### Sửa lỗi
- **Cài từ kho không còn dừng ở bước tải với lỗi 404:** token GitHub đã lưu mà hết hạn thì GitHub trả 404 như thể không có tệp. Giờ Javis hỏi lại một lần không kèm token, vì tệp trong kho là công khai. Kho chính thức cũng có hai nơi chứa (git.javisos.com và GitHub): nơi này hỏng thì Javis tải ở nơi kia, vẫn đối chiếu dấu vân tay như trước.

## en
### Fixed
- **Installing from the store no longer stops at the download step with a 404:** GitHub answers a stale saved token with 404 as if the file were missing. Javis now asks once more without the token, since store files are public. The official store also has two homes (git.javisos.com and GitHub): when one fails Javis downloads from the other, still checking the published fingerprint.
