---
bump: minor
title: Reclaim Codex database space when idle
---
## vi
### Cải thiện
- **Javis tự thu gọn dữ liệu Codex khi máy rảnh** trên Docker Compose dùng ổ riêng mặc định. Khi hai tệp vượt 2 GB, Javis chỉ dọn phiên đủ điều kiện đã kết thúc hơn 7 ngày và không còn nhật ký gốc. Javis kiểm tra bản sao lưu trước khi thay dữ liệu và thử lại sau nếu Codex đang bận.

## en
### Improved
- **Javis reclaims Codex storage while idle** on standard private Docker Compose volumes. When the two databases exceed 2 GB, only eligible completed sessions older than seven days without a rollout are pruned. Javis verifies a recovery copy before switching files and retries later if Codex is busy.
