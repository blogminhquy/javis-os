---
bump: minor
title: Welcome wizard asks the language first and a new install needs no activation code
---
## vi
### Cải thiện
- **Bước đầu tiên của màn cài đặt giờ là chọn ngôn ngữ và múi giờ.** Chọn xong là cả màn đổi ngay sang ngôn ngữ đó, kể cả bước tạo tài khoản.
- **Cài mới không còn hỏi mã kích hoạt.** Mở link Javis là tạo tài khoản được ngay, từ máy nào cũng vậy. Hãy tạo tài khoản ngay sau khi cài, vì trước đó ai mở link trước sẽ thành chủ.
- Lỡ người lạ tạo trước: điền `JAVIS_ADMIN_PASSWORD` và `JAVIS_RESET_2FA=1` trong Hostinger rồi Redeploy để lấy lại. Máy đã có chủ mà mất mật khẩu thì vẫn khoá như cũ.
- Muốn giữ mã như trước: đặt `JAVIS_REQUIRE_SETUP_CODE=1`. Mã khi đó nằm sẵn trong Logs, popup hướng dẫn có nút chép lệnh.

## en
### Improved
- **The first step of the welcome wizard is now language and time zone.** Picking a language turns the whole wizard to it at once, the account step included.
- **A new install no longer asks for an activation code.** Open the Javis link and create the account right away, from any device. Create it right after installing, because until then whoever opens the link first becomes the owner.
- If a stranger got there first, set `JAVIS_ADMIN_PASSWORD` and `JAVIS_RESET_2FA=1` on Hostinger and Redeploy to take it back. A server that had an owner and lost the password stays locked as before.
- To keep the code as before, set `JAVIS_REQUIRE_SETUP_CODE=1`. The code then waits in the logs, and the help popup has copy buttons.
