---
bump: minor
title: Bots read whole folders, Gemini works with every connector, and a busy machine no longer freezes Javis
---
## vi
### Thêm mới
- **Trợ lý ghi cả thư mục tài liệu, bot đọc được hết file bên trong.** Khách hỏi ngắn kiểu "loại đó giá sao" thì bot dò tiếp theo món vừa nói. File có tên nội bộ như "giá vốn", "nội bộ" thì bot bỏ qua.
- **Mở file video trong brain là xem được ngay.** File .mp4, .webm, .mov, .m4v phát luôn trong khung xem file, ở trang Tệp tin và khi bấm link trong chat cũng vậy.

### Sửa lỗi
- **Model Gemini chạy được với mọi kết nối.** Trước đây chỉ một công cụ khai thiếu thông tin là Gemini từ chối cả câu trả lời.
- **Máy quá tải không còn làm Javis đứng hình cả phút, bộ nghe offline (Whisper) nghe được trở lại.** Cập nhật là xong, không phải cài lại gì.

## en
### Added
- **List a whole folder in an assistant and its bot reads every document inside.** When a customer asks something short like "how much is that one", the bot also searches for the item it just talked about. Files with an internal name, such as "cost prices" or "internal", are left out.
- **A video in the brain plays when you open it.** .mp4, .webm, .mov and .m4v files play right in the file viewer, from the Files page and from a link in a chat too.

### Fixed
- **Gemini models work with every connection.** Before, one tool with an incomplete description made Gemini refuse the whole answer.
- **A busy machine no longer freezes Javis for a minute, and the offline ear (Whisper) hears again.** Updating is enough, nothing to reinstall.
