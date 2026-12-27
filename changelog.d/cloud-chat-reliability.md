---
bump: patch
title: Cloud coding chats keep every answer and message
---
## vi
### Sửa lỗi
- **Nhắn tiếp khi Javis đang làm trên máy.** Chat có dự án chạy trên máy nhận thêm tin giữa chừng như chat thường, không còn báo nhầm là đang làm trên cloud.
- **Câu trả lời trên cloud giữ nguyên mã.** Dòng mã có chữ token, password hay cookie không còn bị thay mất. Javis chỉ che giá trị thật sự là khoá, và nhận ra thêm khoá của Stripe, GitLab, AWS, Slack, npm. Câu nhắn chỉ nhắc tới "token:" không còn bị từ chối.
- **Không mất câu trả lời.** Lệnh in ra rất nhiều chữ, Javis khởi động lại, GitHub chưa kết nối được hay ổ đĩa lỗi một nhịp đều không làm mất kết quả. Câu quá dài chỉ lược phần giữa và nói rõ.
- **Nhánh đã đẩy không bị báo là chưa đẩy** khi GitHub lỗi một lần, Javis tự kiểm tra lại sau. Việc làm thêm sau khi PR đã gộp hiện đúng là việc mới.
- **Dòng thông báo dưới khung chat đúng lúc và đúng việc.** Hết dòng "Bấm gửi lại" bị kẹt, lý do lỗi không tự biến mất, tin đang chờ hiện rõ và sửa được, hết hạn mức thì cho biết giờ có lại.
- **Dự án đã nối tệp báo tin với Claude.** Nút Dừng và câu trả lời giữ được cả khi Javis khởi động lại. Chat cũ vẫn nhận trả lời khi bỏ nối rồi nối lại trong một ngày. Dự án nối từ trước thì bấm Cập nhật tệp báo tin trong hộp nối.

## en
### Fixed
- **Send more while Javis works on this machine.** A chat with a project that runs here takes another message mid-turn like any other chat, and no longer claims to be running in the cloud.
- **Cloud answers keep their code.** A line with the word token, password or cookie is no longer replaced. Javis hides only a value that really is a key, and now also knows the keys of Stripe, GitLab, AWS, Slack and npm. A message that only mentions "token:" is no longer refused.
- **No lost answers.** Commands with a lot of output, a restart of Javis, GitHub out of reach or a disk that fails for a moment no longer cost the result. An answer that is too long loses only its middle, and says so.
- **A pushed branch is not reported as missing** when GitHub fails once: Javis looks again later. Work done after a pull request was merged shows as new work.
- **The line under the chat box says the right thing at the right time.** "Press send again" no longer gets stuck, the reason of a failure stays, a waiting message is shown and can be edited, and an empty quota says when it opens again.
- **Projects linked to Claude with a report file.** Stop and answers also survive a restart of Javis. Older chats stay connected when you unlink and link again within a day. In a project that was linked before, press Update the report file in the link box.
