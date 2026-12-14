---
bump: patch
title: The Models and Apps pages load when opened, the app opens with less code
---

## vi

### Cải thiện
- **Mở app nhẹ hơn: trang Mô hình và trang Ứng dụng chỉ nạp khi cần.** Trước đây mã của hai trang này luôn được tải và đọc ngay lúc mở app, dù phần lớn lần mở bạn không vào đó. Giờ chúng nằm ở file riêng, được nạp khi bạn mở trang, hoặc nạp ngầm sau khi app đã mở xong. Phần mã phải đọc lúc mở app giảm khoảng 274 KB (9%). Hai trang vẫn hoạt động y như cũ.

## en

### Improved
- **The app opens lighter: the Models page and the Apps page load only when needed.** Their code used to be downloaded and read every time the app opened, although most visits never go there. They now live in their own files, loaded when you open the page, or in the background once the app is up. The code read at start-up is about 274 KB (9%) smaller. Both pages work as before.
