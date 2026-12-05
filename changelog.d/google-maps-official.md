---
bump: minor
title: Google Maps card on Google's official MCP server
---
## vi
### Thêm mới
- **Thẻ Google Maps trong kho Kết nối**, chạy qua máy chủ MCP chính chủ của Google (Maps Grounding Lite). Javis tìm được quán, cửa hàng, đối thủ quanh một khu vực kèm link Maps, tính đường và thời gian đi lại, xem thời tiết và chất lượng không khí.
- Chỉ cần dán một API key Google Cloud, project phải bật thanh toán và bật Maps Grounding Lite API. Mọi công cụ Maps đều chỉ đọc nên dùng được ngay ở mức Chỉ đọc. Lúc kết nối hay bấm Test kết nối, Javis tra thử một địa chỉ thật, nên key sai báo đỏ ngay chứ không xanh giả.

### Sửa lỗi
- **Đổi key xong bấm Lưu và kiểm tra không còn báo thành công với key sai** ở những thẻ có bước gọi thử (Google Maps, Google Ads, Analytics, Gmail, Botcake...). Trước đây bước đó chỉ hỏi danh sách công cụ, mà có máy chủ trả danh sách cho cả key sai.
- **Đèn trạng thái không còn tự xanh lại** ngay sau khi Test kết nối vừa báo key sai, và vòng kiểm tra 10 phút giữ màu đỏ tới khi key được sửa.
- Lỗi key của Google giờ nói rõ bệnh (key sai, đã xoá, hay key bị giới hạn mà thiếu API) thay vì một chuỗi JSON thô.

## en
### Added
- **A Google Maps card on the Connections page**, running on Google's own MCP server (Maps Grounding Lite). Javis can find shops, stores and competitors around an area with Maps links, work out routes and travel times, and check the weather and air quality.
- Paste one Google Cloud API key; the project needs billing on and Maps Grounding Lite API enabled. Every Maps tool only reads, so it all works at Read only. On Connect and on Test the connection, Javis looks up one real address, so a wrong key turns red at once instead of a false green.

### Fixed
- **Save and check after a key change no longer reports success with a wrong key** on cards that make a real test call (Google Maps, Google Ads, Analytics, Gmail, Botcake...). That step used to only ask for the tool list, which some servers give out for any key.
- **The status light no longer turns green again** right after Test the connection reported a wrong key, and the 10-minute check keeps it red until the key is fixed.
- Google key errors now say what is wrong (mistyped or deleted key, or a restricted key missing the API) instead of raw JSON.
