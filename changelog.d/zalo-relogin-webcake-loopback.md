---
bump: patch
title: Zalo accounts that were signed out can sign in again in place, and the Webcake web sign-in works on a VPS
---
## vi
### Sửa lỗi
- **Zalo bị đăng xuất giờ đăng nhập lại được ngay trên thẻ.** Trước đây thẻ chỉ báo "Kiểm tra lại key/URL", nút Kết nối lại mở một form không có ô nào, còn quét QR lại bằng đúng nick đó thì bị từ chối vì "nick đã kết nối sẵn". Giờ thẻ nói rõ Zalo đã đăng xuất phiên, nút Kết nối lại mở mã QR, và quét xong là làm mới phiên cho chính kết nối cũ: brain, bot và lịch sử tin nhắn giữ nguyên. Tin bot đang gửi dở lúc đó vẫn gửi xong rồi kết nối mới khởi động lại, kể cả khi bạn sửa một kết nối khác trên trang Kết nối.
- **Đăng nhập Webcake Landing (đăng nhập web) chạy được trên VPS (#2289).** Máy chủ đăng nhập của nó không nhận địa chỉ https của Javis, nên Javis tự đăng ký lại bằng địa chỉ trên chính máy (127.0.0.1). Đăng nhập xong, tab sẽ hiện một trang không tải được: dán địa chỉ của trang đó vào ô Javis mở sẵn là kết nối xong.
- **Thông báo lỗi đăng nhập không còn nhắc nhầm Meta Ads.** Máy chủ từ chối thì Javis nói đúng lý do, kèm tên thẻ khác của cùng dịch vụ (ví dụ thẻ Webcake Landing chạy trên máy với JWT).

## en
### Fixed
- **A signed-out Zalo account signs in again right from its card.** The card used to say "Check the key/URL", Reconnect opened a form with no field, and scanning the same account again was turned away as "already connected". The card now says Zalo signed the session out, Reconnect opens the QR code, and the scan renews the session of that same connection: its brains, bots and message history stay. A message the bot is sending at that moment finishes before the connection restarts, also when another connection is edited on the Connections page.
- **The Webcake Landing web sign-in works on a VPS (#2289).** Its sign-in server does not accept Javis's https address, so Javis registers the address on the machine itself (127.0.0.1) instead. After signing in, the tab shows a page that does not load: paste that page's address into the box Javis opens and the connection is done.
- **Sign-in errors no longer blame Meta Ads by mistake.** When a server refuses, Javis gives the real reason and names the other card of the same service (for example the Webcake Landing card that runs on the machine with a JWT).
