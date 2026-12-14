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
- **Trung tâm kết nối lấy người gọi từ lượt do máy chủ gắn, không theo header bên gọi tự ghi.** Khoá riêng của lượt chỉ mở được trung tâm cho lượt của tài khoản không phải chủ, và hết hiệu lực khi lượt xong.
- **Tài khoản không phải chủ chưa dùng được công cụ plugin** (nhắc lịch, vòng lặp, nhóm...) và các công cụ chỉ dành cho chủ, vì việc nền tạo từ đó chưa ghi ai tạo và sẽ chạy bằng quyền của chủ. Lượt mang dấu "không ai" không giữ kết nối nào.

## en

### Security

- **Existing connections are the owner's by default.** Another account sees and calls only the connections it was granted, at the granted level: Read only, Draft writes, or Full access. A connection that was not granted does not exist for that account. An install with one owner is unchanged.
- **A person's level never exceeds the connection's own.** A connection set to Read only stays read only whoever is granted Full access.
- **Taking a grant back holds on the very next call**, even for a turn already running: a lower level, a removed grant, a locked account or user management turned off all stop it at once.
- **A tool that does not say whether it reads or writes counts as a write** for an account that is not the owner, so Read only never runs it. Nothing changes for the owner.
- **The hub takes the caller from the turn the server bound, not from a header the caller wrote.** A turn's own key opens the hub only for a turn of an account that is not the owner, and stops working when the turn ends.
- **An account that is not the owner cannot use plugin tools yet** (reminders, loops, teams...) nor the owner-only tools, because background work made through them does not record who made it and would run with the owner's reach. A turn stamped with nobody holds no connection.
