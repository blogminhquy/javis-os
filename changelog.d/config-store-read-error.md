---
bump: patch
title: Bots no longer vanish when the server runs out of open files
---
## vi
### Sửa lỗi
- **Danh sách bot không còn biến mất khi máy chủ hết lượt mở file.** Trước đây một lần đọc `chatbots.json` gặp lỗi "Too many open files" bị coi là file hỏng, file bị đổi tên thành `.hong` và mọi bot ngừng trả lời. Giờ chỉ file JSON hỏng thật mới bị đổi tên, lỗi đọc thì giữ nguyên file. Tài khoản kênh và sổ Coding được sửa cùng cách.
- **Kho hội thoại mở ít file hơn.** Kết nối đọc dùng chung tối đa 4, thay vì mỗi luồng một kết nối giữ 2 file.

## en
### Fixed
- **Bots no longer vanish when the server runs out of open files.** A read of `chatbots.json` that failed with "Too many open files" was treated as a corrupt file, renamed to `.hong`, and every bot stopped replying. Now only truly broken JSON is renamed; a read error leaves the file alone. Channel accounts and the Coding ledger get the same fix.
- **The conversation store opens fewer files.** Read connections come from a shared pool of at most 4, instead of one per thread holding 2 files each.
