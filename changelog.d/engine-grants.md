---
bump: minor
title: Grok Build and Antigravity tools for chosen accounts, with warnings
---

## vi

### Thêm mới
- Chủ có thể cho từng tài khoản dùng công cụ riêng của Grok Build hoặc Antigravity, qua nhà cấp quyền (câu hỏi `kind: "engine"`). Không được cấp thì hai bộ não này vẫn trả lời như trước.
- Grok được cấp chỉ đọc file bằng công cụ của nó, ghi file đi qua công cụ của Javis theo quyền của người đó. Công cụ web riêng của Grok bị tắt, tìm web đi qua công cụ của Javis. Bước nào lạ là lượt dừng.
- Antigravity được cấp chạy công cụ riêng trong một thư mục nháp trống. Ra ngoài thư mục đó hay chạy lệnh máy vẫn luôn bị từ chối.
- Câu cảnh báo và nhãn cho từng bộ não, để màn quản lý thành viên dùng lại.

### Bảo mật
- Quyền được hỏi lại trong lúc lượt chạy, mỗi khi engine báo việc mới. Bị rút là lượt dừng và bỏ phần chữ.
- Mỗi lần cấp hoặc rút đều ghi vào nhật ký bảo mật.

## en

### Added
- The owner can give one account Grok Build's or Antigravity's own tools, through the permission provider (question `kind: "engine"`). Without it both engines answer as before.
- A granted Grok reads files with its own tools only; files are written through Javis's tools, with that person's rights. Grok's own web tools are off; web search goes through Javis's tools. An unknown step stops the turn.
- A granted Antigravity runs its own tools in an empty scratch folder. Reaching outside it or running a command is still always refused.
- A warning and a label for each engine, for the member screen to reuse.

### Security
- The grant is asked again while the turn runs, each time the engine reports something. Taken back, the turn stops and its text is dropped.
- Every grant and every revoke is written to the security log.
