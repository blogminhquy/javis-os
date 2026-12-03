---
bump: patch
title: Claude Code that is not signed in no longer blocks OpenRouter or other models
---
## vi
### Sửa lỗi
- **Máy chỉ nối OpenRouter (hay model khác) mà Claude Code cài sẵn nhưng chưa đăng nhập giờ chạy bình thường.** Không còn báo "Chưa kết nối model AI", không còn câu "Claude Code mất đăng nhập" mỗi 10 phút, và kênh chat không bao giờ gửi dòng "Not logged in · Please run /login" cho người nhắn.
- **Model chính tự nhường chỗ.** Claude Code chưa đăng nhập thì thẻ đầu tiên chạy được làm model chính, đúng như trang Models hiển thị. Đăng nhập Claude Code xong, nó tự lên lại vị trí cũ.

## en
### Fixed
- **A machine with only OpenRouter (or another model) connected, where Claude Code is installed but not signed in, now just works.** No more "No AI model connected", no "Claude Code lost its sign-in" every 10 minutes, and a chat channel never sends the "Not logged in · Please run /login" line to whoever wrote.
- **The main model steps aside by itself.** While Claude Code is not signed in, the first card that can run is the main model, as the Models page shows. Once Claude Code signs in, it takes its place back.
