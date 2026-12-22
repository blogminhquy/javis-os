---
bump: patch
title: Tighter defaults for customer bots, packs and sign-in links
---
## vi
### Bảo mật
- **Bot trả lời khách chỉ làm việc với tài liệu của cửa hàng và của đúng cuộc trò chuyện đó.** Trí nhớ, cộng sự, quy trình, việc và lịch hẹn của bạn, cùng file và ảnh khách khác gửi đều là của riêng bạn. Bot ở mức Toàn quyền giữ nguyên như cũ.
- **Lời nhắc do khách nhờ bot đặt chỉ gồm tên, nội dung và giờ.** Nơi nhận, cuộc gọi, tin thoại và script là của riêng bạn chọn.
- **Gói trong Kho cài đặt phải là mã đọc được.** Gói có kèm file đã biên dịch sẽ bị từ chối ngay ở bước xem trước, kèm tên file.
- **Đăng nhập kết nối chỉ mở địa chỉ web.** Máy chủ kết nối đưa địa chỉ kiểu khác thì Javis báo lỗi thay vì mở.
- **Nút trong thẻ chỉ bấm được ở câu trả lời của Javis.** Cùng thẻ đó nằm trong file, bản xem trước hay tin nhắn thì chỉ để đọc.
- **Công cụ mở app trên máy chỉ dành cho chủ, và chỉ mở theo đường dẫn những loại file để xem** như tài liệu, ảnh, âm thanh, video, file nén.
- **Script của `javis_code` chạy trong khung riêng chặt hơn**, đồng thời đọc được ngày tháng bằng `strptime`.
### Sửa lỗi
- **`JAVIS_RESET_2FA` và `JAVIS_REQUIRE_SETUP_CODE` có tác dụng khi cài bằng Docker Compose và Hostinger.** File compose cũ thì thêm dòng đó vào khối `environment`, xem trang Bảo mật và tài khoản.

## en
### Security
- **A bot that answers customers works only with the shop's documents and those of that conversation.** Memory, partners, workflows, your own tasks and appointments, and the files and pictures other customers sent stay yours. A bot at Full access is unchanged.
- **A reminder a customer asks a bot to set is a name, a text and a time.** Who receives it, a call, a voice note and scripts are yours to choose.
- **A pack in the Store must be readable code.** One that carries compiled files is refused at the preview, with the file's name.
- **Signing in to a connection opens web addresses only.** If the server gives any other kind, Javis shows an error instead of opening it.
- **Buttons in a card work only in an answer from Javis.** The same card in a file, a preview or a message is there to read.
- **The tools that open apps on the computer are the owner's only, and open by path only files made for viewing**, such as documents, pictures, sound, video and archives.
- **`javis_code` scripts run in a tighter sandbox**, and can now read dates with `strptime`.
### Fixed
- **`JAVIS_RESET_2FA` and `JAVIS_REQUIRE_SETUP_CODE` work on Docker Compose and Hostinger installs.** With an older compose file, add the line to the `environment` block, see Security and accounts.
