---
bump: minor
title: Bots read a customer's profile picture once to address them right
---
## vi
### Thêm mới
- **Bot biết gọi khách là anh hay chị nhờ ảnh đại diện.** Lần đầu bot trả lời một khách ở chat riêng trên Zalo OA, Messenger, Instagram hay Zalo cá nhân, một bộ não xem được ảnh nhìn ảnh đại diện một lần và chỉ ghi lại giới tính, độ tuổi và cách gọi. Bot dùng phỏng đoán đó khi chưa có gì chắc hơn, không nhắc tới ảnh với khách. Ảnh là logo, phong cảnh hay nhiều người thì bot vẫn gọi "anh/chị". Tắt bằng `JAVIS_AVATAR_HINT=0`.

## en
### Added
- **Bots address a Vietnamese customer the right way from their profile picture.** The first time a bot answers a customer in a private chat on Zalo OA, Messenger, Instagram or personal Zalo, a brain that can see images looks at the profile picture once and keeps only gender, age group and form of address. The bot uses that guess when nothing surer is known and never mentions the picture to the customer. A logo, a landscape or a group keeps the neutral form of address. Switch it off with `JAVIS_AVATAR_HINT=0`.
