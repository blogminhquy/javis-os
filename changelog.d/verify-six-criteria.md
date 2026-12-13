---
bump: minor
title: Every independent check now also catches numbers that do not match their source or do not add up
---
## vi
### Cải thiện
- **Bước kiểm chứng giờ soát cả con số.** Ba chỗ tự kiểm việc đã làm xong (nghiệm thu việc chạy nền, agent kiểm chứng của từng bước workflow, vòng kiểm chứng của Loop) dùng chung một bộ 6 tiêu chí: giao đủ sản phẩm, làm đúng yêu cầu, số khớp nguồn, số khớp nhau, dùng được ngay, làm xong hết. Báo cáo có số lệch với dữ liệu gốc, tổng không bằng các phần, hay % tính sai sẽ bị trả lại để sửa trước khi tới tay bạn.
- **Chỉ đánh trượt khi chỉ ra được lỗi.** Bước kiểm phải trích được con số sai và nguồn nó lệch, phép cộng đã tính lại, hay chỗ bỏ dở; điều không kiểm được, chênh lệch do làm tròn, hay số đang chạy (doanh thu hôm nay) đổi sau lúc làm thì không tính là lỗi, nên việc làm đúng không bị chạy lại oan. Lý do trượt ghi bằng ngôn ngữ của việc. Không tốn thêm lượt gọi model nào.

## en
### Improved
- **Checks now look at the numbers too.** The three places that check finished work (the acceptance check of a background job, the verify agent of a workflow step, the verify run of a loop) share one set of six criteria: delivered, as asked, true to the source, consistent, ready to use, finished. A report whose numbers differ from the source data, whose total is not the sum of its parts, or whose percentages are wrong is sent back to be fixed before it reaches you.
- **Work fails only on a problem the check can show.** The check must quote the wrong figure and the source it contradicts, the sum it recomputed, or the unfinished part; what it cannot check, a difference rounding explains, or a live figure (today's sales) that moved after the work read it is not a failure, so good work is not redone on a guess. The reason is written in the language of the job. No extra model call.
