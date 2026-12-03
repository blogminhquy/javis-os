---
bump: minor
title: Wiki questions search an index instead of reading whole pages
---
## vi
### Cải thiện
- **Hỏi Wiki tốn ít token hơn hẳn.** Javis tìm trong `wiki/` và `sources/` bằng công cụ mới `javis_wiki` rồi chỉ đọc đúng đoạn hay đúng mục cần, thay vì đọc cả mục lục rồi nguyên từng trang. Gõ không dấu vẫn tìm ra.
- **Biết rõ phần bị cắt.** Kết quả dài quá trần thì luôn giữ đoạn khớp nhất và nêu tên phần bị bỏ, kèm cách lấy đủ.
- **Bản đồ wiki gọn.** Hỏi "bản đồ wiki" là thấy số trang, trang được nối nhiều nhất, trang mồ côi và link gãy trong khoảng 1.500 ký tự. Tắt bằng `JAVIS_WIKI_RECALL=0`.

## en
### Improved
- **Wiki questions cost far fewer tokens.** Javis searches `wiki/` and `sources/` with the new `javis_wiki` tool and reads only the passage or section it needs, instead of the whole index and then every page in full. Typing without accents still finds matches.
- **It knows what was cut.** An answer over the ceiling always keeps the best match and names what was left out, with how to fetch it all.
- **A compact wiki map.** Ask for the "wiki map" to see page counts, the most linked pages, orphan pages and broken links in about 1,500 characters. Turn it off with `JAVIS_WIKI_RECALL=0`.
