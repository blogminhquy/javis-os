---
bump: patch
title: Windows Setup no longer fails building cryptography on a 32-bit or ARM Python
---
## vi
### Sửa lỗi
- **Cài Javis trên Windows không còn dừng ở bước 4 với lỗi "Failed building wheel for cryptography".** Thư viện cryptography giờ chỉ có bản dựng sẵn cho Python 64-bit, nên máy có sẵn Python 32-bit hay bản ARM thì bước cài thư viện luôn hỏng, chạy lại Setup cũng vậy. Setup nay chỉ nhận Python 64-bit: máy chỉ có bản khác thì cài thêm Python 3.12 64-bit riêng cho Javis (bản cũ để nguyên), và tự dựng lại thư mục `.venv` hỏng từ lần cài trước. Cài thư viện, cả lúc cập nhật, cũng ưu tiên bản dựng sẵn.

## en
### Fixed
- **Installing Javis on Windows no longer stops at step 4 with "Failed building wheel for cryptography".** The cryptography library now ships ready-made builds only for 64-bit Python, so a PC with a 32-bit or ARM Python always failed the library step, and running Setup again did the same. Setup now accepts only a 64-bit Python: a PC with another build gets its own Python 3.12 64-bit for Javis (the old one stays), and a broken `.venv` from an earlier run is rebuilt. Installing libraries, updates included, also prefers ready-made builds.
