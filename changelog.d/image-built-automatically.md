---
bump: patch
title: Every new version gets its Docker image automatically
---
## vi
### Sửa lỗi
- **Máy Docker không còn kẹt ở "image đang đóng gói" khi có bản mới:** bản phát hành từ nhiều nơi từng không có image cho tới khi có người build tay. Giờ GitHub tự build image cho mỗi bản mới khi kho chưa có, rồi đưa lên cả git.javisos.com lẫn kho cũ trên GitHub, không cần mã bí mật nào.

## en
### Fixed
- **Docker installs no longer stay on "the image is still being packaged" after a release:** versions released from different places had no image until someone built it by hand. GitHub now builds the image for each new version the registry lacks and publishes it to git.javisos.com and the old registry on GitHub, with no stored secret.
