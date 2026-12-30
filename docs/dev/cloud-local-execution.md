# Chạy mã từ chat GitHub

## Chọn nơi chạy

Mở chat mới, chọn dự án GitHub và model. Nút cạnh tên dự án ghi đúng nơi chat sẽ chạy: **Trên máy** hoặc **Trên cloud**. Bấm vào để đổi. Javis nhớ lựa chọn gần nhất cho từng loại kết nối trong trình duyệt này. Dòng dưới ô nhập chỉ hiện khi có lỗi hoặc có việc chủ cần làm: lượt đang chạy, đang dừng hay đã xong thì khung chat đã cho thấy, nên không ghi lại ở đó. Khi chat đã chạy trên cloud, cuối thanh dự án có một biểu tượng mở đúng phiên của chat ở trang Claude. Với Codex, biểu tượng mở đường dẫn web của phiên nếu CLI cung cấp. Nếu CLI chỉ trả mã phiên, Javis dùng liên kết `codex://threads/<id>` của ứng dụng Codex. Cần cài ứng dụng và đăng nhập cùng tài khoản. Có thể chép mã phiên trong bảng **Trên cloud**. Nhánh, CI, PR và liên kết xem thay đổi nằm trong bảng mở từ nút **Trên cloud**.

| Kết nối | Trên cloud nghĩa là gì |
| --- | --- |
| Codex qua ChatGPT, `openai-oauth` | Bấm gửi là chạy. Javis gọi `codex exec --cloud`, câu trả lời hiện ngay trong chat, gửi tiếp vào cùng phiên. |
| Claude Code đăng nhập Claude.ai, `anthropic-cli` | Bấm gửi là chạy, không cần nối gì. Javis mở phiên bằng gói Claude đã đăng nhập trên máy cài Javis. Mỗi chat một phiên, câu trả lời hiện ngay trong chat, gửi tiếp vào cùng phiên. |
| Các kết nối còn lại | Chỉ chạy trên máy đang cài Javis. Model vẫn có thể gọi API từ xa. |

Sau khi gửi tin đầu, nơi chạy được khóa và nút hiện ổ khóa. Muốn đổi thì mở chat mới từ chính nút đó. Khi dự án có nhiều kho, lựa chọn cụ thể của người dùng chỉ mở kho đã chọn. Thư mục máy và brain không đi theo.

Tệp người dùng đính kèm được đọc từ vùng tạm của chủ máy. Codex và Claude trên cloud nhận nội dung văn bản UTF-8. Cả hai còn nhận ảnh PNG, JPEG và WebP ở lượt đầu lẫn lượt tiếp, Codex qua `--image`, Claude qua tác vụ (mục dưới). Mỗi lượt tối đa 8 tệp, tổng 10 MiB và 32.000 ký tự tính cả lời nhắn và nhãn tệp. Riêng Claude nhận tối đa 3.000.000 byte ảnh mỗi tin (`cloud_uploads.CLAUDE_IMAGES`), vì API của claude.ai từ chối yêu cầu quá 4 MiB và base64 làm ảnh nặng thêm một phần ba.

Chat lưu tin có tệp với cùng khối `[File đính kèm để ĐỌC (đường dẫn): …]` mà chat trên máy dùng (`cloud_uploads.listed`), nên mở lại trang vẫn thấy ảnh và tệp. Khối này không gửi đi: Codex và Claude chỉ nhận lời nhắn, và lúc nối lại sau khi Javis khởi động, `cloud_uploads.typed` bỏ khối ra để tìm đúng tin trong nhật ký phiên.

Trình duyệt thu nhỏ ảnh trước khi tải lên khung chat (`JavisUpload.shrink`, phần vẽ nằm ở `picture-shrink.js`, chỉ nạp khi có ảnh đầu tiên): WebP, cạnh dài tối đa 1920, chỉ dùng bản nhỏ khi nó nhẹ hơn. Safari không ghi được WebP nên ảnh chụp thành JPEG. GIF, WebP và SVG giữ nguyên. Tin gửi Claude trên cloud mà các ảnh cộng lại vẫn quá mức trên thì `JavisUpload.fit` tải thêm bản nhỏ hơn cho ảnh nặng. Ảnh không được quét nội dung. Bộ lọc chặn các mẫu khóa bí mật thường gặp nhưng có thể sót, nên đọc lại tin trước khi gửi.

### Codex chạy thế nào

