---
bump: patch
title: Javis records when a folder outside the brain list is used as a brain
---
## vi
### Cải thiện
- **Javis ghi lại khi một thư mục ngoài danh sách Brain được dùng làm Brain.** Bình thường Brain là thư mục nằm ngay trong thư mục chứa các Brain, nhưng Javis vẫn nhận cả thư mục ở chỗ khác. Giờ mỗi lần như vậy được ghi một dòng vào file `brain_outside.jsonl` trong thư mục dữ liệu của Javis (chỉ có đường dẫn, không có nội dung file). Chưa có gì bị chặn, mọi thứ chạy như cũ.

## en
### Improved
- **Javis records when a folder outside the brain list is used as a brain.** A brain normally sits directly inside the brains folder, but Javis also accepts a folder kept elsewhere. Each such use now writes one line to `brain_outside.jsonl` in Javis's data folder (paths only, never file contents). Nothing is blocked yet and everything runs as before.
