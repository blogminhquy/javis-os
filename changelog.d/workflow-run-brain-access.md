---
bump: patch
title: Workflow history shows an account only the runs of brains it may open
---
## vi
### Bảo mật
- **Lịch sử quy trình chỉ cho tài khoản xem lần chạy của brain nó được mở.** Tool `javis_workflow` giờ hỏi quyền brain của từng lần chạy: lần chạy ở brain khác hiện như id không có, danh sách của brain không được mở thì trống. Chủ máy vẫn xem mọi lần chạy như trước.

## en
### Security
- **Workflow history shows an account only the runs of brains it may open.** The `javis_workflow` tool now checks the brain of each run: a run in another brain reads as an unknown id, and the list for a brain the account cannot open is empty. The owner still sees every run as before.
