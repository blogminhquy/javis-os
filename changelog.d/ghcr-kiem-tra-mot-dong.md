---
bump: patch
title: The ghcr.io copy of the Docker image is published again
---
## vi
### Sửa lỗi
- **Máy Docker cũ lại nhận được bản mới qua ghcr.io.** Ở bản 0.686.16, bước kiểm bản chép ghcr.io so sai một dấu xuống dòng nên không đẩy được, máy còn kéo từ ghcr.io chưa thấy bản mới. Bản sau sẽ được chép lên bình thường.

## en
### Fixed
- **Older Docker installs get new versions through ghcr.io again.** In 0.686.16 the check on the ghcr.io copy tripped over a line break, so the copy was not pushed and machines still pulling from ghcr.io saw no new version. The next version is copied as usual.
