---
bump: patch
title: Docker updates download only what changed again
---
## vi
### Cải thiện
- **Bản Docker mới tải nhẹ trở lại:** image mới dùng lại các lớp của bản trước, nên mỗi lần cập nhật chỉ tải phần thay đổi (thường vài chục MB) thay vì gần 1GB.

## en
### Improved
- **Docker updates are light again:** a new image reuses the layers of the previous one, so an update downloads only what changed (usually a few tens of MB) instead of almost 1 GB.
