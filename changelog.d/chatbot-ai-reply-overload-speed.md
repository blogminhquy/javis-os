---
bump: patch
title: The inbox A.I. reply retries a busy ChatGPT and drafts faster
---
## vi
### Sửa lỗi
- **Nút A.I. trả lời không còn báo lỗi ngay khi ChatGPT quá tải.** Câu "Our servers are currently overloaded" giờ được tự thử lại vài lần trước khi báo lỗi, cả ở bot tự trả lời khách.
- **Bot bật "Model hết lượt hoặc quá tải" thì chuyển sang model kế tiếp** khi ChatGPT vẫn quá tải sau các lần thử, thay vì dừng hẳn.

### Cải thiện
- **A.I. trả lời soạn nhanh hơn.** Phần đoán cách xưng hô theo ảnh đại diện, tài liệu, ảnh khách gửi và plugin giờ chạy cùng lúc, khách mới không còn phải chờ thêm tới 12 giây trước khi bot bắt đầu viết.

## en
### Fixed
- **The A.I. reply button no longer fails at once when ChatGPT is busy.** "Our servers are currently overloaded" is now retried a few times before it shows as an error, for bots answering customers too.
- **A bot with "Model out of quota or overloaded" on moves to the next model** when ChatGPT stays busy after the retries, instead of stopping.

### Improved
- **A.I. reply drafts faster.** The profile-picture hint, the documents, the customer's photo and plugins now run at the same time, so a new customer's draft no longer waits up to 12 extra seconds before the bot starts writing.
