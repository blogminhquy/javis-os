---
bump: minor
title: Per-chat exceptions can name a group
---
## vi
### Thêm mới
- **Ngoại lệ theo cuộc chat chọn được cả nhóm.** Ô tìm có hai tab Người và Nhóm. Nhóm được cho mức quyền riêng như một người, và nâng mức một nhóm thì bot trả lời được trong nhóm đó (vẫn theo cách lên tiếng trong nhóm).
- **Nâng mức cho nhóm có câu hỏi riêng.** Form nói rõ mọi thành viên trong nhóm, kể cả người vào sau, đều dùng được mức đó. Nhóm không có ô Giây chờ.

### Sửa lỗi
- **Tắt bot trong một cuộc chat đã nâng mức giờ giữ được.** Trước đây bấm tắt ở Hộp thư báo lỗi vì ngoại lệ tự cho bot vào lại.
- **Nhóm Telegram lên siêu nhóm vẫn giữ quyết định của chủ.** Telegram đổi số hiệu nhóm khi nâng cấp. Trước đây nhóm đã tắt bot có thể bật lại, giờ trạng thái tắt và ngoại lệ của nhóm đi theo số hiệu mới.

## en
### Added
- **Per-chat exceptions can name a group.** The search has two tabs, Person and Group. A group gets its own level like a person does, and a raised group is answered (still following when the bot speaks in groups).
- **Raising a group asks its own question.** The form says every member, including people who join later, gets that level. Groups have no wait field.

### Fixed
- **Switching the bot off in a raised chat now holds.** The inbox switch used to fail because the exception let the bot back in.
- **A Telegram group upgraded to a supergroup keeps the owner's choices.** Telegram changes the group's id on upgrade. A group with the bot switched off could come back on; now the switch and the group's exception follow the new id.
