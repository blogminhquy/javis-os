---
bump: patch
title: Fix a batch of reported bugs in bots, backups, stores and updates
---
## vi
### Sửa lỗi
- **Bot khách không còn gửi câu báo nội bộ của Javis.** Câu kiểu "đang lặp một bước" hay "hết lượt gọi công cụ" giờ làm lượt đó thất bại: khách không nhận gì, người trực được báo như mọi lượt lỗi (#2481).
- **Bot khách không mở đầu bằng lời kể việc tra cứu**, kiểu "có đủ thông tin rồi nên trả lời luôn:" (#2490).
- **Bot Toàn quyền chạy gói ChatGPT nhận luật mới ngay lượt sau.** Trước đây luật thêm sau tin đầu không tới được cuộc trò chuyện đang mở (#2468).
- **File cài đặt kênh bot không bị đổi tên thành `.hong` khi máy chỉ tạm thời không đọc được.** Chỉ file hỏng thật mới bị cất riêng, và không bao giờ ghi đè bản cất trước. Danh sách kết nối MCP không còn bị ghi rỗng đè lên file thật (#2505, #2512).
- **Javis không còn giữ hàng trăm kết nối tới kho hội thoại.** Mỗi luồng đóng kết nối khi xong, tối đa 16 kết nối đọc, và trên macOS Javis tự nâng giới hạn số file được mở (#2512).
- **Sao lưu brain không còn kẹt vì một file chữ quá lớn.** File chữ trên 50 MB được bỏ qua và trang đồng bộ nêu tên (đổi trần bằng `JAVIS_SYNC_TEXT_MAX_MB`, tối đa 95 MB). Bản sao lưu đang kẹt vì GitHub từ chối file trên 100 MB sẽ tự gỡ (#2513).
- **Bot Zalo gửi đủ một câu trả lời nhiều tin theo mẫu đã duyệt**, tới 8 tin (#2291).
- **Báo cáo gửi qua Telegram có định dạng như trong chat và đủ nội dung**, chia tối đa 8 tin thay vì cắt ở 3.900 ký tự. Bảng thành từng dòng, link nội bộ thành chữ (#2470).
- **Trợ lý không còn bị đánh dấu "mất" khi file vẫn còn.** Javis Core luôn có mặt, trợ lý thừa kế từ brain chính và tên file có dấu trên macOS được nhận đúng (#2500).
- **Trên điện thoại, vuốt Back trong trang Chatbot quay về danh sách** thay vì thoát app (#2445).
- **Theo dõi việc nền bỏ qua tiến trình fsmonitor của git**, và câu báo theo ngôn ngữ màn hình (#2446).
- **Bộ lọc trả lời trong nhóm biết tin đến từ nhóm nào** (#2287).
- **Bản Docker cập nhật không thành thì trang Cập nhật nói rõ.** Nêu hai số bản và các lệnh cần chạy, thay vì chờ 10 phút rồi chỉ tới update.log (#2514).

## en
### Fixed
- **Customer bots no longer send Javis's internal notices.** Notices such as "stuck repeating a step" or "out of tool rounds" now fail the turn: the customer gets nothing and the person on duty is alerted like any failed turn (#2481).
- **Customer bots no longer open with narration of their own lookup**, such as "I have enough information, so here is the reply:" (#2490).
- **Full-access bots on the ChatGPT plan get new rules on the next turn.** Rules added after the first message used to miss an open conversation (#2468).
- **Bot channel settings are no longer renamed to `.hong` when a file is only briefly unreadable.** Only a truly broken file is set aside, and an earlier copy is never overwritten. The MCP connection list is no longer saved empty over the real file (#2505, #2512).
- **Javis no longer holds hundreds of connections to the conversation store.** Each thread closes its connection when it ends, readers are capped at 16, and on macOS Javis raises the open-file limit itself (#2512).
- **The brain backup no longer gets stuck on one huge text file.** Text files over 50 MB are skipped and named on the sync page (change the cap with `JAVIS_SYNC_TEXT_MAX_MB`, at most 95 MB). A backup already stuck because GitHub refused a file over 100 MB clears itself (#2513).
- **Zalo bots send an approved multi-message reply in full**, up to 8 messages (#2291).
- **Reports sent over Telegram are formatted like chat replies and arrive in full**, split into up to 8 messages instead of cut at 3,900 characters. Tables become rows and local links become their labels (#2470).
- **Assistants are no longer marked missing while their file is still there.** Javis Core always shows, and inherited assistants and accented file names on macOS are recognised (#2500).
- **On phones, system Back on the Chatbot page returns to the list** instead of leaving the app (#2445).
- **The background-job watcher skips git's fsmonitor process**, and its notices follow the screen language (#2446).
- **The group reply filter knows which group a message came from** (#2287).
- **A Docker update that did not take is reported on the Updates page.** It names both versions and the commands to run, instead of waiting 10 minutes and pointing to update.log (#2514).
