---
bump: minor
title: OpenAI API key runs tools with reasoning through the Responses API
---
## vi
### Sửa lỗi
- **OpenAI không còn báo lỗi 400 khi vừa suy nghĩ vừa dùng công cụ.** Các model mới như gpt-6.2-astra từ chối gửi kèm mức suy nghĩ và công cụ qua Chat Completions, nên mọi lượt có công cụ đều hỏng. Javis nay tự chuyển những lượt đó sang Responses API, giữ nguyên mức suy nghĩ, công cụ nhiều bước và chữ hiện từng mẩu.

### Cải thiện
- **Javis tự chọn endpoint OpenAI theo từng model trước khi gửi.** Lượt thường vẫn đi Chat Completions như cũ; model chỉ có trên Responses (dòng pro, codex) đi thẳng sang đó; model nào bị Chat Completions từ chối thì được nhớ lại cho các lượt sau. Có thể ép bằng `model.openai_endpoint` (`auto`, `chat`, `responses`). Chỉ tắt suy nghĩ (`reasoning_effort: none`) để chữa cháy khi bật `model.openai_effort_none_fallback`.

## en
### Fixed
- **OpenAI no longer fails with a 400 when it thinks and uses tools together.** Newer models such as gpt-6.2-astra refuse a reasoning effort with function tools on Chat Completions, so every turn with tools broke. Javis now sends those turns to the Responses API, keeping the thinking level, multi-step tool calls and streamed text.

### Improved
- **Javis picks the OpenAI endpoint per model before sending.** Plain turns stay on Chat Completions; models that only exist on Responses (pro, codex) go straight there; a model Chat Completions refuses is remembered for later turns. Force it with `model.openai_endpoint` (`auto`, `chat`, `responses`). Thinking is switched off (`reasoning_effort: none`) as a fallback only when `model.openai_effort_none_fallback` is on.
