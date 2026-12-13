---
bump: patch
title: The app asks the server less often and loads less code when it opens
---

## vi

### Cải thiện
- Menu bên trái (chấm đỏ chưa đọc và số cạnh Nhiệm vụ) giờ hỏi máy chủ một lần cho mỗi lần cập nhật, thay vì ba lần. Menu cập nhật mỗi khi có tin mới, khi quay lại tab và mỗi phút một lần, nên máy chủ nhẹ việc hơn rõ khi mở nhiều tab.
- Lúc mở app bớt hai lệnh gọi trùng nhau (cài đặt và tình trạng kết nối bị hỏi hai lần cách nhau 0,1 giây). Tính cả menu, một lần mở app lần đầu bớt 4 lệnh gọi, các lần sau bớt 3.
- Mã của bốn chỗ chỉ dùng ở một trang (Cookies, Terminal, hộp đồng bộ GitHub ở trang Tự học, phần đọc cấu hình của form thêm MCP) không còn tải lúc mở app, mà tải khi mở đúng trang đó hoặc lúc app rảnh. Mã tải lúc mở app giảm 65 KB (khoảng 2%).

### Sửa lỗi
- Khi máy chủ không trả lời (mất mạng, đang khởi động lại), chấm đỏ trên menu giữ nguyên thay vì tắt hết rồi bật lại.

## en

### Improved
- The left menu (unread dots and the number next to Tasks) now asks the server once per refresh instead of three times. It refreshes on every new message, when you come back to the tab and once a minute, so the server has clearly less to do with several tabs open.
- Two duplicate requests are gone from the start (settings and connection health were each asked twice, 0.1 s apart). Counting the menu, a first start makes 4 fewer requests and later starts 3 fewer.
- The code of four things that only one page uses (Cookies, Terminal, the GitHub sync box of the Self-learning page, the config reader of the add-MCP form) no longer loads when the app opens. It loads when that page opens, or while the app is idle. Start-up code is 65 KB smaller (about 2%).

### Fixed
- When the server does not answer (offline, restarting), the red dots on the menu stay as they are instead of all going out and coming back.
