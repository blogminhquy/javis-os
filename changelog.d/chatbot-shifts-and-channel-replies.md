---
bump: minor
title: Weekly bot hours, private rules and reliable channel replies
---
## vi
### Thêm mới
- Chọn giờ trực riêng cho từng ngày. Với tin riêng Messenger và Zalo OA ở chế độ AI, có thể cho bot trả lời ngoài giờ trực nếu khách chờ quá số phút đã chọn.
- Hội thoại hiện ngày khi cuộn. Bàn với Agent mặc định lưu quy tắc cho riêng cuộc chat và phân biệt quyền chat riêng với quyền dạy bot trong nhóm.
- Kết nối MCP trên máy cá nhân có thể dùng đường dẫn quay về ngắn cho từng máy chủ được chọn.
### Sửa lỗi
- Bot Messenger giữ thứ tự chữ và ảnh. Bot có thể gộp thêm tin mới trước khi gửi nếu lượt soạn chưa chạy công cụ.
- Báo cáo có mã chống trùng ghi riêng kết quả từng kênh. Javis thử gửi lại một số báo cáo Telegram khi xác định được lỗi kết nối.
- Zalo cá nhân có thể xử lý tin đến trễ sau khi kết nối lại. Cập nhật gói Pancake hội thoại lên 1.4.0 để phân biệt nhóm, nhân viên và tin tự động.
- Antigravity tách quyền giữa các lượt và kiểm tra tài khoản còn hạn mức. Team giữ thêm ngữ cảnh và chọn mô hình phù hợp khi hết lượt.
- Claude Code có thể kết thúc câu trả lời khi lệnh quá giờ tự chuyển xuống nền. Ollama Local thử đọc lại phản hồi trống sau khi gọi công cụ.

## en
### Added
- Set separate bot hours for each weekday. In private Messenger and Zalo OA chats in AI mode, opt into an off-hours reply after a customer has waited for staff.
- See dates while scrolling. Agent discussions default to chat-specific rules and distinguish private chat access from permission to teach the bot in groups.
- Local MCP sign-in can use a short callback path for selected hosts.
### Fixed
- Messenger bots preserve the order of text and photos. Bots can combine new messages before sending when no tool ran during composition.
- Reports with a deduplication key track each delivery channel separately. Javis retries eligible Telegram reports after connection failures.
- Personal Zalo can handle delayed messages after reconnecting. Update Pancake Chat to 1.4.0 to distinguish groups, staff and automated messages.
- Antigravity isolates permissions between turns and checks account availability. Teams retain more context and select a compatible model on quota exhaustion.
- Claude Code can finish a reply when a timed-out command automatically moves to the background. Ollama Local retries an empty streamed reply after a tool call.
