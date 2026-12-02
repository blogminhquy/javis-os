---
bump: patch
title: The Anthropic API brain keeps calling tools on long turns with the newest Claude models
---
## vi
### Sửa lỗi
- **Anthropic API không còn dừng giữa chừng khi gọi công cụ:** với Claude Opus 5.5, Sonnet 5.5 và Fable, lượt nhiều bước từng hỏng với lỗi "Invalid signature in thinking block ... bound to a different conversation" sau khi Javis rút gọn kết quả công cụ cũ. Giờ Javis báo cho Anthropic bỏ qua các khối suy nghĩ cũ không còn khớp, hoặc tự gỡ chúng rồi gửi lại, nên lượt chạy tiếp tới cuối.
- **Haiku 5.5 bật "độ sâu suy nghĩ" được:** trước đây Javis gửi kiểu cài đặt cũ mà model này từ chối.

## en
### Fixed
- **The Anthropic API brain no longer stops mid-turn when calling tools:** with Claude Opus 5.5, Sonnet 5.5 and Fable, long turns failed with "Invalid signature in thinking block ... bound to a different conversation" after Javis shortened old tool results. Javis now asks Anthropic to skip the old thinking blocks that no longer match, or removes them and sends the round again, so the turn carries on to the end.
- **Haiku 5.5 takes the thinking depth setting:** Javis used to send it the older setting that model refuses.
