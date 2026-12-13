---
bump: patch
title: The Settings pages load when opened, the app opens with less code
---

## vi

### Cải thiện

- **Mở app nhẹ hơn.** Mã của trang Cài đặt (các tab Chung, Giọng nói, Linh vật, Mức dùng, Cập nhật) trước đây được tải và đọc ngay lúc mở app dù phần lớn lượt mở không vào đó. Giờ phần này nằm ở file riêng, chỉ tải khi bạn mở Cài đặt, hoặc tải ngầm sau khi app đã lên xong. Mã phải đọc lúc mở app giảm 83 KB (từ 3182 xuống 3099 KB); file lớn nhất của giao diện nhẹ đi 11% sau nén.
- Trang Cài đặt và các tab của nó hiện và hoạt động như cũ. Lần đầu mở Cài đặt ngay sau khi app vừa lên, trên mạng chậm, có thể thấy dòng "Đang tải..." trong chốc lát.

## en

### Improved

- **The app opens with less code.** The code of the Settings page (the General, Voice, Mascot, Usage and Updates tabs) used to be downloaded and read every time the app opened, although most visits never go there. It now sits in its own file, loaded when you open Settings, or in the background once the app is up. The code read at start-up is 83 KB smaller (3182 KB down to 3099 KB); the largest file of the interface is 11% lighter after compression.
- The Settings page and its tabs look and work as before. Opening Settings right after the app starts, on a slow connection, may show "Loading..." for a moment.
