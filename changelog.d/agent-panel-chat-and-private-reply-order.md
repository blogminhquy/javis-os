---
bump: minor
title: Agent discussion feels like the main chat; a bot's private reply goes before its public answer
---
## vi
### Thêm mới
- **Bàn với Agent nhận tin nhắn thêm trong lúc Agent đang làm.** Gõ thêm rồi bấm Gửi là tin tới thẳng phần việc đang chạy, như khung chat chính. Dưới tin có dòng cho biết Agent đã đọc, sẽ làm ngay sau, hay bị bỏ khi bấm Dừng.
- **Chọn model và mức suy nghĩ ngay trong khung Bàn với Agent.** Hai nút dưới ô nhập mở đúng danh sách model và thanh mức suy nghĩ của khung chat chính. Lựa chọn chỉ áp cho cuộc bàn về khách đó; cài đặt của Agent và bot trả lời khách giữ nguyên.
- **Nút Gọi để nói chuyện trực tiếp với Agent.** Nói xong là tin tự gửi, Agent trả lời bằng giọng rồi nghe tiếp. Trong lúc Agent đang nghĩ cứ nói thêm, lời đó tới thẳng phần việc đang chạy. Có nút Ngắt lời, Tắt mic và Cúp máy; bắt đầu gọi ở đây thì cuộc gọi ở khung chat chính dừng trước.

### Cải thiện
- **Gõ chữ trong khung Bàn với Agent không còn trễ.** Ô nhập tự giãn bằng CSS thay vì đo lại cả trang Hộp thư sau mỗi phím.

### Sửa lỗi
- **Tin nhắn riêng của bot gửi trước câu trả lời công khai dưới bình luận.** Câu "kiểm tra tin nhắn" chỉ lên khi tin riêng đã đi. Gửi lỗi thì chủ được báo ngay để nhắn tay từ Hộp thư; Meta báo bình luận đã có tin riêng thì bỏ qua êm, kể cả mã -1 kiểu Instagram.

## en
### Added
- **The agent discussion takes more messages while the agent works.** Type more and press Send: it goes straight to the work in progress, as in the main chat. A line under it says whether the agent read it, runs it next, or dropped it on Stop.
- **Pick the model and effort right in the agent discussion.** Two chips under the box open the main chat's own model list and effort slider. The pick applies to that customer's discussion only; the agent's settings and its bot's replies to customers stay as they are.
- **A Call button to talk with the agent live.** What you say is sent when you pause, the agent answers aloud, then listens again. Keep talking while it thinks and your words reach the work in progress. Interrupt, Mute and Hang up are there; starting a call here ends one in the main chat first.

### Improved
- **Typing in the agent discussion no longer lags.** The box grows in CSS instead of measuring the whole inbox page after each key.

### Fixed
- **A bot's private message now goes before its public answer under a comment.** A public "check your messages" only appears once the private message is out. A failure rings the owner, who can message the person from the inbox; Meta saying the comment already has its private message is skipped quietly, Instagram's -1 form included.
