---
bump: minor
title: OpenCode Go joins the OpenAI Compatible card, with its session header sent for you
---
## vi
### Thêm mới
- **Chọn được OpenCode Go ở thẻ OpenAI Compatible.** Chọn OpenCode Go trong danh sách, dán API key là dùng được các model chạy định dạng OpenAI của gói Go (GLM, Kimi, DeepSeek...). Javis tự gửi header `x-opencode-session` mà OpenCode Go bắt buộc, mỗi cuộc hội thoại một mã riêng, nên không còn lỗi 400 MissingSessionID và không phải tự thêm header.

## en
### Added
- **OpenCode Go on the OpenAI Compatible card.** Pick OpenCode Go from the list and paste the API key to use the Go plan's OpenAI-format models (GLM, Kimi, DeepSeek...). Javis sends the `x-opencode-session` header OpenCode Go requires, one id per conversation, so there is no 400 MissingSessionID and no header to add by hand.
