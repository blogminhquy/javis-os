---
bump: patch
title: Coworkers with a long guide finish their work on Claude Code
---
## vi
### Sửa lỗi
- **Cộng sự có tài liệu dài không còn dừng giữa chừng trên Claude Code.** Trước đây Javis cho mọi cuộc chat cùng một mức chứa, nên cộng sự có phần hướng dẫn và bộ nhớ dài gần như hết chỗ trước khi bắt đầu, rồi dừng với dòng tiếng Anh "Autocompact is thrashing". Nay phần hướng dẫn dài được cộng thêm chỗ riêng, còn cuộc chat thường vẫn như cũ để tiết kiệm hạn mức.
- **Đầy giữa chừng thì làm tiếp, không mất việc.** Khi một việc đọc quá nhiều dữ liệu, Javis nới chỗ và làm tiếp đúng chỗ đang dở, các bước đã xong không chạy lại. Chỉ khi mô hình thật sự hết chỗ Javis mới dừng, và nói bằng câu dễ hiểu.

## en
### Fixed
- **Coworkers with a long guide no longer stop midway on Claude Code.** Javis used to give every chat the same amount of room, so a coworker with a long guide and memory was almost full before it started, then stopped with "Autocompact is thrashing". A long guide now gets room of its own, and an ordinary chat stays as it was to save quota.
- **A run that fills up carries on, and no work is lost.** When a request reads too much data, Javis makes more room and goes on from where it stopped, and the steps already done do not run again. Javis stops only when the model really has no more room, and says so in plain words.
