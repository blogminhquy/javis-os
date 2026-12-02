---
bump: patch
title: A Muse guide, linked from the Muse card, and Muse Gateway hosted on git.javisos.com
---
## vi
### Cải thiện
- **Hướng dẫn dùng Muse.** Trang mới giải thích hai cách dùng Muse trong Javis: API key chính thức của Meta qua thẻ OpenAI Compatible (khuyên dùng), hoặc cookie tài khoản Muse qua Muse Gateway (bản beta). Thẻ Muse trên trang Models có link "Hướng dẫn dùng Muse" ngay dưới ô cookie, trong cảnh báo khi không nối được gateway và trong nút (i).
- **Cài Muse Gateway bằng một lệnh.** Javis build sẵn gateway từ mã nguồn mở và để ở git.javisos.com, kèm mã kiểm tra: Windows dùng `irm https://git.javisos.com/dl/muse/latest/install.ps1 | iex`, macOS và Linux dùng `curl -fsSL https://git.javisos.com/dl/muse/latest/install.sh | sh`. Javis chạy bằng Docker trên VPS thì thêm dịch vụ `git.javisos.com/muse-gateway` vào file compose, hướng dẫn có sẵn đoạn YAML.

### Sửa lỗi
- **Trên Mac, Javis tự đọc được khoá quản trị của Muse Gateway** (trước đây tìm sai thư mục nên phải gõ tay).
- **Gateway đổi cổng (`muse serve --port 8090`) thì Javis tự nhận cổng mới,** không cần gõ lại địa chỉ.

## en
### Improved
- **A Muse guide.** A new page explains the two ways to use Muse in Javis: Meta's official API key through the OpenAI Compatible card (recommended), or a Muse account cookie through Muse Gateway (beta). The Muse card on the Models page links to it under the cookie box, in the warning when the gateway cannot be reached, and in the (i) button.
- **Muse Gateway installs with one command.** Javis builds the gateway from its open source code and hosts it on git.javisos.com with checksums: on Windows `irm https://git.javisos.com/dl/muse/latest/install.ps1 | iex`, on macOS and Linux `curl -fsSL https://git.javisos.com/dl/muse/latest/install.sh | sh`. With Javis in Docker on a VPS, add the `git.javisos.com/muse-gateway` service to the compose file; the guide has the YAML.

### Fixed
- **On a Mac, Javis reads Muse Gateway's admin key by itself** (it used to look in the wrong folder, so the key had to be typed).
- **When the gateway moves to another port (`muse serve --port 8090`), Javis follows it** without the address being typed again.
