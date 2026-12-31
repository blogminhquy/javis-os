---
bump: minor
title: A light offline ear writes down dictation, on by default
---
## vi
### Thêm mới
- **Bấm mic là chép lời được ngay, không cần API key.** Javis tự tải về một bộ nghe nhẹ khoảng 40 MB rồi chép lời bạn nói trong ô chat ngay trên máy, không tốn hạn mức gói nào. Mỗi câu mất chừng một giây. Bộ này được dùng trước các bộ khác.
- **Các bộ nghe khác vẫn đứng sau dự phòng.** Bộ mới không nghe được câu nào thì gói ChatGPT hoặc key Groq, OpenAI, Gemini nghe thay. Ai hay nói xen nhiều từ tiếng Anh có thể thấy vài từ kém chính xác hơn trước: bấm **Gỡ** ở trang Công cụ, mục Phần mềm trên máy, là về như cũ và Javis không tự tải lại.
- **Bộ nghe tự lên bản mới.** Có bản tốt hơn thì nó đến cùng bản cập nhật Javis, máy tự tải phần thay đổi và vẫn nghe bằng bản cũ trong lúc tải.
### Cải thiện
- **Thay cho bộ nghe Whisper nặng khoảng 1 GB.** Máy đã cài Whisper vẫn dùng tiếp được. Giao diện để tiếng Anh thì Javis không tự tải bộ mới, bạn chọn cài bộ nào cũng được.
### Sửa lỗi
- **Danh sách phần mềm trên máy dễ đọc hơn trên điện thoại.** Nút Cài và Gỡ nằm dưới phần chữ, không còn ép chữ vào một cột hẹp.

## en
### Added
- **The mic writes down what you say without any API key.** With a Vietnamese interface Javis downloads a light ear of about 40 MB by itself and writes down what you say in a chat box on the machine it runs on, with no plan quota. A sentence takes about a second. This ear is now asked first.
- **The other ears stay behind it.** What the new ear cannot hear goes to your ChatGPT plan or your Groq, OpenAI or Gemini key. With many English words in a Vietnamese sentence a few may come out less exact than before: press **Remove** on the Plugins page, under Software on this machine, to go back, and Javis does not download it again.
- **The ear keeps itself up to date.** A better version comes with a Javis update; the machine downloads what changed and keeps hearing with the old version meanwhile.
### Improved
- **It takes the place of the Whisper ear of about 1 GB.** A machine that already has Whisper keeps it. With an English interface Javis does not download the new ear by itself, and you can install either one.
### Fixed
- **The list of software on this machine reads well on a phone.** Install and Remove sit under the text instead of squeezing it into a narrow column.
