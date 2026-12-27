---
bump: minor
title: The OpenAI card moves to a new default model, and newer OpenAI models can think and use tools in one turn
---
## vi
### Cải thiện
- **Thẻ OpenAI (API) để mặc định nay chạy `gpt-6-luna`**, vì OpenAI tắt `gpt-4o-mini` vào ngày 14/1/2027. Ai đang chọn sẵn `gpt-4o-mini` thì Javis tự chuyển từ đúng ngày đó.

### Sửa lỗi
- **Model OpenAI đời mới dùng được tool khi bật mức suy nghĩ.** Trước đây GPT-6 trên thẻ OpenAI (API) báo lỗi 400 ở mọi tin cần tool.
- **Sửa câu đọc và gợi ý tin tiếp theo chạy được với model OpenAI biết suy nghĩ**, trước đây bị từ chối hoặc trả về câu cụt.

## en
### Improved
- **The OpenAI (API) card on "default" now runs `gpt-6-luna`**, because OpenAI shuts `gpt-4o-mini` down on January 14, 2027. If you picked `gpt-4o-mini` yourself, Javis switches on that day.

### Fixed
- **Newer OpenAI models can use tools with thinking on.** GPT-6 on the OpenAI (API) card used to answer error 400 to every message that needed a tool.
- **Dictation cleanup and next message suggestions work with OpenAI models that think.** They used to be refused or cut short.
