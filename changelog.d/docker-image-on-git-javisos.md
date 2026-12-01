---
bump: minor
title: The Docker image moves to git.javisos.com
---
## vi
### Cải thiện
- **Image Docker chính thức nay là `git.javisos.com/javis-os:latest`**, lưu trên Cloudflare, thay cho ghcr.io đã ngừng theo tài khoản GitHub. Máy chạy Docker cần đổi dòng `image:` trong file compose một lần, sau đó nút Cập nhật chạy như cũ.
- **Mỗi bản mới tải về nhẹ hơn:** thư viện Python nằm dưới Claude Code và Codex, nên khi hai CLI này lên bản mới thì không phải tải lại gần 600MB thư viện.
- **Nút Cập nhật trên Docker báo đúng hơn** khi bản mới đã phát hành mà image chưa đóng gói xong: image được đóng gói theo đợt, thường xong trong ngày.

## en
### Improved
- **The official Docker image is now `git.javisos.com/javis-os:latest`**, stored on Cloudflare, replacing ghcr.io, which went with the GitHub account. Docker machines change the compose file's `image:` line once; after that the Update button works as before.
- **Each new version downloads less:** the Python packages sit below Claude Code and Codex, so a new CLI version no longer re-downloads about 600 MB of packages.
- **The Update button on Docker explains the wait better** when a version is out but its image is not built yet: images are built in batches, usually within the day.
