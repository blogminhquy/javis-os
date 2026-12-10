---
bump: patch
title: Installing a pack or plugin zip on Windows no longer fails on deep paths
---
## vi
### Sửa lỗi
- **Cài gói trên Windows không còn báo FileNotFoundError.** Gói có thư mục lồng sâu (ví dụ skill nhiều tầng) từng vượt giới hạn 260 ký tự đường dẫn của Windows lúc soi gói. Thư mục tạm giờ ngắn hơn 48 ký tự, áp dụng cho cả cài gói lẫn cài plugin từ tệp zip.

## en
### Fixed
- **Installing a pack on Windows no longer fails with FileNotFoundError.** A pack with deeply nested folders (such as a multi-level skill) went past the Windows 260-character path limit during preview. The temporary folder is now 48 characters shorter, for both pack installs and plugin zip installs.