- Không có bước kiểm tra trước. Javis chỉ xem CLI, tài khoản và gói đăng nhập rồi gửi. Bước kiểm tra cũ mất tới 110 giây, hết hạn sau 30 phút và hỏng khi nhánh có commit mới.
- CLI 0.179.0 lấy dự án từ `origin` của thư mục đang đứng và không có tùy chọn chọn nhánh. Javis tạo thư mục Git trống chỉ có `origin`, rồi ghi tên dự án, nhánh và commit vào đầu tin thứ nhất (`cloud_codex.opening`). Codex tự chuyển nhánh trong bản mã của nó.
- Nếu Codex không mở được dự án hoặc nhánh, nó trả lời bằng mã cố định `JAVIS_NO_PROJECT` hoặc `JAVIS_NO_BRANCH`. Javis đổi thành câu dễ hiểu kèm nút sửa và trả lại quyền chọn nơi chạy. Đây là câu trả lời của model, không phải kiểm chứng của hãng.
- Khi có sửa mã, Codex đẩy lên nhánh mới và ghi `JAVIS_BRANCH: <tên nhánh>` ở dòng cuối. Javis đối chiếu nhánh đó trên GitHub rồi hiện liên kết thay đổi và CI. Nhánh gốc không bị đẩy đè.
- Chat chỉ được mở khóa khi chắc chắn Codex không làm gì: chưa có phiên nào, hãng báo lượt kết thúc trước khi làm, hoặc Codex từ chối vì không mở được dự án. CLI chết hay rớt mạng giữa chừng không chứng minh điều đó, nên chat giữ nguyên phiên và gửi tiếp vào đúng phiên đó. Nhờ vậy một yêu cầu không chạy hai lần. Nếu chưa chắc phiên đã nhận tin đầu, Javis nhắc lại tên dự án và nhánh. Javis không tự gửi lại yêu cầu.
- Rớt kết nối hoặc Javis khởi động lại giữa lượt thì việc trên cloud vẫn chạy, nhưng `codex exec` không nối lại được vào lượt đang chạy và không có lệnh đọc câu trả lời cũ. Nếu Codex đã xác nhận nhận tin, Javis chờ rồi hỏi lại đúng phiên đó bằng câu cố định `cloud_codex.RECOVER`: việc xong rồi thì chép lại câu trả lời, chưa xong thì không làm tiếp mà chỉ nói đã làm tới đâu, vì có thể chủ đã dừng lượt đó trên trang Codex lúc Javis mất kết nối. Trong lúc Codex còn bận, CLI từ chối câu hỏi và không tốn hạn mức. Câu hỏi được nhận thì là một lượt ngắn, tối đa 3 lần (`cloud_process.ASKS`). Lúc khởi động, `cloud_runner.resume` làm việc này cho các lượt dở trong 24 giờ gần nhất. Lượt bị dừng, ở Javis hay ngay trên trang Codex, thì không hỏi: CLI kết thúc với mã 1 mà không báo lỗi, nên không phải rớt kết nối.
- Lúc chờ, khung chat vẽ các bước như mọi lượt khác: lệnh, tệp, từ khóa tìm kiếm và câu Codex tự kể. Không chuyển đầu ra của lệnh, phần suy luận, và mọi dòng đều qua bộ lọc khóa bí mật. Trang vừa mở lại lấy các bước đã lỡ từ `cloud_events`. Lượt dài xong thì báo chuông và điện thoại như chat thường (`main._cloud_turn_over`).
- Nút Dừng dừng được cả lúc đang kiểm tra hoặc đợi tới lượt. Khi CLI đã chạy, Javis gửi tín hiệu ngắt để dừng lượt trên cloud (Linux và macOS). Tin gửi trong lúc chờ CLI xác nhận được giữ lại rồi chạy ngay sau. CLI báo lỗi, hoặc quá 90 giây không xác nhận, thì Javis nói là chưa chắc đã dừng. Một lượt được chờ tối đa 6 giờ, tối đa 6 lượt cloud cùng lúc.

### Claude Code chạy thế nào

CLI không cho script mở phiên cloud: `claude --cloud` báo `requires an interactive terminal` và không dùng chung với `--print`. Javis không giả terminal để lách. Nhưng Claude Code có sẵn công cụ `RemoteTrigger` để tạo và chạy tác vụ trên claude.ai, và lệnh chính thức `claude mcp serve` đưa công cụ đó cho chương trình khác gọi. Javis dùng đường này (`cloud_tasks.py`): không có model nào chạy trên máy cài Javis, không cần khóa API, chỉ dùng đăng nhập gói Claude.

