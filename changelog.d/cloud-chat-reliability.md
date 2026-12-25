---
bump: patch
title: Cloud coding chats keep every answer, Stop and message
---
## vi
### Sửa lỗi
- **Nhắn tiếp khi Javis đang làm trên máy.** Chat có dự án chạy trên máy nhận thêm tin giữa chừng như chat thường, không còn báo nhầm là đang làm trên cloud.
- **Câu trả lời trên cloud giữ nguyên mã.** Dòng mã có chữ token, password hay cookie không còn bị thay mất. Javis chỉ che giá trị thật sự là khoá, và nhận ra thêm khoá của Stripe, GitLab, AWS, Slack, npm. Câu nhắn chỉ nhắc tới "token:" không còn bị từ chối.
- **Không mất câu trả lời.** Lệnh in ra rất nhiều chữ, Javis khởi động lại, GitHub chưa kết nối được hay ổ đĩa lỗi một nhịp đều không làm mất kết quả. Câu quá dài chỉ lược phần giữa và nói rõ. Claude gửi lại câu trả lời trong khoảng 9 phút khi Javis vắng mặt, dự án đã nối từ trước thì bấm Cập nhật tệp báo tin trong hộp nối.
- **Nút Dừng với Claude Code chắc hơn.** Bấm Dừng khi tin chưa gửi thì tin không đi nữa, khi tin đang xếp hàng thì Claude bỏ qua tin đó, và Javis khởi động lại vẫn nhớ. Claude hỏi quyền thì chat vẫn theo dõi và vẫn dừng được.
- **Nhánh đã đẩy không bị báo là chưa đẩy** khi GitHub lỗi một lần, Javis tự kiểm tra lại sau. Việc làm thêm sau khi PR đã gộp hiện đúng là việc mới.
- **Dòng thông báo dưới khung chat đúng lúc và đúng việc.** Hết dòng "Bấm gửi lại" bị kẹt, lý do lỗi không tự biến mất, tin đang chờ hiện rõ và sửa được, hết hạn mức thì cho biết giờ có lại.
- **Nối dự án với Claude.** Bỏ nối rồi nối lại trong một ngày thì chat cũ vẫn nhận trả lời, một tác vụ không nối nhầm được vào hai dự án, bỏ nối cần bấm hai lần.

## en
### Fixed
- **Send more while Javis works on this machine.** A chat with a project that runs here takes another message mid-turn like any other chat, and no longer claims to be running in the cloud.
- **Cloud answers keep their code.** A line with the word token, password or cookie is no longer replaced. Javis hides only a value that really is a key, and now also knows the keys of Stripe, GitLab, AWS, Slack and npm. A message that only mentions "token:" is no longer refused.
- **No lost answers.** Commands with a lot of output, a restart of Javis, GitHub out of reach or a disk that fails for a moment no longer cost the result. An answer that is too long loses only its middle, and says so. Claude keeps sending its answer for about 9 minutes while Javis is away. In a project that was linked before, press Update the report file in the link box.
- **Stop is more certain with Claude Code.** Pressed before the message left, it does not leave. Pressed while the message waits, Claude skips it. A restart of Javis does not forget it. While Claude asks for a permission the chat keeps listening and can still be stopped.
- **A pushed branch is not reported as missing** when GitHub fails once: Javis looks again later. Work done after a pull request was merged shows as new work.
- **The line under the chat box says the right thing at the right time.** "Press send again" no longer gets stuck, the reason of a failure stays, a waiting message is shown and can be edited, and an empty quota says when it opens again.
- **Linking a project to Claude.** Unlinking and linking again within a day keeps older chats connected, one task can no longer be linked to two projects, and unlinking takes two taps.
