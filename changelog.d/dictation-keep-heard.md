---
bump: patch
title: Dictated words that were heard right stay as heard
---
## vi
### Sửa lỗi
- **Đọc bằng giọng nói: câu đã nghe đúng không còn bị sửa thành sai.** Sau khi bấm dừng, model chỉ được sửa chỗ nghe gần giống lời bạn đã nói, như "lót code" thành "Claude Code". Từ nào nó tự bỏ, tự thêm hay tự đổi sang từ khác thì trả về như lúc nghe.

### Cải thiện
- **Câu thuần Việt vào ô nhanh hơn.** Trên máy tính, trình duyệt và tai nghe ra cùng một câu thì Javis lấy luôn, không gọi model nữa, nên không phải chờ và không tốn hạn mức.

## en
### Fixed
- **Dictation: a sentence that was heard right is no longer corrected into a wrong one.** After you press stop, the model may only change what sounds close to what you said, like "cloud code" to "Claude Code". A word it dropped, added or swapped for another goes back to the way it was heard.

### Improved
- **Plain Vietnamese sentences land sooner.** On a computer, when the browser and the ear write the same sentence, Javis takes it at once without calling a model: no wait, no quota spent.
