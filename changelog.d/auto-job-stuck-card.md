---
bump: minor
title: Stuck Auto jobs say how to fix them, retry for real and close by themselves
---
## vi
### Cải thiện
- **Thẻ việc Auto kẹt vì bộ não việc nền giờ nói rõ cách gỡ.** Thay cho "Bộ não việc nền chưa chạy được", thẻ ghi cần đổi sang Claude Code hoặc một API, có nút **Đổi bộ não** mở thẳng trang Mô hình và nút **Thử lại** chạy lại việc thật.
- **Việc kẹt không gỡ được thì Javis tự đóng sau 3 ngày**, kèm một tin báo trong chat. Thẻ ghi trước điều này để bạn biết.
- **"Giao kiểm chứng" đổi thành "Nhờ kiểm tra lại"** và chỉ hiện trên việc đã xong, vì việc đang kẹt chưa có gì để kiểm.

## en
### Improved
- **An Auto job stuck on the background engine now says how to fix it.** Instead of "The background engine cannot run yet", the card says to switch to Claude Code or an API engine, with a **Change engine** button that opens the Models page and a **Retry** button that really runs the job again.
- **A job stuck on something Javis cannot clear closes by itself after 3 days**, with a notice in chat. The card says so in advance.
- **"Assign a check" is now "Ask for a re-check"** and shows only on finished jobs, since a stuck job has nothing to check yet.
