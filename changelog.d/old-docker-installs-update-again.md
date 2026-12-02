---
bump: patch
title: Docker installs from before 0.686.0 can update again
---
## vi
### Sửa lỗi
- **Máy cài bằng Docker từ trước bản 0.686.0 cập nhật lại được:** các máy này báo "image Docker còn đang đóng gói" mãi không xong, vì chúng tìm bản mới ở kho image cũ trên GitHub. Mỗi bản phát hành giờ được chép sang cả kho đó, nên nút Cập nhật ngay chạy lại như trước.

## en
### Fixed
- **Docker installs from before 0.686.0 can update again:** they kept saying "the Docker image is still being packaged", because they look for a new version in the old image registry on GitHub. Every release is now copied there too, so Update now works again.
