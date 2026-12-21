---
bump: minor
title: One member answers a plain team message, picked by a small routing call
---
## vi
### Cải thiện
- **Chat Team: mỗi tin chỉ một cộng sự trả lời, và chỉ người đó đọc ngữ cảnh.** Tin không gọi tên ai giờ đi qua bộ chia việc của trưởng nhóm: một lượt gọi nhỏ trên model việc nền, chỉ đọc tin mới, vài tin gần nhất và danh sách thành viên, rồi chọn đúng một cộng sự. Trước đây trưởng nhóm luôn trả lời bằng toàn bộ ngữ cảnh, sau đó các cộng sự khác còn có thể nhảy vào thêm.
- **Tin dễ thì suy luận ít.** Bộ chia việc đánh giá tin dễ hay khó: câu như "cảm ơn em" chạy ở mức suy luận thấp, việc như lên kế hoạch chạy ở mức của chính cộng sự. Mức này chỉ hạ xuống, không bao giờ vượt mức đã đặt cho cộng sự.
- **Gọi tên thẳng (@) thì bỏ qua bộ chia.** Tin đi thẳng tới cộng sự được gọi như cũ. Bộ chia việc lỗi hay chậm thì trưởng nhóm trả lời như trước, không mất câu trả lời.

## en
### Improved
- **Team chat: one member answers each message, and only that member reads the context.** A message that names nobody now goes through the leader's router: one small call on the background model that reads only the new message, the last few messages and the member list, then picks exactly one member. Before, the leader always answered with the whole context and other members could then join in.
- **Easy messages think less.** The router rates each message: a "thank you" runs at a low thinking level, a planning request runs at the member's own level. The level only goes down, never above what is set for the member.
- **Naming a member (@) skips the router.** The message goes straight to that member as before. If the router fails or is slow, the leader answers as it used to, so no answer is lost.
