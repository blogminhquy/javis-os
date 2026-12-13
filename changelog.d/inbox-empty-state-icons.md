---
bump: patch
title: Chatbot empty inbox lines up again, and the no-model banner shows its sentence
---
## vi
### Sửa lỗi
- **Hòm thư Chatbot lúc trống không còn bị lệch.** Biểu tượng (i) cạnh câu "Không có hội thoại nào" và biểu tượng trong nút Thêm kênh từng bị vẽ to gấp đôi và mờ đi, nên trên điện thoại chữ (i) rơi xuống dòng dưới và nút trông méo. Giờ chỉ hình minh hoạ phía trên mới to và mờ, câu và chữ (i) nằm gọn trên một dòng.
- **Dải báo "Chưa kết nối Model AI" không còn hiện mã kỹ thuật.** Lúc vừa mở app, dải báo có khi hiện chữ `cs.eng_nomodel` suốt một phút rưỡi rồi mới đổi thành câu đọc được. Giờ câu hiện đúng ngay, và đổi ngôn ngữ thì dải báo đổi theo luôn.

## en
### Fixed
- **The empty Chatbot inbox lines up again.** The (i) icon next to "No conversations" and the icon inside the Add channel button were drawn at twice their size and faded, so on a phone the (i) dropped to the next line and the button looked off. Only the illustration on top is large and faded now, and the sentence sits on one line with its (i).
- **The "No AI model connected" banner no longer shows a technical key.** Right after opening the app the banner could read `cs.eng_nomodel` for a minute and a half before turning into the real sentence. It now shows the sentence at once, and follows a language change right away.
