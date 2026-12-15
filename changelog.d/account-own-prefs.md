---
bump: minor
title: "Each account keeps its own menu order, voice, default brain and main model"
---
## vi
### Thêm mới
- Mỗi tài khoản (không phải chủ máy) lưu được lựa chọn riêng: thứ tự menu, giọng nói, Brain mặc định, bộ não chính. Đọc và đổi qua `GET /me/prefs`, `POST /me/prefs`. Lựa chọn của chủ máy vẫn ở trang Cài đặt và Models như cũ.
- Chat mới của tài khoản mở trên Brain mặc định của người đó, và chạy bằng bộ não người đó chọn. Tin thoại trong lượt của tài khoản đọc bằng giọng người đó chọn.

### Bảo mật
- Brain và bộ não lưu riêng chỉ là mong muốn, được kiểm lại mỗi lượt: chỉ Brain tài khoản được mở, chỉ bộ não đã kết nối trên máy và được chủ máy cấp (lượt chạy tốn khoá hay gói của chủ). Bị rút quyền, mất khoá hay bộ não bị đăng xuất thì tự về lựa chọn của máy. Xoá tài khoản thì xoá luôn lựa chọn riêng.
- Tệp lựa chọn riêng bị hỏng thì không bị ghi đè, để không mất lựa chọn của người khác.

## en
### Added
- Each account other than the owner keeps its own choices: menu order, voice, default brain and main model, read and changed through `GET /me/prefs` and `POST /me/prefs`. The owner's choices stay on the Settings and Models pages.
- A new chat of an account opens on its own default brain and runs on the model it picked. Voice notes in its turns use its own voice.

### Security
- A stored brain or model is only a wish, checked again on every turn: only a brain the account may open, only a model connected on this install and granted by the owner (its turns spend the owner's key or plan). A grant taken back, a key removed or a card signed out falls back to the install's choice. Removing an account removes its choices.
- A choices file that cannot be read is never overwritten, so other accounts' choices are not lost.
