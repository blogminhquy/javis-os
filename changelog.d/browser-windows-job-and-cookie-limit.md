---
bump: patch
title: The Browser page closes with Javis on Windows and never cuts another site's cookies
---
## vi
### Sửa lỗi
- **Trình duyệt tắt theo Javis trên Windows.** Trước đây Javis bị treo hay bị tắt từ Task Manager thì Chromium của trang Trình duyệt vẫn chạy, còn giữ các phiên đăng nhập. Giờ nó nằm trong một Job object của Windows và tắt cùng Javis.
- **Không còn cắt bớt cookie của trang khác.** Một đăng nhập gần đủ 600 cookie mà bấm Cập nhật thì Javis báo rõ và bảo lưu thành đăng nhập mới. Lưu ngược lúc tắt thì giữ nguyên bản trong kho.

## en
### Fixed
- **The browser closes with Javis on Windows.** Before, when Javis crashed or was ended from Task Manager, the Browser page's Chromium kept running with its sign-ins. It now sits in a Windows Job object and ends with Javis.
- **Another site's cookies are never cut.** Updating a sign-in close to 600 cookies now says so and suggests saving a new sign-in. The save on stop keeps the stored copy.
