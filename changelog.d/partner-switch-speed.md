---
bump: patch
title: Faster partner switching and no lost chat when one read fails
---
## vi
### Sửa lỗi
- **Trang Cộng sự không còn báo "Không mở được hội thoại" chỉ vì một lượt hỏi máy chủ hỏng.** Hội thoại đã nhớ của cộng sự vẫn hiện để đọc và nhắn tiếp, thay vì bị xoá trắng kèm câu báo lỗi.
### Cải thiện
- **Bấm đổi cộng sự nhẹ hơn hẳn với máy chủ.** Mỗi lần bấm trước đây kéo theo cả các hội thoại của cộng sự vừa rời đi (bấm nhanh liên tục có thể lên tới 40 lượt đọc một lần bấm). Giờ chỉ còn 5 đến 9 lượt, đúng của hội thoại đang mở.
- **Sau khi tải lại trang, bấm vào cộng sự là thấy hội thoại ngay.** Javis nhớ hội thoại gần nhất của từng cộng sự ngay trong trình duyệt, kể cả Javis Core, nên không phải chờ hai lượt hỏi máy chủ nối tiếp nhau.

## en
### Fixed
- **The Partners page no longer shows "Could not open conversation" because one request to the server failed.** The partner's remembered chat stays on screen, readable and ready for a message, instead of being cleared with an error.
### Improved
- **Switching partners is much lighter on the server.** Each click used to carry the chats of the partner just left (quick clicks could reach 40 reads per click). Now it is 5 to 9 reads, all for the chat being opened.
- **After a page reload, a click on a partner shows its chat at once.** Javis remembers each partner's latest chat in the browser, Javis Core included, so the click no longer waits for two requests in a row.
