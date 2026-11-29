---
bump: patch
title: Codex finds Javis's tools under a custom CODEX_HOME, Tailscale on macOS, Facebook Pages tokens that last
---
## vi
### Sửa lỗi
- **ChatGPT (Codex) thấy lại đủ tool của Javis trên máy Windows.** Bản cài Windows đặt Codex ở thư mục riêng, mà Javis lại ghi cấu hình kết nối vào chỗ khác nên Codex và việc nhóm chạy bằng Codex không gọi được tool nào.
- **Truy cập từ xa bằng Tailscale trên macOS không còn báo nhầm "chưa đăng nhập".** Khi Javis chạy nền, ứng dụng Tailscale nay trả lời đúng trạng thái.
- **Kết nối Facebook Trang không còn hỏng sau vài giờ.** Khi Facebook từ chối cấp mã dài hạn, Javis báo rõ lý do ngay lúc kết nối thay vì lặng lẽ dùng mã chỉ sống 1-2 giờ.

## en
### Fixed
- **ChatGPT (Codex) sees all of Javis's tools again on Windows.** The Windows install keeps Codex in its own folder, but Javis wrote the connection settings elsewhere, so Codex and team jobs run on Codex had no tools.
- **Tailscale remote access on macOS no longer says "not signed in" by mistake.** With Javis running in the background, the Tailscale app now reports its real state.
- **The Facebook Pages connection no longer breaks after a few hours.** When Facebook refuses a long-lived token, Javis says why while you connect instead of quietly keeping a token that lasts 1-2 hours.
