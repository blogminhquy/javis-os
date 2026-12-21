---
bump: patch
title: Workflow history is kept from customer bots and checks each run's brain for accounts
---
## vi
### Bảo mật
- **Lịch sử quy trình chỉ cho tài khoản xem lần chạy của brain nó được mở.** Tool `javis_workflow` giờ hỏi quyền brain của từng lần chạy: lần chạy ở brain khác hiện như id không có, danh sách của brain không được mở thì trống. Chủ máy vẫn xem mọi lần chạy như trước.
- **Chatbot trả lời khách không còn dùng được `javis_workflow`.** Trước đây khách lạ có thể nhờ bot liệt kê và đọc các lần chạy quy trình của chủ trong brain của bot. Giờ tool này chỉ dành cho chủ máy.

## en
### Security
- **Workflow history shows an account only the runs of brains it may open.** The `javis_workflow` tool now checks the brain of each run: a run in another brain reads as an unknown id, and the list for a brain the account cannot open is empty. The owner still sees every run as before.
- **Customer bots no longer get `javis_workflow`.** A stranger chatting with a bot could ask it to list and read the owner's workflow runs in the bot's brain. The tool is now owner-only.
