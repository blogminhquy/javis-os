---
bump: patch
title: Task stats, assistant job counts and team history read faster on large data
---
## vi
### Cải thiện
- **Thống kê việc mở nhanh hơn khoảng 4 lần ở khoảng 7 ngày.** Thử với 200.000 việc: từ khoảng 0,5 giây còn khoảng 0,1 giây. Khoảng 30 ngày nhanh hơn khoảng 1,5 lần; khoảng 90 ngày trở lên gần như chưa đổi.
- **Số việc trên thẻ từng trợ lý tải nhanh hơn khoảng 3 lần** khi có nhiều nhóm (thử với 300 nhóm: từ hơn 1 giây còn khoảng 0,35 giây). Nhóm không có việc đang mở không còn làm chậm phần này.
- **Tab Việc của từng trợ lý mở nhanh hơn khoảng 2 lần** ở trợ lý tham gia hơn 100 nhóm.
- **Tìm trong chat nhóm không ra kết quả nhanh hơn khoảng 2 lần** (nhóm 100.000 tin: từ 0,7 giây còn khoảng 0,35 giây).
- **Hàng đợi và chi tiết việc của nhóm mở nhanh hơn 3-5 lần** ở nhóm có lịch sử dài.
- **File `Javis/kanban.json` giờ luôn chứa việc đang làm.** Khi bảng có hơn 5.000 việc, file này trước đây chỉ giữ các việc cũ nhất; giờ giữ mọi việc chưa lưu trữ trước, phần còn lại là việc lưu trữ gần nhất. Mỗi lần ghi cũng nhẹ hơn khoảng 30%.

## en
### Improved
- **Task stats open about 4 times faster for a 7-day range.** Tested with 200,000 jobs: from about 0.5 seconds to about 0.1. A 30-day range is about 1.5 times faster; 90 days and longer is nearly unchanged.
- **Job counts on each assistant's card load about 3 times faster** with many teams (tested with 300 teams: from over 1 second to about 0.35). Teams with no open job no longer slow this down.
- **Each assistant's Jobs tab opens about 2 times faster** for an assistant in more than 100 teams.
- **A team chat search with no result is about 2 times faster** (a team with 100,000 messages: from 0.7 seconds to about 0.35).
- **A team's queue and job detail open 3-5 times faster** in a team with a long history.
- **The file `Javis/kanban.json` now always holds the work in hand.** On a board with more than 5,000 jobs it used to keep only the oldest ones; it now keeps every job not archived first, then the most recently archived ones. Each write is also about 30% lighter.
