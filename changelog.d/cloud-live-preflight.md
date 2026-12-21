---
bump: patch
title: Show the Cloud and Local picker by default in GitHub chat
---
## vi
### Cải thiện
- **Chọn Cloud hoặc Local ngay trong chat GitHub.** Sau khi cập nhật, chọn một repo để thấy nơi chạy cạnh tên repo. Nếu chưa bật Cloud, Javis chọn sẵn Local. Không cần chỉnh Docker để hiện bộ chọn.

### Sửa lỗi
- **Chat GitHub trên Cloud.** Codex có thư mục Git trống để gửi và tiếp tục phiên. Claude Code kiểm tra đúng môi trường và dùng phiên riêng đã xác minh khi chạy trên hạ tầng của Anthropic.

## en
### Improved
- **Choose Cloud or Local in GitHub chat.** Select a repository to see the picker after updating. It defaults to Local when Cloud is off. No Docker changes are required to see it.

### Fixed
- **GitHub chat in the cloud.** Codex gets an empty Git repository for new and resumed turns. Claude Code checks the environment and uses a dedicated verified session for Anthropic-hosted runs.
