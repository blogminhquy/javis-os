---
bump: patch
title: Brains with accented names keep their tools; bots stop talking over staff
---
## vi
### Sửa lỗi
- **Brain đặt tên có dấu không còn mất hết công cụ.** Trên engine Claude Code, brain tên tiếng Việt có dấu (như "Công việc") làm Javis mất toàn bộ công cụ: Zalo, bán hàng, file, việc, nhắc lịch. Giờ tên brain được mã hoá đúng cho mọi engine, cả việc chạy nền.
- **Bot không còn chen lời khi nhân viên vừa nhắn khách.** Ở Messenger và Zalo OA, bot có bật "Nhường khi bạn nhắn tay" mà khách trả lời nhân viên trong vòng 10 giây thì bot từng trả lời chen vào. Giờ bot nhường đủ thời gian đã đặt.

## en
### Fixed
- **Brains with accented names keep all their tools.** On the Claude Code engine, a brain whose name has accented letters lost every Javis tool: Zalo, sales, files, tasks, reminders. The brain name is now encoded correctly for every engine, background work included.
- **Bots no longer talk over staff.** On Messenger and Zalo OA, with "Step aside after you type" set, a bot answered when the customer replied to a staff member within 10 seconds. It now steps aside for the full time set.
