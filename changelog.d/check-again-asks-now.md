---
bump: patch
title: The Check again button on the Update page looks for a new release right away
---

## vi

### Sửa lỗi

- **Bấm "Kiểm tra lại" ở trang Cập nhật là thấy bản mới ngay.** Trước đây, nếu Javis vừa tự kiểm tra trong 10 phút trước đó thì nút không hỏi lại mà hiện kết quả cũ, nên bản vừa phát hành không hiện ra dù bấm bao nhiêu lần. Giờ mỗi lần bấm là một lần hỏi thật.
- **Lần hỏi bằng nút không còn nhận nhầm bản cũ từ bộ nhớ đệm của máy chủ phát hành.** Lịch tự kiểm tra 6 tiếng một lần giữ nguyên.

## en

### Fixed

- **Pressing "Check again" on the Update page shows a new release right away.** If Javis had checked by itself in the ten minutes before, the button used to ask nothing and show the old answer, so a release just published did not appear however often it was pressed. Every press now really asks.
- **A check started by the button no longer gets an older copy from the release server's cache.** The scheduled check every six hours is unchanged.
