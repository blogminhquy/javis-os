---
bump: patch
title: Gated team steps report a git repository planted anywhere in their folders
---
## vi
### Sửa lỗi
- **Nhóm cần duyệt phát hiện kho git giả ở mọi chỗ.** Trợ lý chạy bằng Codex dựng một kho git hay sửa cấu hình git ở bất kỳ thư mục con nào thì bước đó dừng lại chờ duyệt, như khi sửa file chạy mã ở thư mục gốc.

## en
### Fixed
- **Approval teams catch a planted git repository anywhere.** When an assistant running on Codex creates a git repository or changes git config in any subfolder, its step stops for approval, as it already did for code files at the root.
