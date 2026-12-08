---
bump: minor
title: Claude Code and Codex update from their card, and by themselves when the Models page opens
---
## vi
### Thêm mới
- **Thẻ ChatGPT có nút Cập nhật Codex.** Thẻ báo "0 model, Codex quá cũ" giờ bấm một lần là Javis tự cập nhật Codex rồi đọc lại danh sách model, không phải gõ lệnh.
- **Mở trang Models là Javis xem Claude Code và Codex có bản mới chưa.** Có bản mới thì thẻ hiện "Có bản mới X" kèm nút Cập nhật lên X; bật công tắc Tự cập nhật thì Javis tự lên bản mới luôn, xong thẻ tự hiện model mới.

### Cải thiện
- **Codex vẫn cập nhật được khi không có quyền ghi thư mục npm chung** (Linux, macOS cài Node bằng root, bản Docker): Javis cài bản mới vào thư mục của người dùng và dùng bản mới nhất nó thấy. Codex cũng được xem mỗi ngày một lần như Claude Code.

## en
### Added
- **The ChatGPT card has an Update Codex button.** A card that said "0 model, Codex is too old" now updates Codex in one press and reads the model list again, no command to type.
- **Opening the Models page checks Claude Code and Codex for a newer version.** The card says "Version X is out" with an Update to X button; with the Update automatically switch on, Javis updates right away and the new models show by themselves.

### Improved
- **Codex updates even without write access to the shared npm folder** (Linux, macOS with Node installed as root, the Docker build): Javis installs the new version in the user's own folder and runs the newest one it finds. Codex is also checked once a day, like Claude Code.
