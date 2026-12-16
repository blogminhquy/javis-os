---
bump: patch
title: API engines see images pasted into the chat, and the Claude Code card says when there is no backup token
---
## vi
### Sửa lỗi
- **Dùng API key cũng xem được ảnh dán vào khung chat.** Trước đây với OpenRouter, Gemini API, Anthropic API và các engine API khác, ảnh kéo thả hay dán vào chat không tới được model, Javis bảo chép chữ trong ảnh ra. Giờ ảnh đi thẳng vào lượt chat và chính model đang chạy nhìn ảnh. Model nào không nhận ảnh thì Javis gửi lại không kèm ảnh và nói rõ model đó không xem được ảnh.
- **Thẻ Claude Code trên Windows báo khi chưa có token dài hạn.** Máy chạy bằng phiên đăng nhập claude.ai mà chưa dán token 1 năm giờ hiện dòng vàng "Chưa có token dự phòng" cạnh nút Dán token, thay vì chỉ có mỗi nút.

## en
### Fixed
- **Images pasted into the chat work on an API key.** With OpenRouter, Gemini API, Anthropic API and the other API engines, an image dropped or pasted into the chat never reached the model, and Javis asked you to copy the text out of it. The image now rides the chat turn and the model running it looks at it. A model that does not take images gets the turn again without them and says plainly that it cannot see images.
- **The Claude Code card on Windows says when there is no long-lived token.** A machine running on the claude.ai sign-in with no one-year token pasted now shows the amber "No backup token" row next to Paste token, instead of the button alone.
