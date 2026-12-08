---
bump: patch
title: Fixes for Messenger errors, Edge voice, dictation, live calls, Antigravity accounts and GitHub merge
---
## vi
### Sửa lỗi
- **Messenger báo đúng lỗi khi Meta chặn app.** Khi Meta chặn cả app Messenger, hay tài khoản đã kết nối Page không còn quyền với app, Javis nói đúng chuyện đó và chỉ cách gỡ, không còn bảo nhầm là app đang ở chế độ phát triển.
- **Giọng đọc Edge ít bị im hơn.** Giọng Edge bị rớt kết nối thì Javis tự thử lại đúng giọng đó thêm hai lần.
- **Đọc chữ không tự tắt giữa chừng.** Trình duyệt lỡ mất kết nối nhận giọng thì bản ghi âm vẫn chạy tiếp tới khi bạn bấm dừng.
- **Cuộc gọi giữ đúng cách xưng hô và ngôn ngữ.** Cuộc gọi giọng nói giữ cách xưng hô và ngôn ngữ bạn đã lưu, không tự đổi sang tiếng Anh chỉ vì bạn chào "Hello".
- **Antigravity xoay vòng tài khoản cho việc nền.** Việc nền chạy qua các tài khoản Google bạn đã thêm, tài khoản hết lượt thì nghỉ tới đúng giờ reset.
- **Ô chọn model Antigravity đúng tài khoản.** Có nhiều tài khoản thì ô chọn model hiện model của tài khoản đang trả lời, không chỉ tài khoản 1.
- **Merge GitHub lại được sau lỗi bản nháp.** Bấm merge lại sau khi GitHub từ chối vì PR còn là bản nháp giờ đã merge được, và repo không có CI cũng merge được ngay lần đầu.

## en
### Fixed
- **Messenger names the real error when Meta blocks the app.** When Meta blocks the whole Messenger app, or the account that connected the Page loses access to it, Javis says so and how to fix it instead of blaming development mode.
- **Edge voice goes silent less often.** When Edge drops a speech request, Javis retries the same voice up to two more times.
- **Dictation no longer stops early.** When the browser's speech recognition fails, the recording keeps going until you press Stop.
- **Live calls keep your address form and language.** Live voice calls keep what your memory saved and no longer switch to English just because you greet with "Hello".
- **Antigravity rotates accounts for background work.** Background work runs across every Google account you added, and an account out of quota rests until its reset time.
- **Antigravity model picker follows the account.** With several accounts, the model picker shows the models of the account that answers, not only account 1's.
- **GitHub merge works again after a draft refusal.** Pressing Merge after GitHub refused a draft pull request now merges it, and repositories without CI merge on the first press.
