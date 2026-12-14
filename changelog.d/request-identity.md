---
bump: patch
title: Every request and chat turn now names the account behind it
---
## vi
### Cải thiện
- **Javis biết rõ ai đứng sau mỗi yêu cầu và mỗi lượt chat.** Mỗi phiên đăng nhập, mỗi token và mỗi lượt chat trên dashboard giờ mang tên tài khoản của nó. Hôm nay Javis vẫn chỉ có một tài khoản là bạn nên bạn không thấy gì khác, đây là nền để sau này thêm người dùng mà không lẫn quyền.
- **Không rõ là ai thì không được coi là chủ.** Chỗ nào chưa xác định được người gọi, Javis coi là chưa đăng nhập thay vì mặc định là bạn.

## en
### Improved
- **Javis knows who is behind every request and chat turn.** Each sign-in session, each token and each dashboard chat turn now carries the name of its account. Javis still has one account today, yours, so nothing looks different; this is the base for adding more users later without mixing up permissions.
- **An unknown caller is never treated as the owner.** Where Javis cannot tell who is calling, it treats the caller as not signed in instead of assuming it is you.
