---
bump: patch
title: A folder download shows a real percentage while it zips
---

## vi

### Cải thiện
- **Tải cả thư mục: có thanh phần trăm thật trong lúc nén.** Dòng báo "Đang nén..." ở cuối màn hình giờ có thêm thanh tiến độ và số phần trăm ngay bên dưới. Con số này là số thật: Javis đếm dung lượng đã nén xong rồi so với tổng dung lượng thư mục, nên một file rất lớn thanh vẫn nhích đều chứ không đứng yên. Khi nén xong, dòng báo tự tắt và file bắt đầu tải về như trước.

## en

### Improved
- **Downloading a folder: a real percentage bar while it zips.** The "Zipping..." line at the bottom of the screen now has a progress bar and a percentage under it. The number is real: Javis counts how much has been zipped against the folder's total size, so the bar keeps moving inside one very large file too. When the zipping is done the line goes away and the download starts as before.
