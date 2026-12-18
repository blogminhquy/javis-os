---
bump: minor
title: Limit Codex session storage and show local AI storage budgets
---
## vi
### Cải thiện
- **Các việc chỉ cần một câu trả lời từ Codex** như gợi ý tin nhắn và đánh giá phản hồi không còn lưu thêm phiên. Nhật ký mặc định giữ tối đa 1 GB mỗi tài khoản sau khi dọn, trừ các tệp vừa ghi trong giờ qua.
- Trang Tài nguyên máy báo khi dữ liệu AI vượt ngưỡng. Có thể bật thu gọn cơ sở dữ liệu Codex khi khởi động, kèm bản sao để khôi phục.

## en
### Improved
- **One-shot Codex tasks** such as suggesting a next message and reviewing a reply no longer save a session. Daily log cleanup now targets 1 GB per account by default and protects files written in the last hour.
- Machine resources shows local AI storage warnings. Optional startup maintenance can compact Codex databases and keep a rollback copy.
