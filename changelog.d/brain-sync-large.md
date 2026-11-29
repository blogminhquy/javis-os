---
bump: patch
title: Large brains sync to GitHub again, and a failing backup rings the bell
---
## vi
### Sửa lỗi
- **Đồng bộ brain lớn với GitHub không còn bị cắt sau 30 giây.** Các bước git chạy cả cây thư mục nay có tới 15 phút, nên lần đồng bộ đầu của brain nhiều file chạy xong được. Nếu vẫn quá giờ, lỗi nói rõ bước nào và cần làm gì.
- **Sao lưu nhẹ hơn.** Thư mục tạm (tmp, temp, node_modules, cache) và bản chép skill trong `.claude/skills` mà Javis tự dựng lại từ `skills/` không còn được đẩy lên. Skill cũ chỉ nằm ở `.claude/skills` vẫn được sao lưu.

### Cải thiện
- **Sao lưu lỗi hai lần liên tiếp thì báo lên chuông**, mỗi ngày một lần, kèm lỗi gần nhất. Đồng bộ lại được thì thông báo tự đánh dấu đã đọc.

## en
### Fixed
- **Large brains sync to GitHub again instead of stopping after 30 seconds.** Git steps that walk the whole folder now get up to 15 minutes, so the first sync of a brain with many files finishes. If a step still runs out of time, the error says which one and what to do.
- **Lighter backups.** Temporary folders (tmp, temp, node_modules, caches) and the `.claude/skills` copy that Javis rebuilds from `skills/` are no longer pushed. An older skill that only lives in `.claude/skills` is still backed up.

### Improved
- **A backup that fails twice in a row rings the bell**, once a day, with the last error. The notice marks itself read once a sync succeeds.
