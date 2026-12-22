---
bump: patch
title: Tidier access levels, outside images and sign-in limits
---
## vi
### Bảo mật
- **Trên Claude Code, Grok Build và Antigravity, việc ở mức Chỉ đọc và Tự làm giữ đúng phạm vi.** Chúng làm việc với file trong các bộ não của Javis, thư mục làm việc của việc đó và file bạn gửi trong chat; việc được giao lệnh máy, hay việc của Grok Build và Antigravity trong thư mục riêng, thì như cũ. Cần file ở chỗ khác thì chép vào bộ não, hoặc đặt việc ở mức Toàn quyền. Mức Toàn quyền giữ nguyên.
- **Ảnh từ trang ngoài mà Javis chưa biết hiện thành nút bấm để tải.** Bấm một lần, ảnh của trang đó tự hiện trên máy này. Ảnh trong bộ não và từ các dịch vụ lớn vẫn hiện ngay.
- **Khi có nhiều nơi cùng thử sai mật khẩu, Javis tạm chỉ nhận đăng nhập từ mạng mà chủ máy từng đăng nhập** và báo cho bạn một lần. Ai đang đăng nhập sẵn thì không bị ảnh hưởng.
- **Các lệnh GitHub xếp việc, soát, chạy lại CI chỉ nhận từ khung chat của chính bạn.** Việc nền vẫn xem được trạng thái.
- **Chữ trong email, trang web, tin khách được coi là dữ liệu để đọc.** Trong đó có câu bảo Javis làm gì thì Javis báo lại cho bạn thay vì làm theo.

## en
### Security
- **On Claude Code, Grok Build and Antigravity, Read-only and Auto jobs keep to their scope.** They work on files in Javis's brains, in the folder the job works in and on files you sent in a chat; jobs that were given a shell, and Grok Build or Antigravity jobs in a folder of their own, are as before. For a file elsewhere, copy it into a brain or set the job to Full access. Full access is unchanged.
- **An image from an outside site Javis does not know shows as a button to load it.** Tap once, and images from that site show by themselves on this device. Images in the brain and from the big services still show at once.
- **When many places keep typing wrong passwords, Javis for a while only takes sign-ins from a network the owner has signed in from before**, and tells you once. Anyone already signed in is not affected.
- **The GitHub commands that queue work, review or rerun CI work only from your own chat.** Background jobs can still read the state.
- **Words in emails, web pages and customer messages are treated as data to read.** When they tell Javis to do something, Javis tells you instead of doing it.
