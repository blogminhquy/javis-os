---
bump: patch
title: Keep handoff notes private and distinguish local check timeouts from code failures
---
## vi
### Sửa lỗi
- Bot giữ lại cả câu khi gặp dấu báo chủ có dấu tiếng Việt. Khi khách nhắn thêm lúc bot đang soạn, bot chỉ đọc trên các kênh dùng hàng chờ chung có thể trả lời gộp. Zalo cá nhân không hiện đang soạn khi bot chỉ thả cảm xúc.
- Hội thoại hiện đủ ảnh trong tin gộp và thay mã nhãn dán, danh thiếp Zalo bằng lời dễ đọc. Tin thoại giữ bản chép lời và ẩn hướng dẫn nội bộ. Bàn với Agent dùng múi giờ đã chọn.
- Javis xử lý nhanh hơn khi công cụ trả về một dòng rất dài.
- Kiểm tra GitHub hết giờ sẽ chặn đẩy mã và báo lý do, không tự mở vòng sửa lỗi. Có thể đặt thời hạn riêng cho từng kho qua API.

## en
### Fixed
- Bots hold the whole reply when an owner handoff marker includes Vietnamese accents. Read-only bots in private chats on the shared queue can combine follow-up questions while a reply is being drafted. Personal Zalo skips the typing indicator for reactions alone.
- The inbox shows all photos in a batch and readable Zalo sticker and contact labels. Voice messages retain transcripts and hide internal instructions. Agent discussions use the configured time zone.
- Long single-line tool results take less time to process.
- A local GitHub check timeout blocks the push without starting a code repair. Each repository can set its own time limit through the API.
