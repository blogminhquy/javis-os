---
bump: patch
title: One permission check for every route, and every route declares who may use it
---
## vi
### Bảo mật
- **Mỗi đường API giờ khai rõ ai được dùng.** Javis có một bảng ghi từng đường là chỉ dành cho chủ, cho thành viên, hay công khai. Đường nào chưa khai thì mặc định chỉ chủ dùng được.
- **Một chỗ duy nhất trả lời câu hỏi "người này có được làm việc này không".** Chủ thì luôn được. Người chưa đăng nhập chỉ vào được đường công khai. Hôm nay Javis vẫn chỉ có một tài khoản là bạn nên bạn không thấy gì khác, đây là nền để sau này thêm người dùng mà không ai vượt quyền.

## en
### Security
- **Every route now declares who may use it.** Javis keeps a table that marks each route as owner only, for members, or public. A route that is not declared is owner only by default.
- **One place answers "may this account do this".** The owner always may. A caller who is not signed in reaches only public routes. Javis still has one account today, yours, so nothing looks different; this is the base for adding more users later without anyone getting past their permissions.
