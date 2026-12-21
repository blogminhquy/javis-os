---
bump: patch
title: Keep workflow translations and custom assistant roles when changing languages
---
## vi
### Sửa lỗi
- Khi bạn đổi ngôn ngữ ở tab khác rồi lưu các bước của quy trình, Javis giữ nguyên tên và mô tả trong cả hai ngôn ngữ.
- Trợ lý nhập từ Agency Agents giữ vai trò bạn đã sửa. Telegram và công cụ quản lý dự án nhận cả tên gốc lẫn tên đã dịch.

## en
### Fixed
- Saving workflow steps after switching languages in another tab preserves both versions of the name and description.
- Imported Agency Agents assistants keep custom roles. Telegram and project commands recognize both original and translated assistant names.
