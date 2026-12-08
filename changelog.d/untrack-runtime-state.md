---
bump: patch
title: Runtime state files are no longer shipped in the repository
---
## vi
### Sửa lỗi
- **Bản phát hành không còn mang theo file trạng thái của máy.** Ba file trạng thái máy tự ghi không còn nằm trong mã nguồn, nên bản cập nhật không chở bản sao của người khác tới máy bạn. Máy bạn vẫn giữ bản của mình.

## en
### Fixed
- **Releases no longer carry machine state files.** Three state files the app writes itself are no longer part of the source, so an update no longer brings someone else's copy to your machine. Your machine keeps its own.
