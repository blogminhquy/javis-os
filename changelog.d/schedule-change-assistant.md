---
bump: minor
title: Chat can hand existing scheduled jobs to another assistant
---
## vi
### Thêm mới
- **Đổi trợ lý phụ trách cho lịch có sẵn ngay trong chat.** Nói "chuyển các lịch này sang trợ lý X" là Javis đổi được, cả nhắc hẹn lẫn việc lặp, không phải xoá đi tạo lại. Từ lần chạy tới, việc chạy bằng vai trợ lý mới; nói "trả về Javis" để gỡ.
- **Danh sách lịch trong chat ghi rõ ai đang chạy từng việc.** Hai trợ lý trùng tên thì Javis hỏi lại, không đoán.

## en
### Added
- **Hand an existing scheduled job to another assistant from chat.** Ask Javis to move jobs to an assistant and it does, for reminders and loops alike, with no delete and recreate. From the next run the job runs as that assistant; ask to give it back to Javis to undo.
- **The job list in chat shows who runs each job.** When two assistants share a name, Javis asks which one instead of guessing.
