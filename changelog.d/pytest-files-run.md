---
bump: patch
title: Eleven test files written for pytest now really run in CI
---

## vi

### Sửa lỗi

- Mười một file test viết kiểu pytest trước nay không chạy bài nào trong CI mà vẫn báo xanh. Giờ mỗi file tự gọi pytest khi chạy, và một bài kiểm mới báo đỏ nếu file test nào thiếu đoạn này.

### Cải thiện

- Dựng lại chỉ mục trí nhớ khi một ghi nhớ đổi nhanh hơn khoảng ba lần với bộ não có vài nghìn ghi nhớ.

## en

### Fixed

- Eleven test files written for pytest ran none of their tests in CI and still showed green. Each now hands itself to pytest when run, and a new check fails when a test file lacks that.

### Improved

- Rebuilding the memory index after one memory changes is about three times faster in a brain with a few thousand memories.
