---
bump: patch
title: Team approvals no longer flag files Javis wrote itself, and failed checks say what failed
---
## vi
### Sửa lỗi
- **Nhóm cần duyệt không còn bắt bạn duyệt những file Javis tự ghi.** Lượt Javis tự lưu brain (tự học, đồng bộ GitHub) và cấu hình kết nối của Antigravity, Grok không còn bị tính là thành viên đã sửa file chạy mã. Ai khác sửa vào đó thì vẫn bị chặn như cũ.
- **"Cần bạn" không còn đếm trùng.** Một việc nhóm đang chờ bạn chỉ hiện ở cộng sự mà việc đó thật sự chờ, không nhân lên cho mọi thành viên.

### Cải thiện
- **Tin báo nghiệm thu trượt nói rõ hơn.** Tin có file kết quả, tối đa ba chỗ chưa đạt và điều bạn cần quyết. Nếu máy đã tự sửa một lần mà vẫn trượt, tin gợi ý gửi lại kèm một câu chỉ dẫn.

## en
### Fixed
- **Gated teams no longer ask you to approve files Javis wrote itself.** Javis's own brain commits (learning, GitHub sync) and the connection config it writes for Antigravity and Grok no longer count as a member changing a file that runs code. A change by anyone else is still stopped as before.
- **"Needs you" no longer counts twice.** A team job waiting on you shows only under the member it is really waiting on, not once per member.

### Improved
- **A failed acceptance check says more.** The message lists the output files, up to three points that are still missing and the decision you need to make. After an automatic fix round already failed, it suggests sending it back with one line of instruction.
