---
bump: patch
title: Check for new releases every six hours instead of on every page call
---
## vi
### Sửa lỗi
- **Javis không còn hỏi máy chủ phát hành liên tục.** Số phiên bản mới chỉ được hỏi 6 tiếng một lần (mỗi máy lệch nhau một chút) và một lần khi Javis khởi động, kết quả lưu lại trên máy. Trước đây mỗi lần mở trang là một lần hỏi, có máy hỏi hàng nghìn lần một ngày.
- **Nhật ký cập nhật và tin cộng đồng chỉ tải khi có bản mới.** Trang Cập nhật và chuông tin tức đọc bản đã lưu nên mở nhanh hơn. Tin cộng đồng mới sẽ tới máy cùng bản phát hành kế tiếp. Nút `Kiểm tra lại` vẫn hỏi sớm được, cách nhau ít nhất 10 phút.
- **Kết nối khởi động hỏng không còn tải lại gói mỗi 20 giây.** Kết nối chạy bằng `npx` (như Zalo) hỏng thì các lần thử tự động giãn ra: 1 phút, 5 phút, 30 phút, rồi 6 tiếng. Bấm kiểm tra, lưu lại kết nối hoặc đăng nhập lại là thử ngay.

## en
### Fixed
- **Javis no longer keeps asking the release server.** The newest version number is asked once every six hours (each machine at a slightly different time) and once when Javis starts, and the answer is kept on the machine. Before, every page load asked again, and some machines asked thousands of times a day.
- **The changelog and community news download only when a new release is out.** The Update page and the news bell read the kept copy, so they open faster. A new community post now arrives with the next release. The `Check again` button can still ask early, at most once every 10 minutes.
- **A connection that fails to start no longer downloads its package every 20 seconds.** For connections run through `npx` (such as Zalo), automatic retries now spread out: 1 minute, 5 minutes, 30 minutes, then 6 hours. Pressing test, saving the connection or signing in again retries at once.
