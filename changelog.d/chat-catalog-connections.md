---
bump: minor
title: Connect API key accounts and test REST endpoints from chat
---
## vi
### Thêm mới
- **Thêm kết nối bằng API key ngay trong chat.** Javis lưu tài khoản vào trang Ứng dụng với quyền chỉ đọc mặc định và kiểm tra trùng trước khi thêm.
- Với API tuỳ chỉnh, Javis có thể thử một đường dẫn đọc dữ liệu. Nếu yêu cầu thất bại, Javis báo lỗi và không giữ kết nối mới.

## en
### Added
- **Connect API key accounts from chat.** Javis checks for duplicates and saves the account in Apps with read-only access by default.
- For a custom API, Javis can test a read endpoint. If the request fails, Javis reports the error and discards the new connection.
