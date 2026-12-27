---
bump: patch
title: Dictation keeps every word, handles mixed Vietnamese and English, and works the same in every chat
---
## vi
### Sửa lỗi
- **Nói xen tiếng Anh ít bị chép sai hơn.** Bản nghe đúng không còn bị bỏ chỉ vì trình duyệt nghe tiếng Anh ra chữ khác. Những chữ thường như "hạn chót", "quá dài" cũng không còn bị đổi thành tên sản phẩm.
- **Lời vừa nói không còn biến mất.** Bản ghi âm không bị cắt theo khi bộ nghe của trình duyệt tự tắt, và được gửi lại khi máy chép lời không trả lời. Vẫn không được thì có dòng báo rõ.
### Cải thiện
- **Mọi khung chat ghi âm giống nhau:** trò chuyện, cộng sự, nhóm, trả lời khách và bàn luận với agent cùng có nút X để bỏ, sóng âm, đồng hồ, nút dừng và Gửi. Ô chat báo đang mở micro, đang nghe hay đang chép.
- **Câu được viết lại từ hai bản nghe** (của máy chép lời và của trình duyệt), giữ đủ con số và chữ "không", "đừng", "chưa". Máy chỉ đăng nhập gói ChatGPT, không có API key, nay cũng có bước này ngay sau khi chép.

## en
### Fixed
- **Speech that mixes Vietnamese and English comes out right more often.** A correct transcript is no longer thrown away because the browser heard the English words as something else, and ordinary Vietnamese words are no longer turned into product names.
- **What you said no longer disappears.** A recording is no longer cut short when the browser's own recognizer gives up, and it is sent again when the transcriber does not answer. If that fails too, a note says so.
### Improved
- **Every chat box records the same way:** the main chat, partners, teams, customer replies and the talk with an agent all have the X to drop it, the sound wave, the timer, stop and Send. The box says whether the microphone is opening, listening or writing.
- **The sentence is rewritten from two transcripts** (the transcriber's and the browser's), and numbers and negations are kept. A machine that only has the ChatGPT plan and no API key now gets this step right after transcribing too.
