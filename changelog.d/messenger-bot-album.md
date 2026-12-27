---
bump: minor
title: Messenger bots send several photos as one album
---
## vi
### Cải thiện
- **Bot Fanpage gửi nhiều ảnh thành một album.** Khách nhắn riêng cho Trang nhận các ảnh liền nhau trong một tin, thay vì mỗi ảnh một tin. Chú thích của các ảnh gom vào một tin ngay dưới album.
- Bot viết chữ xen giữa các ảnh (tên, giá từng mẫu) thì vẫn giữ đúng thứ tự như trước. Bình luận Fanpage và Instagram vẫn gửi từng ảnh.

### Sửa lỗi
- **Album gửi tay từ trang Hội thoại** được tải lên đúng cách Facebook yêu cầu. Facebook không nhận album thì Javis tự gửi từng ảnh.

## en
### Improved
- **Page bots send several photos as one album.** A customer in a private chat gets photos that follow each other in one message instead of one message per photo. Their captions come together in one message right under the album.
- When the bot writes words between photos (a name or price for each item), the order stays as before. Page comments and Instagram still get one photo per message.

### Fixed
- **Albums sent by hand from the Conversations page** are now uploaded the way Facebook asks. When Facebook refuses an album, Javis sends the photos one by one.
