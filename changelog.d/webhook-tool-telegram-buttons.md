---
bump: minor
title: Webhooks run a tool directly, Telegram gets tap buttons, and Messenger and bot hand-offs are more reliable
---
## vi
### Thêm mới
- **Webhook chạy thẳng công cụ.** Webhook giờ có thêm lựa chọn Chạy thẳng công cụ: gọi ngay một công cụ với dữ liệu sự kiện, không qua AI nên nhanh, không tốn token và không tính vào lượt AI mỗi giờ. Có nút thử với dữ liệu mẫu trước khi lưu.
- **Nút bấm trên Telegram.** Bản nháp hay câu hỏi Javis gửi qua Telegram, dù từ lịch, việc nền hay câu trả lời, giờ có nút bấm ngay dưới tin (ví dụ Đăng, Sửa, Bỏ), bấm một cái là Javis làm luôn, khỏi phải gõ lại.

### Sửa lỗi
- **Messenger không còn lỡ tin khách.** Javis giờ đối chiếu hộp thư Trang Facebook với Hộp thư của mình, báo đỏ khi có tin khách bị lỡ, và nút Sửa tự động đưa các tin đó vào Hộp thư mà bot không trả lời tin cũ.
- **Messenger trả lời một lần cho cả loạt tin.** Khách gửi ảnh, tin thoại hay video rồi nhắn thêm vài dòng thì bot đợi nhận đủ rồi trả lời một lần, không còn tách ra hai câu.
- **Bot chỉ báo chuyển tin lỗi khi lỗi thật.** Bot chỉ báo khách là chuyển tin không được khi việc gửi thật sự lỗi, và Hộp thư hiện ngay bot đã chuyển tin cho ai, được hay không.
- **Báo "cần người" không còn phụ thuộc câu chữ.** Bot tự biết lúc nào cần người vào giúp và tự viết lời nhắn báo cho bạn, nên dù bạn đổi cách bot nói với khách, tab Bot bí và chuông "cần người" vẫn báo đúng.

## en
### Added
- **Webhooks run a tool directly.** Webhooks can now run a tool directly with the event's data, with no AI, so alerts go out in seconds without spending tokens or AI runs. A try button fills the arguments from sample data before you save.
- **Tap buttons on Telegram.** Drafts and questions Javis sends to your Telegram from a schedule, a background job or a chat answer now come with tap buttons such as Post, Edit and Drop, and one tap does it.

### Fixed
- **Messenger no longer misses customer messages.** Javis now compares the Facebook Page inbox with its own, flags customer messages that never arrived, and Repair brings them into the inbox without the bot answering old messages.
- **Messenger answers a burst once.** When a customer sends a photo, voice message or video and then a few more lines, the bot now waits for all of it and answers once instead of twice.
- **A failed hand-off is reported only when it failed.** A bot now tells a customer a message could not be passed on only when the send really failed, and the inbox shows under each reply who the bot passed a message on to and whether it arrived.
- **"Needs a human" no longer depends on wording.** The bot now decides by itself when a person must step in and writes the alert to you in its own words, so the Stuck tab and the "needs a human" bell keep working whatever wording your agent uses with customers.
