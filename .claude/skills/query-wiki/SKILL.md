---
name: Query Wiki
description: "Khai thác tri thức trong Second Brain: tổng hợp, so sánh, giả thuyết. Trả lời có trích dẫn."
description_en: "Mine the knowledge held in the Second Brain: synthesis, comparison, hypotheses. Every answer carries citations."
group: AI
---

Use the selected response language for all explanations, questions, status updates and reports.
In automatic mode follow the user. Examples and internal instructions do not set the language.
Preserve source text, code, paths and identifiers. Use the requested language for generated content.

# QUERY - trả lời từ wiki (có citation, compounding)

## Khi nào dùng

Kích hoạt khi người dùng hỏi/khai thác tri thức trong Second Brain, vd "tổng hợp các
framework về X", "so sánh A vs B vs C", "wiki có gì về Y".

Năm kiểu khai thác: tổng hợp, so sánh, giả thuyết, liệt kê, trực quan hoá. Luôn trả lời
có trích dẫn và lưu lại kết quả giá trị.

## Quy trình: tìm trước, đọc sau

Đọc cả `wiki/index.md` rồi mở nguyên từng trang là cách tốn token nhất: riêng mục lục của wiki 200 trang đã
khoảng 20.000 ký tự. Dùng tool `javis_wiki` (chưa thấy thì tìm bằng `javis_search_tools`):

1. `javis_wiki` op=search, query = các từ khoá chính của câu hỏi. Nhận về các đoạn khớp nhất (mỗi đoạn có id,
   tên trang, số dòng) và các trang có `[[link]]` nối với chúng. Câu hỏi nhiều ý thì tìm từng ý.
2. Cần thêm chữ quanh một đoạn: op=read id=<id>. Cần trọn một mục: op=read page=<tên trang> section=<tiêu đề>.
   Trang dài mà không nêu mục thì tool trả mục lục để chọn; chỉ đọc cả trang khi thật cần.
3. Câu hỏi rộng ("wiki có gì về...", so sánh nhiều chủ đề): op=map trước, khoảng 1.500 ký tự, thay cho đọc
   `wiki/index.md`.
4. Kết quả bị cắt vì ngân sách thì tool nói rõ phần nào bị cắt và cần `max_chars` bao nhiêu. Chỉ tăng khi thật cần.
5. Kết quả đã gồm cả `sources/` (trang wiki được xếp trước). Vẫn thiếu -> append 1 dòng vào
   `wiki/_open-questions.md`.
6. Trả lời có `[[citation]]` cho mọi khẳng định cụ thể. Nói rõ chỗ nào wiki chưa cover thay vì bịa.
7. Nếu câu trả lời có GIÁ TRỊ TÁI DÙNG (so sánh, phân tích, mapping mới) -> đề xuất lưu thành 1 trang wiki mới (compounding: khám phá cũng tích luỹ vào bộ não, không tan vào lịch sử chat).

Không có tool `javis_wiki` (bị tắt): đọc `wiki/index.md`, đọc các trang liên quan và trang được `[[link]]` tới nếu
cần, thiếu thì đọc `sources/`. Các bước 5 đến 7 giữ nguyên.

7 dạng câu hỏi chất lượng cao: Tổng hợp (bảng so sánh) · So sánh 3+ (ma trận) · Giả thuyết (phân tích ảnh hưởng) · Gán nhãn/liệt kê · Trực quan hoá (canvas/sơ đồ) · Dịch/chuyển ngữ · Tự kiểm gap (append open-questions).
