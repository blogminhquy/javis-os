---
bump: patch
title: Check Codex and Claude Code Cloud sessions before sending
---
## vi
### Sửa lỗi
- **Chat GitHub trên Cloud.** Codex có thư mục Git trống để gửi và tiếp tục phiên. Claude Code kiểm tra đúng môi trường và dùng phiên riêng đã xác minh khi chạy trên hạ tầng của Anthropic.

## en
### Fixed
- **GitHub chat in the cloud.** Codex gets an empty Git repository for new and resumed turns. Claude Code checks the environment and uses a dedicated verified session for Anthropic-hosted runs.
