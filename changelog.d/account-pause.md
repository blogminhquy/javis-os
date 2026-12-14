---
bump: patch
title: Accounts besides the owner's pause when user management is off
---

## vi

### Bảo mật
- **Tắt hoặc gỡ phần quản lý người dùng thì chỉ còn chủ máy dùng được Javis**: tài khoản của người khác không đăng nhập được, phiên và mã truy cập API đang có của họ bị từ chối, việc họ đã xếp hàng không chạy. Không có gì bị xoá: bật lại thì mọi thứ chạy tiếp như cũ.
- **Khoá một tài khoản thì việc đang xếp hàng của người đó cũng đứng lại**, việc của chủ máy và của người khác vẫn chạy.

## en

### Security
- **With user management turned off or removed, only the owner can use Javis**: other people's accounts cannot sign in, their existing sessions and API tokens are refused, and the work they queued does not start. Nothing is deleted: turn it back on and everything carries on.
- **Locking an account also holds that person's queued work**, while the owner's and everyone else's keeps running.
