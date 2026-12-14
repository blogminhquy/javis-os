---
bump: patch
title: A connection is used by another account only as far as it was granted
---

## vi

### Bảo mật

- **Kết nối đang có mặc định chỉ chủ máy dùng.** Tài khoản khác chỉ thấy và gọi được kết nối đã được cấp, ở đúng mức được cấp: Chỉ đọc, Ghi nháp, hoặc Toàn quyền. Kết nối chưa cấp thì với người đó coi như không tồn tại. Máy chỉ có một chủ thì không đổi gì.
- **Mức cấp cho người không bao giờ vượt mức của chính kết nối.** Kết nối đặt Chỉ đọc thì cấp Toàn quyền cho ai cũng vẫn chỉ đọc.
- **Thu hồi là có hiệu lực ngay ở lần gọi kế tiếp**, kể cả với lượt đang chạy dở: hạ mức, bỏ cấp, khoá tài khoản hay tắt phần quản lý người dùng đều chặn ngay.
- **Công cụ chưa khai rõ là đọc hay ghi thì coi là ghi** với tài khoản không phải chủ, nên mức Chỉ đọc không chạy được nó. Với chủ máy vẫn như cũ.
- **Ai đang gọi là do máy chủ xác định, không theo lời tự khai của bên gọi.** Mỗi lượt có một khoá riêng do máy chủ cấp, hết lượt là khoá hết hiệu lực.

## en

### Security

- **Existing connections are the owner's by default.** Another account sees and calls only the connections it was granted, at the granted level: Read only, Draft writes, or Full access. A connection that was not granted does not exist for that account. An install with one owner is unchanged.
- **A person's level never exceeds the connection's own.** A connection set to Read only stays read only whoever is granted Full access.
- **Taking a grant back holds on the very next call**, even for a turn already running: a lower level, a removed grant, a locked account or user management turned off all stop it at once.
- **A tool that does not say whether it reads or writes counts as a write** for an account that is not the owner, so Read only never runs it. Nothing changes for the owner.
- **Who is calling is decided by the server, not by what the caller claims.** Each turn carries its own key issued by the server, and the key stops working when the turn ends.
