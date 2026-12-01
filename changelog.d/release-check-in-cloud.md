---
bump: patch
title: Releases are checked in the cloud session, without GitHub Actions
---
## vi
### Cải thiện
- **Bản mới được kiểm tra đầy đủ ngay trên máy cloud trước khi phát hành**, không phải chờ GitHub, nên ra bản nhanh hơn. Test nào đỏ vì lý do nằm ngoài mã thì có danh sách riêng kèm lý do; test đỏ mới vẫn chặn phát hành.

## en
### Improved
- **Each new version is fully checked in the cloud session before it ships**, with no wait for GitHub, so releases come out faster. Tests that fail for a reason outside the code have their own list with the reason; a new failure still blocks the release.
