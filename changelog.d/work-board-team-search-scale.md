---
bump: patch
title: The Work board, assistant job counts and team search stay fast with a large history
---
## vi
### Cải thiện
- **Trang Việc mở nhanh dù đã có rất nhiều việc cũ.** Thử với 200.000 việc: mở bảng từ khoảng 1,9 giây còn dưới 0,1 giây, lần kiểm tra thay đổi mỗi 3 giây từ 0,4 giây còn vài phần nghìn giây. Tốc độ giờ không còn phụ thuộc vào số việc đã lưu trữ.
- **Thống kê "thời gian tiết kiệm" tải nhanh hơn khoảng 10 lần** (3,8 giây còn 0,4 giây ở mức thử trên).
- **Số việc đang chạy của từng trợ lý tải nhanh hơn khoảng 6 lần** khi có nhiều nhóm (thử với 300 nhóm: 6,9 giây còn 1,1 giây).
- **Tìm trong chat nhóm nhanh hơn khoảng 10 lần** ở nhóm có 100.000 tin: tìm không ra từ 6,8 giây còn 0,7 giây, tìm có kết quả còn vài chục phần nghìn giây.
- **Mỗi lần một việc đổi trạng thái nhẹ hơn** khi bảng có hàng nghìn việc: file `Javis/kanban.json` vẫn cùng nội dung, giờ mỗi việc nằm trên một dòng.

## en
### Improved
- **The Work page opens fast however many old jobs there are.** Tested with 200,000 jobs: opening the board went from about 1.9 seconds to under 0.1, and the change check every 3 seconds from 0.4 seconds to a few milliseconds. Speed no longer depends on the number of archived jobs.
- **The "time saved" statistics load about 10 times faster** (3.8 seconds down to 0.4 in the test above).
- **Running job counts per assistant load about 6 times faster** with many teams (tested with 300 teams: 6.9 seconds down to 1.1).
- **Search in a team chat is about 10 times faster** in a team with 100,000 messages: a search with no result went from 6.8 seconds to 0.7, and one with results takes a few hundredths of a second.
- **Each job status change is lighter** on a board with thousands of jobs: the file `Javis/kanban.json` keeps the same content, now with one job per line.
