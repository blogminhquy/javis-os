---
bump: patch
title: Chats sent through Javis Gate run as the owner's again
---
## vi
### Sửa lỗi
- **Tin gửi qua Javis Gate lại chạy với quyền của chủ.** Từ bản 0.731.3, trên máy có đặt mật khẩu hoặc mở qua tên miền, lượt chat mà ChatGPT hay Claude gửi vào Javis qua Javis Gate bị coi là của người lạ, nên các công cụ chỉ dành cho chủ (thêm việc của mình, giao việc cho Team, tự nâng cấp) bị từ chối trong lượt đó. Nay các lượt này lại là của chủ như trước.

## en
### Fixed
- **Chats sent through Javis Gate run as the owner's again.** Since 0.731.3, on an install with a password or reached through a domain, a chat turn that ChatGPT or Claude sent into Javis through Javis Gate was treated as a stranger's, so owner-only tools (your own tasks, handing a Team a job, self-improvement) were refused in that turn. These turns are the owner's again, as before.
