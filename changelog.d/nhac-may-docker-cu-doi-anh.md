---
bump: patch
title: Docker installs still pulling from ghcr.io are shown the move to git.javisos.com
---
## vi
### Cải thiện
- **Máy Docker cài trước 0.686.0 được nhắc đổi nguồn cập nhật.** Máy còn lấy bản mới từ ghcr.io (nằm trên GitHub) thấy lời nhắc ở thẻ phiên bản: một lệnh cho VPS, hoặc các bước trong Docker Manager của Hostinger, để chuyển sang git.javisos.com một lần và vẫn cập nhật được khi GitHub gặp sự cố. Dữ liệu giữ nguyên.

## en
### Improved
- **Docker installs from before 0.686.0 are told how to move their update source.** A machine still pulling from ghcr.io (which lives on GitHub) sees a notice on its version card: one command for a VPS, or the Docker Manager steps on Hostinger, to move to git.javisos.com once and keep updating if GitHub has trouble. Data is kept.
