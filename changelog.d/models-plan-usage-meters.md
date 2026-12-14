---
bump: minor
title: Plan cards on the Models page show their usage limits
---
## vi
### Thêm mới
- **Thẻ gói ở trang Models hiện luôn hạn mức.** Claude Code và ChatGPT (Codex) có hai thanh: phiên 5 giờ và tuần, kèm % đã dùng và giờ làm mới, chuyển vàng rồi đỏ khi gần hết.
- Grok Build và Antigravity không báo số %, thẻ ghi rõ điều đó và chuyển đỏ khi gói từ chối một lượt vì hết hạn mức.
- **Thẻ gọn hơn trên điện thoại:** bỏ nút kéo (nhấn giữ đầu thẻ để kéo), logo nằm cạnh tên, dòng trạng thái không lặp lại email hay tên gói.
- **Grok Build và Antigravity có nút Cập nhật như Claude Code và Codex.** Thẻ hiện phiên bản đang chạy, lần cập nhật gần nhất, công tắc tự cập nhật mỗi ngày và nút cập nhật ngay; cập nhật xong Javis đọc lại danh sách model và báo model mới.
- **Bốn ô cập nhật (Claude Code, Codex, Grok Build, Antigravity) chung một thiết kế:** tên và phiên bản in đậm, lần cập nhật gần nhất, công tắc "Tự cập nhật mỗi ngày" bật sẵn, nút cập nhật. Bỏ dòng hướng dẫn gõ lệnh khi cập nhật lỗi.
- Trước đây Grok Build không bao giờ tự lên bản mới, nên model Grok mới không hiện trong Javis. Giờ Javis tự chạy `grok update` mỗi ngày (tắt được trên thẻ hoặc bằng `JAVIS_GROK_AUTO_UPDATE=0`).

## en
### Added
- **Plan cards on the Models page show their usage limits.** Claude Code and ChatGPT (Codex) get two bars, the 5-hour session and the week, with the percent used and the reset time, turning amber then red near the limit.
- Grok Build and Antigravity report no percent: their card says so and turns red once the plan refuses a turn for its limit.
- **Tidier cards on a phone:** no drag handle (press and hold the card's head to drag), the logo sits beside the name, and the status line no longer repeats the e-mail or the plan.
- **Grok Build and Antigravity get an Update button like Claude Code and Codex.** The card shows the running version, the last update, a daily auto-update switch and an update-now button; after an update Javis reads the model list again and names any new model.
- **The four update boxes (Claude Code, Codex, Grok Build, Antigravity) share one design:** the name and version in bold, the last update, an "Update by itself every day" switch on by default, and the update button. No more command to type when an update fails.
- Grok Build never updated itself before, so new Grok models never showed in Javis. Javis now runs `grok update` once a day (turn it off on the card or with `JAVIS_GROK_AUTO_UPDATE=0`).