- **Tin đầu**: mỗi dự án và mỗi tài khoản có một tác vụ tên `Javis · <dự án> · …`, không có lịch chạy. Javis ghi tin, nhánh, model và lời dặn (`cloud_tasks.RULES`) vào tác vụ rồi cho chạy một lần, hãng mở phiên mới và trả ID phiên. Hai chat gửi cùng lúc thì lần lượt từng chat ghi và chạy. Ghi tin không được thì không chạy. Mất phản hồi ở bước chạy thì Javis báo chưa rõ và không chạy lại, vì phiên có thể đã mở.
- **Môi trường**: lấy theo thứ tự tác vụ sẵn có của dự án, `remote.defaultEnvironmentId` trong cài đặt của Claude Code, môi trường trùng tên dự án, `Default`, rồi môi trường đầu tiên. Muốn đổi thì đổi trong tác vụ trên claude.ai, Javis giữ theo. Tài khoản chưa có môi trường nào thì báo `claudeSetup`.
- **Tin sau** đi vào đúng phiên đó bằng `claude -p --cloud <ID phiên>`. Lệnh này chỉ xếp tin vào phiên, không trả câu trả lời.
- **Ảnh**: tin đầu ghi ảnh thẳng vào tác vụ của dự án. Lệnh gửi tin sau không nhận ảnh, nên tin sau có ảnh đi qua một tác vụ thứ hai gắn với đúng phiên đó (`persist_session`, `persistent_session_id`, claude.ai chỉ nhận lúc tạo). Mỗi chat có ảnh ở tin sau thêm một tác vụ như vậy trên claude.ai. Chạy xong, Javis ghi lại tác vụ không kèm ảnh, vì mỗi lần liệt kê claude.ai trả về cả nội dung đang giữ.
- **Việc đang làm** đọc từ nhật ký phiên (`get_run_log`): 3 giây một lần trong 2 phút đầu, rồi 6 giây, rồi 15 giây. Chat chỉ hiện tên công cụ, lệnh hoặc đường dẫn, và câu Claude tự kể.
- **Câu trả lời**: nhật ký cắt chữ dài và bỏ xuống dòng, nên khi lượt xong Javis đọc bản đầy đủ bằng `claude -p --teleport <ID phiên>` kèm lệnh `/cost` không cần model, rồi xóa bản hội thoại CLI vừa lưu. Đọc không được thì dùng câu trong nhật ký, kèm liên kết nếu câu bị cắt.
- **Nút Dừng** gửi vào phiên câu cố định `cloud_tasks.STOP`. Claude tự kết thúc lệnh đang chạy rồi dừng. Quá 5 phút không thấy gì thì báo chưa chắc đã dừng. Phiên vẫn còn, gửi tiếp được.
- Câu trả lời của một tin là kết quả đầu tiên sau dòng mang đúng chữ của tin đó. Câu trả lời từ việc chạy nền, hoặc cho tin chủ tự gõ trên trang Claude, chỉ xem được ở trang Claude. Tin gửi thêm giữa lượt xem mục **Gửi thêm lúc đang chạy**.
- claude.ai tự cho phiên theo dõi PR mà phiên vừa mở, rồi đánh thức Claude mỗi khi PR có bình luận hoặc CI đổi. Khung chat không thấy các lượt đó, nên lời dặn bảo Claude hủy theo dõi trước khi trả lời. Muốn Claude chờ CI thì nói ngay trong tin.
- Javis khởi động lại thì đọc tiếp nhật ký của các lượt dở trong 24 giờ. Quá 10 phút không có dòng nào từ phiên mới, hoặc 30 phút giữa chừng mà phiên không còn chạy, thì Javis nói rõ và để lại liên kết.
- Lỗi thường gặp có nút sửa ngay dưới ô nhập: `claudeRepo` (Claude chưa được mở dự án trên GitHub, nút dẫn tới trang cấp quyền do hãng trả về), `noBranch`, `claudeTool` (Claude Code cũ hoặc đăng nhập không dùng được cloud), `claudeLimit` (hãng giới hạn số lần chạy mỗi giờ, khoảng 30 lần một tác vụ). Phiên không mở được nhánh thì chat được mở khóa để chọn lại.
- **Hook của dự án chặn tin**: Claude Code kết thúc lượt như thành công, với câu `UserPromptSubmit operation blocked by hook: …` hoặc `Operation stopped by hook: …`, và Claude chưa đọc tin. `cloud_tasks.ending` nhận ra câu này khi trong lượt Claude chưa nói gì, báo `hookBlocked` kèm lý do hook đưa ra. Tên hook, lệnh hook và lời nhắn gốc bị bỏ. Phiên vẫn còn nên chat vẫn khóa: sửa hook rồi gửi tiếp, hoặc mở chat mới ở nhánh khác.
- Tác vụ hiện ở [claude.ai/code/routines](https://claude.ai/code/routines) và giữ nội dung tin gần nhất. API không có lệnh xóa, chủ xóa ở trang đó, lần gửi sau Javis tạo lại.

#### Dự án từng nối bằng tay (trước 28/12/2026)

Trước đây chủ có thể nối từng dự án bằng tệp hook, tác vụ có trigger API và môi trường riêng, rồi phiên tự báo về Javis. Nối hỏng ở khâu nào thì Claude vẫn làm mà chat không nhận được gì. Cách đó đã bỏ, mọi dự án chạy như trên.

- Lần khởi động đầu sau khi cập nhật, `cloud_store.retire_links` xóa bảng `cloud_links` cùng các mã, và đọc lại từ nhật ký phiên những câu trả lời trong 7 ngày chưa về được chat (`noReport`, `silent`), nếu chat chưa có tin mới hơn. Lượt đang chạy dở cũng được đọc tiếp như vậy, bắt đầu sau câu trả lời cuối cùng chat đã có (`cloud_tasks._since`), để không lấy nhầm câu trả lời cũ của một tin trùng chữ. Lệnh Dừng mà phiên chưa nghe thì được gửi vào phiên.
- Chat cũ gửi tiếp vào đúng phiên cũ. Tin đầu tiên sau khi cập nhật kèm lời dặn làm xong hết mới trả lời, và mang theo những gì phiên đã báo thêm trong lúc chờ (`cloud_tasks._missed`). Chat mới dùng tác vụ mới và tránh môi trường của tác vụ nối tay nếu còn môi trường mặc định (`cloud_tasks.environment`). Tác vụ cũ chỉ còn để biết phiên cũ có đang chạy không (`old/` trong `cloud_tasks`).
- Hook còn trong dự án vẫn gọi `POST /hooks/claude/event`. Javis trả lời ngay và không lưu gì, vì không có trả lời đúng thì hook thử lại khoảng 10 phút và giữ lượt chưa kết thúc. Phiên cũ mà không gọi được Javis thì câu trả lời vẫn có thể về chậm chừng đó. Muốn gọn thì xóa các hook có đường dẫn này trong `.claude/settings.json`, và xóa tác vụ, môi trường cũ trên claude.ai.

Chat đã kết nối bằng bước thiết lập cũ (0.782.0 đến 0.786.x) và đã khóa vẫn gửi tiếp được qua `cloud_setup.py`. Chat mới không tạo thêm bản ghi loại này.

Với nhiều repo, từ nút nơi chạy trong chat mới chọn **Làm nhiều dự án trên máy**. Chat riêng của trợ lý và các kênh khác giữ luồng cũ.

### Mức suy nghĩ trên cloud

Mỗi lượt trên cloud chạy theo mức đang hiện ở nút **Effort** của chat, tính bằng `main._session_reasoning` như chat trên máy (`main._cloud_turn_effort`). Model và dự án vẫn khóa sau tin đầu, riêng mức suy nghĩ đổi được. Đổi lúc đang chạy thì áp dụng từ lượt kế tiếp. Trước 28/12/2026 cloud bỏ qua nút này và chạy ở mức mặc định của model, với phần lớn model mới là Medium.

| | Claude | Codex |
| --- | --- | --- |
| Tin đầu | `session_context.effort_level` trong tác vụ: `low`, `medium`, `high`, `xhigh`, `max`. claude.ai trả mã 400 thì Javis gửi lại không kèm mức, vì lúc đó chưa có gì chạy. | `codex exec --cloud --effort <mức>`. Mức lấy từ danh sách của chính model (`codex_models.muc_cho`). |
| Tin sau | Mức khác lần trước thì lệnh `/effort <mức>` vào phiên trước tin. Lệnh không cần model. Lệnh không vào được thì tin vẫn đi, và lần sau thử lại. | `codex exec resume --cloud --effort <mức>` ở mỗi lượt. |
| **Off** | Không gửi mức. Phiên đã có mức thì gửi `/effort auto`. | Mức mặc định của model, vì phiên giữ mức gần nhất. |

- Mức đã gửi cho Claude nằm trong sự kiện `effort`, ghi ngay khi lệnh vào phiên, và `cloud_tasks._effort_of` đọc lại. Không chắc lệnh đã tới thì ghi `null` để lần sau gửi lại. Đổi mức ngay trên trang Claude thì Javis không biết.
- `Watch` bỏ qua dòng `/effort` và câu đáp của nó trong nhật ký (`aside`), để không nhận nhầm là câu trả lời. Câu đáp có thể đến sau dòng của tin, khi máy của phiên thức dậy chậm.
- Không đọc được mức của chat thì phiên giữ nguyên mức đang có.
- Phiên mở qua environment do quản trị viên xác minh (`env_*`, `ccpool_*`) chưa nhận mức, chạy ở mức mặc định.
- Codex cần CLI 0.180.0 trở lên (`cloud_policy.codex_takes_effort` đọc từ help). Bản cũ chạy ở mức mặc định, và bảng **Trên cloud** nhắc cập nhật.
- Mức cao hơn dùng nhiều token hơn, nên tốn hạn mức nhanh hơn, giống chat trên máy.
- `effort_level` chưa có trong tài liệu của hãng. Căn cứ: [issue 67518](https://github.com/anthropics/claude-code/issues/67518). Tài liệu chính thức nói `/effort` dùng được trong [phiên cloud](https://code.claude.com/docs/en/claude-code-on-the-web#manage-context). Cả hai đường chưa thử với phiên thật, và cũng chưa biết mức có còn sau khi hãng dựng lại máy của một phiên nghỉ lâu hay không.

### Gửi thêm lúc đang chạy

Từ 28/12/2026, tin gửi khi lượt trên cloud chưa xong đi thẳng lên máy chủ qua `POST /github/session/{sid}/execution/more` và vào chat ngay, kèm dòng trạng thái như chat trên máy. Trang gửi lại cùng `client_id` khi rớt mạng, máy chủ nhận ra nên tin không vào hai lần. Tin chưa có trả lời của máy chủ được giữ trong tab, gửi lại tới khi có mạng, kể cả sau khi tải lại trang. Chữ chỉ quay về ô nhập khi máy chủ từ chối, vì mất trả lời không có nghĩa là tin chưa tới. Phần máy chủ là `cloud_extras.py`, một `Extras` cho mỗi chat từ lúc lượt bắt đầu tới khi không còn gì phải làm.

| | Claude | Codex |
| --- | --- | --- |
| Tin chữ | Vào thẳng phiên đang chạy, bằng lệnh `claude -p --cloud <ID phiên>` của mọi tin sau. Claude đọc ở bước kế tiếp, hoặc làm thành một lượt riêng ngay sau đó. | Chờ lượt này xong rồi chạy, vì Codex từ chối tin khi phiên còn bận. |
| Tin có ảnh | Chờ lượt này xong rồi chạy, vì lệnh trên không nhận ảnh. Các tin sau nó cũng chờ để giữ đúng thứ tự. | Như tin chữ. |
| Thu hồi | Không được khi tin đã vào phiên. Tin còn chờ thì được. | Được, tới khi lượt của tin bắt đầu. |
| **Gửi ngay** | Chỉ có ở tin còn chờ. | Ngắt lượt đang chạy rồi chạy tin đó, kèm lời dặn làm tiếp phần dở (`cloud_extras.CUT`). Cần Linux hoặc macOS. |

**Gửi ngay** chỉ ngắt khi tin của lượt đang chạy đã tới Claude hoặc Codex (`Extras.begun`). Ngắt sớm hơn thì tin đó mất mà không ai biết.

- **Tin chờ** nằm trong `steer_inbox`, hộp mà chat trên máy cũng dùng, tối đa 10 tin. Các tin chữ liền nhau gộp thành một lượt tới 32.000 ký tự, tin có tệp chạy riêng. Khi lượt của tin bắt đầu, tin chuyển xuống dưới câu trả lời trước nó (`sessions.move_to_end`).
- **Một câu trả lời hay hai**: sau kết quả của lượt có tin gửi thêm, Javis đọc nhật ký thêm 5 giây (`cloud_tasks.SETTLE`), hoặc tới 60 giây nếu tin chưa hiện trong nhật ký (`ARRIVE`). Claude bắt đầu làm tiếp thì đó là lượt kế tiếp của chat (`joined`), không thì câu trả lời đó tính cho cả các tin gửi thêm. Không có tin nào chưa đọc thì các lượt sau đó là của việc khác, như chủ gõ trên trang Claude hay CI đánh thức, và không vào chat.
- **Dừng** bỏ luôn các tin đang chờ, và tin ghi rõ là chưa làm. Tin gửi sau khi bấm Dừng vẫn chạy. Claude đang giữ tin gửi thêm thì lệnh Dừng cũng vào phiên để tin đó không tự chạy. Claude vừa viết xong câu trả lời thì câu đó được giữ, còn câu Claude đáp lệnh Dừng bị bỏ qua, để không thành câu trả lời của tin kế tiếp.
- **Lượt lỗi**: tin đang chờ không tự chạy, dòng dưới tin nhắc gửi lại. Riêng tin không vào được phiên Claude thì chuyển sang chờ và chạy sau lượt này.
- **Javis khởi động lại**: `cloud_extras.left` tìm lại các tin từ lịch sử chat và các sự kiện `steer` trong `cloud_events` (`held`: gửi trong lúc chạy, `sent`: đã đưa cho Claude, `kept`: chưa vào được, `own`: đã có lượt riêng, `next`: Claude đang tự làm tiếp, `dropped`: không làm). `record` không dọn loại sự kiện này. Tin chờ sau một lượt đã xong hoặc đã dừng thì chạy tiếp. Lượt trước không rõ kết quả thì tin không tự chạy, và `GET /sessions/{sid}/steer` trả về trong `dropped` để trang ghi là chưa làm.
- Gửi thêm không mở phiên mới và không chạy model nào trên máy cài Javis. Hạn mức tính như một tin bình thường trong cùng phiên.

## Cấu hình tùy chọn cho quản trị viên

Chạy trên cloud không cần cấu hình máy chủ. Đặt cờ của hãng bằng `0` để chặn. Đặt bằng `1` để chuyển sang kiểu quản trị: chỉ chạy với môi trường đã ghi trong `JAVIS_CLOUD_VERIFIED`. Phần còn lại của mục này chỉ áp dụng cho kiểu quản trị.

### Bật thử ở môi trường phát triển

Các cờ là biến môi trường của tiến trình Javis. Bộ chọn bật mặc định. Các cờ bật sẵn kết nối quản trị mặc định tắt và chỉ bật với giá trị `1`. Khởi động lại tiến trình phát triển sau khi thay đổi. Chỉ dùng một tiến trình Javis trên cùng cơ sở dữ liệu. Không chạy script thử trên máy production.

| Biến | Tác dụng |
| --- | --- |
| `JAVIS_CLOUD_PICKER` | Bỏ trống cấu hình để dùng bộ chọn mặc định. Đặt `0` để ẩn bộ chọn với chat mới. |
| `JAVIS_CLOUD_CODEX` | Cho phép kiểm tra và gửi bằng Codex chính thức. Có thể chọn binary bằng `JAVIS_CODEX_BIN`. |
| `JAVIS_CLOUD_CLAUDE` | Cho phép Claude Code chính thức. Có thể chọn binary bằng `JAVIS_CLAUDE_CLI`. |
| `JAVIS_CLOUD_CLAUDE_LOGIN` | Khi Local dùng setup-token, cho phép riêng Cloud dùng hồ sơ chính đăng nhập claude.ai. Cần xác minh đúng tài khoản. Không chuyển setup-token hoặc API key sang Cloud. |
| `JAVIS_CLOUD_VERIFIED` | Danh sách JSON do quản trị viên cấu hình sau khi xác minh quyền và môi trường. Không phải nơi lưu khóa. |
| `JAVIS_CLOUD_GATE_READ` | Bật đọc số lượng mã HTTP nếu đã cấu hình dịch vụ và nguồn log bên dưới. |

Không cần sửa Docker Compose để hiện bộ chọn. Khi cấu hình kết nối Cloud cho môi trường thử, có thể dùng thêm `docker-compose.cloud.yml` để truyền các cờ từ shell hoặc `.env`. Giữ các tệp cấu hình sẵn có và kiểm tra bằng `docker compose -f docker-compose.yml -f docker-compose.cloud.yml config -q`. Tạo lại dịch vụ khi rảnh sau khi xác minh cấu hình. Nếu đã cấu hình `JAVIS_CLOUD_PICKER=0` từ trước, Javis tiếp tục tôn trọng lựa chọn đó.

Cần quyền GitHub của Javis và quyền riêng của nhà cung cấp trên cùng repo. Dùng đăng nhập sẵn có của CLI, kiểm tra hồ sơ đang chọn trong Javis. Không dán token vào chat hoặc tệp cấu hình này. Javis kiểm tra lại kết nối, phiên bản CLI, dấu vân tay tài khoản, model, repo, ref và SHA. Thay đổi một trong các giá trị này cần kiểm tra lại. Không dùng tài khoản cá nhân không được phép, API tính tiền hoặc CLI khác làm dự phòng.

## Kiểm tra CLI và sandbox

Từ thư mục gốc, với Python đã cài dependency của server, chạy lệnh chỉ kiểm tra phiên bản, help, trạng thái đăng nhập và dấu vân tay hồ sơ. Không gửi prompt khi thiếu `--submit`.

```sh
python tools/cloud_smoke.py openai-oauth
python tools/cloud_smoke.py anthropic-cli
```

Dùng `--account` cho hồ sơ khác `main`. Giữ dấu vân tay trong cấu hình nội bộ. Chuẩn bị một repo GitHub dùng một lần đã được phép, không có workflow, không có bí mật, hai nhánh đã push. Mỗi nhánh có `JAVIS_SMOKE.txt` chứa một dấu hiệu khác nhau theo mẫu `JAVIS_SMOKE_A`, `JAVIS_SMOKE_B` và một `test_smoke.py` nhỏ đã đọc kỹ. Kiểm tra thủ công các hướng dẫn, hook, cấu hình mạng và setup của sandbox. Liên kết môi trường chính chủ tới đúng sandbox. Đặt các biến shell trong ví dụ theo repo đã cấp.

```sh
python tools/cloud_smoke.py "$PROVIDER" --repo "$REPO" --ref "$REF" --other-ref "$OTHER_REF"
```

Chỉ khi được phép dùng quota, chọn SHA in ra đầu tiên của nhánh cần thử và thực hiện **một lần** với đúng model và môi trường. Codex và Claude tự lưu trữ tạo phiên mới. Claude trên hạ tầng Anthropic cần mở sẵn một phiên thử riêng trong terminal tương tác. Mỗi phép thử gửi hai yêu cầu. Claude tự lưu trữ còn có một lời mở phiên cố định.

```sh
python tools/cloud_smoke.py "$PROVIDER" --repo "$REPO" --ref "$REF" --other-ref "$OTHER_REF" \
  --model "$MODEL" --env "$ENVIRONMENT" --submit "$APPROVED_SHA"
```

Với Claude Code 2.1.353, phân biệt hai kiểu môi trường trước khi gửi

- Khi dùng Anthropic (`env_…`), chọn môi trường bằng `/remote-env` trong đúng hồ sơ CLI. Kiểm tra `remote.defaultEnvironmentId` trong `settings.json`. Mở một phiên riêng bằng terminal tương tác trên đúng sandbox. Kiểm tra tài khoản, repo, nhánh, commit và model ở nhà cung cấp. Thêm `--claude-session "$SESSION_ID"` vào lệnh thử. Không dùng phiên có dữ liệu cá nhân hoặc thuộc hội thoại khác. Khi cấu hình Javis, thêm `"session_id": "session_…"` hoặc ID dạng `cse_…` của phiên dành riêng cho chat này vào bản ghi đã kiểm tra. Javis gửi vào ID do quản trị viên xác nhận và không tự xác định được nội dung checkout bên trong phiên. Mỗi phiên chỉ gắn được với một hội thoại trong cùng cơ sở dữ liệu. Muốn mở chat khác phải cấp phiên mới.
- Khi tự lưu trữ (`ccpool_…`), bỏ `--claude-session`. Javis mở phiên với `-p --environment` và `--ref`, kiểm tra ID pool, phiên và liên kết trước khi gửi tiếp. Xem [hướng dẫn kiểm thử của Claude Code](https://code.claude.com/docs/en/self-hosted-environments-testing).

Đối chiếu hai lượt trên giao diện nhà cung cấp, đúng marker, SHA, mã ngẫu nhiên, kết quả test, không có thay đổi ngoài ý muốn. Claude cần kiểm tra thủ công cả hai câu trả lời. Khi chưa rõ kết quả, mở phiên cũ để kiểm tra trước, không gửi lặp. Thử thu hồi quyền trong sandbox quản lý riêng, kiểm tra không có fallback và không ghi bản xác minh nếu kiểm tra thất bại.

Sau khi kiểm chứng, đặt `JAVIS_CLOUD_VERIFIED` thành mảng chứa từng bộ giá trị đã kiểm tra. Mẫu dưới đây chỉ minh họa cấu trúc và cố ý không hợp lệ để chạy.

```json
[{
  "provider": "openai-oauth",
  "account": "main",
  "principal": "<profile fingerprint>",
  "version": "<CLI version>",
  "repo": "<owner/repository>",
  "ref": "<branch>",
  "sha": "<40 hex digits>",
  "pinned_sha": "<same 40 hex digits for Codex>",
  "model": "<exact model id>",
  "env": "<provider environment id>"
}]
```

Ở kiểu quản trị, mỗi lượt Codex dùng một thư mục Git trống tạm thời, không origin hay mã nguồn. Codex exec chỉ chọn môi trường bằng `--env`. Chỉ khai báo `pinned_sha` sau khi xác minh môi trường đó buộc checkout đúng commit bất biến cho tác vụ. Nếu chưa bảo đảm điều này, giữ Codex Cloud tắt. Javis đối chiếu lại tài khoản, repo và SHA trước khi gửi lượt đầu sau thời gian chờ.

Cấu hình môi trường ở [Codex](https://chatgpt.com/codex/cloud/settings/general) hoặc [Claude Code](https://claude.ai/code). Đọc hướng dẫn repo, tệp runtime, manifest, lockfile, `.env.example` ở môi trường đó. Chỉ cấp biến cần thiết cho sandbox. Dùng database thử riêng nếu cần. Máy Javis chỉ đọc danh sách tên và object ID ở gốc repo. Nếu đã xác minh setup thành công, có thể thêm `setup_passed` bằng true, `recipe` là tên ngắn và `fingerprint` từ `cloud_results.environment(gh, pick)`. Cache chỉ lưu nhãn theo repo, tài khoản, môi trường, runtime và dấu vết đầu vào. Không cài dependency hoặc chạy lệnh setup của repo trên Local cho tác vụ Cloud.

## Kết quả, CI và log

- Khi có kết quả trên GitHub, mở khóa cấu hình để nhập nhánh kết quả và SHA đầy đủ. Chỉ dùng ref chính mình đã đối chiếu với phiên Cloud. Javis kiểm tra repo, nhánh, commit đi sau SHA gốc và thông tin PR. Kiểm tra GitHub chứng minh trạng thái ref, không chứng minh tác giả của thay đổi. Xem commit hoặc diff PR, chọn tạo PR nháp khi cần và đã xem workflow của repo. Mở PR có thể kích hoạt CI. Javis không tự merge hoặc gọi chuỗi commit/push Local.
- Nút **Merge PR** trên thẻ kết quả chỉ chạy khi chủ bấm (`cloud_results.merge`). Javis đọc lại PR và CI của đúng commit đang hiện, cần CI đạt, hoặc dự án không có CI sau 3 phút chờ như luồng trên máy. PR nháp được chuyển sang sẵn sàng rồi gộp theo cách repo cho phép. Commit đã đổi, CI chưa đạt, xung đột hoặc bị GitHub chặn thì báo lý do và không gộp. Sau khi merge, thay đổi mới của cùng chat là một PR mới.
- Watcher dùng chung tính trạng thái CI theo SHA, đọc tối đa bốn lượt đang chờ hoặc chưa có CI mỗi chu kỳ, trong 24 giờ đầu. Mở lại phiên hoặc kiểm tra lại để lấy trạng thái mới. Nếu nhánh đã di chuyển, xác nhận SHA mới trong lượt mới. Không tự đưa kết quả vào quy trình review chéo hoặc chạy tiếp của Local.
- Gate chỉ cho phép một nguồn JSONL cục bộ có đường dẫn tuyệt đối `JAVIS_CLOUD_LOG`, tên dịch vụ `JAVIS_CLOUD_SERVICE` gồm chữ, số, gạch dưới, gạch nối. Mỗi dòng cần `timestamp` là Unix giây và `status` là số nguyên HTTP. Dùng tệp thường do quản trị viên quản lý. Quyền một lần có hạn 60 giây theo chủ, brain, phiên, lượt, máy và nguồn. Đọc tối đa 32 KiB, 100 dòng cuối trong 5 phút. Chỉ tổng số theo mã HTTP vào bản nháp để chủ tự kiểm tra và gửi. Không chuyển log thô, không có shell, SSH hoặc callback tự động từ Cloud.

## Khôi phục và rollback

Schema SQLite bổ sung `cloud_bindings`, `cloud_runs`, `cloud_events`, `cloud_recipes`, `cloud_claims`, `cloud_tasks` khi mở SessionStore. `cloud_tasks` giữ ID tác vụ của từng dự án và của từng phiên có ảnh ở tin sau. `cloud_claims` giữ mã băm ID phiên Claude đã cấp kể cả khi xóa chat để chặn tái sử dụng. Không chuyển đổi hàng loạt các phiên cũ. Khi khởi động lại, lượt Codex và Claude đã được nhận thì lấy tiếp kết quả (hai mục ở trên), các lượt đang xử lý khác chuyển sang `unknown`. Với Cloud, kiểm tra trực tiếp ở nhà cung cấp. Không tự gửi lại khi thiếu ID, cần xác nhận hoặc kết quả chưa rõ. Nếu cần tiếp tục sau khi kiểm tra kết quả chưa rõ, mở phiên mới. Xóa lịch sử trên Javis không hủy tác vụ bên nhà cung cấp. Dữ liệu sự kiện giới hạn 256 mỗi lượt, dashboard đồng bộ tối đa 64 sự kiện gần nhất và tải tin cuối qua luồng lịch sử hiện có.

Để dừng mở phiên mới, tắt picker và các cờ adapter, Gate rồi khởi động lại sau khi đối chiếu lượt đang chạy. Giữ SQLite, thư mục hồ sơ và bản mã có hỗ trợ khóa để đọc lịch sử. Chat Local cũ và phiên Local đã khóa vẫn dùng được. Tắt cờ không hủy tác vụ ở nhà cung cấp. Nếu phải quay về bản mã trước tính năng, dùng bản sao lưu nhất quán trước thử nghiệm ở môi trường cô lập. Bản cũ không hiểu khóa Cloud.

## Nguồn đối chiếu và kiểm thử

- [Codex changelog](https://learn.chatgpt.com/docs/changelog) và [Codex PR 65586](https://github.com/openai/codex/pull/65586). Kiểm tra help của cả exec và exec resume. Bản 0.179.0 nhận `--env`. Bản cũ không hỗ trợ bị chặn. Từ 0.180.0 có `--effort` ([PR 68370](https://github.com/openai/codex/pull/68370)).
- [Claude Code on the web](https://code.claude.com/docs/en/claude-code-on-the-web) và [Cloud environments](https://code.claude.com/docs/en/cloud-environments). Khi tự mở phiên trên pool, Javis cần nhánh trên GitHub và dùng Git tạm với độ sâu 1 và filter tree:0, đối chiếu origin và SHA, không checkout. Nếu CLI cần tải thêm dữ liệu thì không coi adapter đã được xác minh.
- `python tests/run.py test_cloud_ github project_repos test_route_access --jobs 3 -v` chạy hợp đồng giả lập và tích hợp nội bộ. `python tests/run.py --js --jobs 3 -v` và `python tests/run.py --py --jobs 4 --timeout 1200 -v` chạy hồi quy. Phân biệt test fixture với lệnh smoke dùng quota ở trên.
