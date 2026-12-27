---
bump: patch
title: Dictation keeps every word and gets mixed Vietnamese and English right
---
## vi
### Sửa lỗi
- **Nói xen tiếng Anh ít bị chép sai hơn.** Bản nghe đúng không còn bị bỏ chỉ vì trình duyệt nghe tiếng Anh ra chữ khác. Những chữ thường như "hạn chót", "quá dài" cũng không còn bị đổi thành tên sản phẩm.
- **Lời vừa nói không còn biến mất.** Máy chép lời không trả lời thì Javis tự gửi lại. Vẫn không được thì có dòng báo rõ, và lần bấm mic sau trên điện thoại dùng bộ nghe của trình duyệt.
### Cải thiện
- **Câu được viết lại từ hai bản nghe** (của máy chép lời và của trình duyệt), giữ đủ con số và chữ "không", "đừng", "chưa". Máy chỉ đăng nhập gói ChatGPT, không có API key, nay cũng có bước này ngay sau khi chép.
- **Ô chat báo đang ở bước nào:** đang mở micro, đang nghe, đang chép. Đồng hồ chỉ chạy khi micro đã mở thật, và chữ cuối câu không còn bị cắt khi bấm dừng.

## en
### Fixed
- **Speech that mixes Vietnamese and English comes out right more often.** A correct transcript is no longer thrown away because the browser heard the English words as something else, and ordinary Vietnamese words are no longer turned into product names.
- **What you said no longer disappears.** When the transcriber does not answer, Javis sends the recording again. If that fails too, a note says so, and the next press on a phone uses the browser's own recognizer.
### Improved
- **The sentence is rewritten from two transcripts** (the transcriber's and the browser's), and numbers and negations are kept. A machine that only has the ChatGPT plan and no API key now gets this step right after transcribing too.
- **The chat box says which step it is on:** opening the microphone, listening, writing. The timer starts when the microphone is really open, and the last word is no longer cut when you press stop.
