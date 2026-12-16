---
bump: patch
title: The project menu keeps its folders after another brain is made the default
---
## vi
### Sửa lỗi
- **Đổi brain mặc định không còn làm mất thư mục project.** Trước đây menu project của brain vừa đặt làm mặc định trống trơn, còn project của brain cũ lại chạy sang. Nay mỗi project nằm đúng brain của nó, project cũ tự về đúng chỗ khi khởi động lại.

## en
### Fixed
- **Making another brain the default no longer empties the project menu.** The new default's menu used to lose its projects while the old default's showed up there. Each project now stays with its own brain, and existing ones are put back where they belong on restart.
