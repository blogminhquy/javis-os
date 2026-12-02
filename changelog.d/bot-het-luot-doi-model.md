---
bump: minor
title: A customer bot can answer on the next model when its own model is out of quota
---
## vi
### Thêm mới
- **Bot hết lượt dùng model thì trả lời bằng model kế tiếp.** Trong cài đặt từng bot có công tắc mới "Hết lượt dùng model: trả lời bằng model kế tiếp". Bật lên, khi model của bot hết hạn mức (ví dụ Antigravity báo hết quota), bot trả lời khách bằng model kế tiếp theo thứ tự ở trang Models, vẫn đúng vai Agent và mức quyền của bot. Lượt nào bot đã dùng công cụ thì không chạy lại, để không làm một việc hai lần. Khách không thấy dòng báo đổi model. Mặc định tắt.

## en
### Added
- **A bot out of model quota can answer on the next model.** Each bot's settings have a new switch, "Model out of quota: answer on the next model". When it is on and the bot's model runs out of quota (for example Antigravity's "quota reached"), the bot answers the customer on the next model of the Models page's order, keeping its Agent and access level. A turn that already used a tool is not run again, so nothing is done twice. The customer never sees the routing line. Off by default.
