---
bump: patch
title: Opening the web terminal can no longer hang the whole server
---
## vi
### Sửa lỗi
- **Mở Terminal trong Javis không còn làm treo cả máy chủ.** Trước đây việc mở shell chạy thẳng trên luồng chính của web và có thể kẹt vĩnh viễn khi một luồng khác đang giữ khoá đúng lúc đó: web không phản hồi, Docker báo unhealthy. Giờ shell được mở ở luồng riêng, theo cách không thể kẹt như vậy; Ctrl-C vẫn chạy như cũ.
- **`javis-guard` tự khởi động lại Javis khi bị treo.** Container còn chạy nhưng unhealthy liên tục 2 phút là guard khởi động lại (tối đa một lần mỗi 15 phút). Máy cài từ trước cần Redeploy với file compose mới một lần để có guard mới.

## en
### Fixed
- **Opening the Terminal in Javis no longer hangs the whole server.** Starting the shell used to run on the web server's main loop and could block forever when another thread held a lock at that moment: the site stopped answering and Docker reported unhealthy. The shell now starts on its own thread, in a way that cannot get stuck like that; Ctrl-C works as before.
- **`javis-guard` restarts a hung Javis.** When the container keeps running but stays unhealthy for 2 minutes, the guard restarts it (at most once every 15 minutes). Machines installed earlier need one Redeploy with the new compose file to get the new guard.
