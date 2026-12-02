---
bump: patch
title: Reminder results fold to a one-line strip in the chat, and long schedules are no longer cut
---
## vi
### Cải thiện
- **Nhắc hẹn gọn thành một dải.** Nhắc hẹn và vòng lặp chạy xong thu lại thành một dải một dòng giống dải việc nền trên thanh trên cùng: icon, tên lịch, giờ chạy. Chạm vào dải mới mở kết quả, kèm nút icon mở trang Việc định kỳ. Thẻ lỗi, bị chặn, đang hỏi hay chưa xác minh vẫn mở nguyên để anh chị đọc ngay. Nút mở trang trên các thẻ việc giờ là icon, ít chữ hơn.

- **Lịch chỉ nhắc vào chuông.** Nhắc thuần (nhắc uống thuốc, nhắc đi bộ) giờ chỉ báo ở chuông, thông báo điện thoại và Telegram, không đẩy vào khung chat nữa. Lịch làm việc (viết bài, báo cáo) vẫn về chat để trợ lý đọc được khi anh chị nhắn tiếp.

### Sửa lỗi
- **Lịch dài không còn bị cắt mất bước cuối.** Nội dung lịch trước đây bị cắt âm thầm ở 2.000 ký tự, nên việc nhiều bước có thể bỏ sót các bước sau. Nay giữ nguyên tới 20.000 ký tự; dài hơn thì báo ngay lúc tạo hoặc sửa để rút gọn hay tách lịch.

## en
### Improved
- **Reminder results fold to a one-line strip.** A reminder or loop that ran fine folds to a strip like the background-job strip of the top bar: an icon, the schedule's name and the run time. A tap opens the result, with an icon button to the Recurring work page. Failed, blocked, asking or unverified cards stay open so they are read at once. The page button on job cards is now an icon, with fewer words.

- **Plain reminders go to the bell.** A plain reminder (take medicine, go for a walk) now shows in the bell, the phone push and Telegram only, not in the chat. A job's result (a post, a report) still comes to the chat, where the assistant can read it on the next message.

### Fixed
- **Long schedules no longer lose their last steps.** A schedule's text used to be cut at 2,000 characters without a word, so a many-step job could skip its later steps. It is now kept whole up to 20,000 characters; anything longer is refused when it is created or edited, so it can be shortened or split.
