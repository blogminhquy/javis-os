---
bump: patch
title: A brain with more than 2,000 notes shows its real counts on the graph
---

## vi

### Sửa lỗi

- **Bộ não trên 2.000 note không còn bị hiểu nhầm là đã đầy.** Trước đây đồ thị dừng đọc ở note thứ 2.000 nên ô chọn bộ não ghi "2000+" và dòng thống kê đứng mãi ở 2000. Giờ Javis đọc và đếm đủ mọi note, con số hiện ra là số thật.
- **Note nằm sau mốc 2.000 không còn mất khỏi đồ thị cùng các liên kết của nó.** Khi bộ não có hơn 2.000 note, hình vẽ lấy 2.000 note nhiều liên kết nhất thay vì 2.000 note đầu theo thứ tự thư mục, và dòng thống kê ghi rõ, ví dụ "5025 Node · 14692 Link · đang vẽ 2000".

## en

### Fixed

- **A brain with more than 2,000 notes no longer looks full.** The graph used to stop reading at note 2,000, so the brain picker said "2000+" and the statistics line stayed at 2000. Javis now reads and counts every note, and the numbers shown are the real ones.
- **Notes past the 2,000 mark no longer drop off the graph with their links.** When a brain has more than 2,000 notes, the picture takes the 2,000 best-connected notes instead of the first 2,000 in folder order, and the statistics line says so, for example "5025 Nodes · 14692 Links · drawing 2000".
