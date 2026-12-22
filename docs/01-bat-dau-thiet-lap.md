# Bắt đầu & thiết lập lần đầu

***Tiếng Việt** · [English](en/01-getting-started.md)*

Trang này hướng dẫn bạn từ lúc mở Javis lần đầu tiên cho tới khi Javis sẵn sàng trò chuyện: tạo tài khoản admin, chọn nhà cung cấp AI làm "bộ não", chọn model, và kiểm tra trạng thái hệ thống ở trang Cài đặt.

## Tính năng này là gì

Javis OS chạy trên máy cá nhân hoặc VPS. Bạn có thể kết nối AI ngay khi thiết lập hoặc chọn nhà cung cấp sau trong **Models**.

Trước khi dùng được, Javis cần 3 thứ:

1. Một tài khoản admin (để chặn người lạ, bắt buộc khi chạy công khai trên VPS).
2. Một nhà cung cấp AI đã đăng nhập hoặc đã dán API key.
3. Một model chính để trả lời hội thoại.

Bộ thiết lập gồm bốn bước. Sau khi tạo tài khoản, bạn có thể tải lại trang và tiếp tục bước còn dang dở.

## Mở ở đâu trong Javis

- Trên máy cá nhân, mở trình duyệt và vào `http://localhost:7777` (cổng mặc định là 7777).
- Trên VPS hoặc Docker, dùng địa chỉ mà nhà cung cấp cấp cho bạn, ví dụ `http://<ip-vps>:7777` hoặc link HTTPS dạng `https://<app>.<vps>.hstgr.cloud`.

Sau khi thiết lập xong, các mục liên quan nằm trên rail điều hướng bên trái. Rail gom thành 7 nhóm, **phải bấm mở nhóm mới thấy mục con**:

| Nhóm | Mục | Dùng để |
|---|---|---|
| Kết nối | **Models** | Đổi model chính, đăng nhập/ngắt các nhà cung cấp (xem [Models & engine](10-models-va-engine.md)) |
| Hệ thống | **Cài đặt** | Năm tab: Chung, Giọng nói, Linh vật, Mức dùng, Cập nhật |
| Làm việc | **Chia sẻ** | Mọi thứ đã chia cho người khác: link công khai, và thứ plugin chia cho team hay một người. Thu hồi ngay trên từng dòng |
| Hệ thống | **Tài khoản** | Đổi mật khẩu, đăng xuất, tắt đăng nhập (xem [Bảo mật & tài khoản](14-bao-mat-tai-khoan.md)) |

## Cách dùng (từng bước)

### Bước 1. Cá nhân hóa

Chọn ngôn ngữ giao diện, múi giờ, cách xưng hô và tên trợ lý. Chọn ngôn ngữ xong là cả màn cài đặt đổi ngay sang ngôn ngữ đó. Khi hoàn tất, Javis thêm cách xưng hô vào hồ sơ. Chọn **Bỏ qua** để giữ cài đặt hiện tại.

### Bước 2. Tài khoản

Trên máy chạy Javis, mở `http://localhost:7777` để xác nhận tự động. Nếu đã đặt `JAVIS_ADMIN_PASSWORD`, hãy đăng nhập bằng tài khoản có sẵn.

Từ bản này, lần cài đầu không cần mã kích hoạt: ai mở link Javis trước khi có tài khoản sẽ tạo được tài khoản chủ, nên hãy mở link và tạo tài khoản ngay sau khi cài (hoặc đặt sẵn `JAVIS_ADMIN_PASSWORD`). Lỡ người lạ tạo trước: điền `JAVIS_ADMIN_PASSWORD` và `JAVIS_RESET_2FA=1` trong cấu hình deploy (Hostinger: ô Environment) rồi Redeploy, Javis đặt lại tài khoản theo mật khẩu của bạn và đăng xuất mọi phiên. Khởi động lại thôi thì chưa đủ. Người đó đã có toàn quyền trên Javis, nên máy mới cài, chưa có dữ liệu gì thì chắc nhất là xoá cả dữ liệu (volume) rồi cài lại; máy đã có dữ liệu thì xem lại danh sách tài khoản, kết nối, plugin và việc hẹn giờ. Muốn bắt buộc mã như trước: đặt `JAVIS_REQUIRE_SETUP_CODE=1`. Khi đó Javis in mã vào nhật ký (Logs) ở dòng `JAVIS ACTIVATION CODE` mỗi lần khởi động (dùng được 24 giờ), hoặc chạy `docker compose exec javis python server/admin_setup.py` để lấy mã 15 phút.

Chọn tên đăng nhập, nhập mật khẩu ít nhất 8 ký tự rồi nhập lại. Bạn cũng có thể chọn **Tạo mật khẩu mạnh** và lưu mật khẩu vào trình quản lý mật khẩu trước khi bấm **Tiếp tục**.

### Bước 3. Kết nối AI

Chọn ChatGPT hoặc Claude để đăng nhập, OpenRouter để lưu khóa API hoặc Ollama để chọn một mô hình có sẵn trên máy chạy Javis. Chọn cái nào cũng ra một Javis đủ chức năng. Bạn có thể **Bỏ qua** và kết nối sau trong **Models**.

### Bước 4. Hoàn tất

Kiểm tra lại thông tin. Chọn **Bắt đầu sử dụng** để vào Javis hoặc **Bật 2FA** để kết thúc thiết lập và mở trang **Tài khoản → Bảo mật**. Làm theo hướng dẫn trên trang đó để bật xác thực hai lớp.

### Bước 5: Kết nối Claude làm bộ não

Nếu chưa kết nối Claude ở bước 3, bạn có thể làm sau trong **Models**.

1. Vào mục **Models** trên rail bên trái.
2. Tìm thẻ **Claude Code**. Trạng thái ban đầu là "○ Chưa đăng nhập".
3. Gõ một cái tên vào ô **Tên tài khoản** cho khỏi lẫn về sau, rồi bấm nút **Kết nối Claude**. Javis tự chạy lệnh `claude setup-token`.
4. Javis hiện một đường link. Bấm mở link đó (mở trong tab mới) để đăng nhập tại claude.ai.
5. Nếu sau khi đăng nhập trang hiện một mã code, dán mã đó vào ô **Dán mã vào đây** rồi bấm **Xác nhận mã**. Trên máy có trình duyệt, trang có thể không hiện mã nào: cứ quay lại Javis, thẻ tự xong sau vài giây.
6. Khi xong, Javis lưu token (đã mã hoá) và trạng thái thẻ đổi thành "● Đã kết nối".

Bạn không cần nhập API key. Token này dùng được **1 năm** (Anthropic đặt hạn đó) và không bao giờ bị đăng xuất giữa chừng như kiểu đăng nhập cũ. Gần hết hạn, Javis nhắc trong chuông; bấm **Lấy token mới** trên thẻ và đăng nhập thêm một lần là có thêm một năm. Cách này chạy được cả trên VPS không có màn hình.

Đã có token làm ở máy khác bằng lệnh `claude setup-token` (bắt đầu bằng `sk-ant-oat01-`)? Bấm nút nhỏ **Dán token**, dán vào rồi bấm **Lưu token**. Trên **Windows** không có bước tự động: mở terminal, gõ `claude setup-token`, rồi dán token vào thẻ theo cách này.

Nút **↻ Kiểm tra lại** trên thẻ dùng để nạp lại trạng thái khi chưa kết nối. Nút **Ngắt** dùng để ngắt Claude khỏi Javis, Javis quên luôn token. Lệnh `claude auth login --claudeai` trong terminal của server vẫn dùng được như đường lui, nhưng đó là kiểu đăng nhập cũ, có thể hết hạn giữa chừng.

Engine Claude của Javis chạy qua **Claude Agent SDK**, nhưng SDK vẫn gọi tới `claude` CLI trên máy, nên máy chạy Javis phải cài sẵn `claude` thì đăng nhập và MCP native mới hoạt động.

### Bước 6: Chọn model chính và model việc nền

Sau khi đã đăng nhập, kiểm tra và chọn model ở trang **Models**:

- Phần **◆ Main Model** hiển thị model đang dùng cho hội thoại. Bấm **Đổi model ▾** để chọn model khác.
- Phần **◆ Providers** liệt kê **mười** nhà cung cấp: Claude Code, OpenAI OAuth (ChatGPT), xAI Grok Build CLI, Google Antigravity CLI, OpenRouter, Anthropic (API), OpenAI (ChatGPT API), Google Gemini (API), Groq (API), Ollama Cloud. Thẻ nào cần key thì có ô dán key và nút **Kết nối** / **Đổi key** / **Ngắt**.
- Phần **◆ Model việc nền** (phụ đề "loop · việc Kanban · nhắc hẹn · tự học · tiêu hoá nguồn") cho phép chọn một model rẻ cho các việc chạy nền để đỡ hạn mức. Chưa đổi thì dòng trạng thái ghi "Mặc định của Claude Code". Bấm **Đổi model ▾** để chọn, bấm **Về mặc định** để trả lại. Nếu bạn chọn nhà cung cấp chưa kết nối, thẻ cảnh báo "⚠ nhà cung cấp này chưa kết nối - việc nền sẽ tự dùng lại Claude".
- Phần **◆ Suy nghĩ** (reasoning) đặt độ sâu suy nghĩ khi trả lời: **Tắt**, **Thấp**, **Vừa**, **Cao**. Mặc định là Tắt (trả lời nhanh).

Việc nền chạy được bằng cả nhà cung cấp API, không riêng Claude. Khác biệt thật nằm ở chỗ khác: Claude Code và Codex đọc/ghi file trực tiếp trong brain và chạy được lệnh máy, còn các model API đọc/ghi qua công cụ vault của Javis và không chạy lệnh máy, nên hợp với việc đọc, tổng hợp và ghi ghi chú.

Chi tiết đầy đủ về từng nhà cung cấp và model xem [Models & engine](10-models-va-engine.md).

## Trang Cài đặt: năm tab

Mở **Cài đặt** (nhóm **Hệ thống** trên rail). Trang có năm tab: **Chung**, **Giọng nói**, **Linh vật**, **Mức dùng**, **Cập nhật**. Tài khoản là mục riêng trên menu Hệ thống, Chia sẻ nằm trong nhóm Làm việc. Trên điện thoại, vuốt ngang hàng tab để xem các tab phía sau.

### Tab Chung: Hệ thống

Phụ đề: "Trạng thái hiện tại và lối tắt tới các nhóm chuyên sâu". Gồm bốn ô trạng thái:

| Ô | Cho biết |
|---|---|
| **Engine** | Nhãn nhà cung cấp đang làm model chính, ví dụ "Claude Code", "OpenRouter", "Google Gemini (API)" |
| **Model** | Model chính đang dùng, hoặc "Mặc định" |
| **Workspace** | Tên không gian làm việc hiện tại |
| **Telegram** | "Đang bật" hoặc "Đang tắt" (xem [Kênh Telegram](11-telegram.md)) |

Bên dưới có hai lối tắt: **Models** và **Kênh**.

### Tab Chung: Giao diện & Brain

Phụ đề: "Hiệu năng đồ thị và cấu trúc dữ liệu". Gồm ba thẻ.

**Thẻ Đồ thị não** cho biết đồ thị tri thức đang bật hay tắt.

- Bấm **Tắt đồ thị** để giảm tải tối đa; khi đang tắt, nút đổi thành **Bật đồ thị**.
- Nếu màn hình hẹp (dưới 860px, tức điện thoại), Javis tự vào chế độ nhẹ: đồ thị dừng chạy dù công tắc đang bật. App vẫn mở ở màn Javis như trên máy tính - màn đó đã có sẵn ô chat, chỉ khác là không vẽ khoang não.

Chi tiết về đồ thị xem [Đồ thị tri thức](03-do-thi-tri-thuc.md).

**Thẻ Chuẩn hóa brain** gom các thư mục `agents`, `workflows`, `memory`, `skills` của brain đang chọn về cấu trúc phẳng đồng nhất. Bấm **Chuẩn hóa brain đang chọn** để chạy.

Thao tác này an toàn: chỉ di chuyển khi thư mục đích chưa có, không ghi đè, chạy lại nhiều lần cũng vô hại (ví dụ chuyển `Javis/agents` sang `agents`, `Memory` sang `memory`). Sau khi chạy, Javis báo đã di chuyển gì hoặc "Không có gì cần di chuyển (đã chuẩn)".

**Thẻ Dấu nguồn gốc ảnh AI** quyết định ảnh Javis tạo ra có mang dấu nguồn gốc (Content Credentials, chuẩn C2PA) hay không. Nhãn góc phải là "Đang giữ" hoặc "Đang gỡ".

- Mặc định là **Giữ dấu**: ảnh mang sẵn dấu ghi rằng ảnh do AI sinh ra. Facebook đọc dấu này để gắn nhãn "Nội dung do AI tạo" lên bài.
- Bấm **Gỡ dấu** thì ảnh mới tạo không còn dấu, nhãn trên nền tảng thường không hiện nữa. Ảnh đã tạo trước đó không đổi.
- Dù bật hay tắt, nhãn tác giả `javisos.com` vẫn được giữ, và bạn vẫn phải tự chịu trách nhiệm công bố nội dung AI theo luật và điều khoản của nền tảng nơi bạn đăng.

### Tab Chung: Ngôn ngữ và múi giờ

Khối **Ngôn ngữ và múi giờ** có hai ô: ngôn ngữ giao diện và **Múi giờ** (từ 0.443.0). Ô ngôn ngữ chỉ đổi chữ trên màn hình: Javis luôn trả lời bằng đúng thứ tiếng bạn viết, muốn luôn nhận một thứ tiếng thì dặn Javis một lần là nó nhớ (từ 15/11/2026 không còn ô "Javis trả lời bằng"). Đổi múi giờ là lưu ngay, Javis dùng giờ mới từ lượt chat kế tiếp cho hôm nay, hôm qua, ngày mai, nhắc hẹn và báo cáo. Ô múi giờ có nhóm **Gợi ý** ở đầu (múi đang chọn, múi của máy bạn và vài múi hay dùng), bên dưới là toàn bộ danh sách xếp theo độ lệch UTC. Một nhắc hẹn lặp lại đã lên lịch trước khi đổi có thể chạy theo giờ cũ đúng một lần rồi mới theo giờ mới.

### Tab Giọng nói và phần thương hiệu trong tab Chung

Tab **Giọng nói** chỉ còn một thẻ cho cuộc gọi bằng giọng, ô nào cũng tự lưu ngay, không có nút Lưu. Ngôn ngữ giao diện, ảnh đại diện và tên miền nằm trong tab **Chung**:

- Dòng **Đang dùng**: đường gọi đang chạy (ChatGPT Live, Live qua API key hoặc Cơ bản), kèm lý do và việc cần làm nếu Javis phải lùi xuống đường thấp hơn.
- **Giọng Javis**: danh sách giọng theo đường gọi, chọn giọng là chọn luôn nhà cung cấp (Edge, OpenAI hay ElevenLabs), nút **▶ Nghe thử**. Giọng OpenAI cần OpenAI API key ở trang **Models**.
- Mục **Nâng cao** chứa **Đường gọi**, **Bộ não trả lời nhanh** và **Model** của nó (chỉ ở đường Cơ bản), **Tốc độ đọc** (chỉ ở đường Cơ bản), API key và Voice ID ElevenLabs (chỉ khi chọn giọng ElevenLabs). Ngôn ngữ nghe tự theo ngôn ngữ giao diện.
- **ẢNH ĐẠI DIỆN**: **Tải ảnh lên** hoặc **Khôi phục mặc định**.
- **TÊN MIỀN & SSL**: nhập tên miền, bấm **Lưu & kiểm tra**, xem hai nhãn `DNS:` và `SSL:`, rồi **Bật SSL** hoặc **Kiểm tra lại**.

Chi tiết xem [Trò chuyện & giọng nói](02-tro-chuyen-va-giong-noi.md) và [Thương hiệu & tên miền](15-thuong-hieu-ten-mien.md).

### Tab Chung: Khởi động cùng Windows

Nhóm này **chỉ hiện trên bản chạy Windows**; bản Docker/Linux ẩn hẳn. Thẻ **Tự bật Javis** cho biết trạng thái ("Bật" hoặc "Tắt") và có một nút duy nhất: **Bật tự khởi động** hoặc **Tắt tự khởi động**. Khi bật, Javis tự chạy nền lúc bạn đăng nhập Windows, mở `localhost:7777` là dùng được.

#### Khi thẻ ghi "Bật nhưng không chạy"

Mở máy lên mà `localhost:7777` báo **ERR_CONNECTION_REFUSED** thì mở lại trang này. Javis tự kiểm ba nguyên nhân và ghi thẳng nguyên nhân dưới thẻ, vì cả ba đều **không để lại lỗi ở đâu**:

- **Windows đang chặn mục khởi động này.** Task Manager, thẻ **Startup**, khi bạn bấm Disable thì nó không xoá gì cả, chỉ ghi một cờ để Windows bỏ qua. Nhiều phần mềm "dọn máy, tăng tốc khởi động" cũng tắt bằng đúng cờ đó mà không hỏi. Bấm **Bật tự khởi động** lại là Javis tự gỡ cờ.
- **Thư mục cài đặt đã đổi chỗ**, lệnh khởi động còn trỏ đường dẫn cũ. Bấm bật lại để cập nhật.
- **Thiếu `start-javis.vbs` hoặc `.venv\Scripts\python.exe`.** Chạy lại `setup.bat` để dựng lại phần thiếu.

Nếu thẻ ghi **Bật** không kèm cảnh báo nào mà mở máy vẫn không lên, mở `server\javis.log` trong thư mục cài đặt: đó là nơi server ghi lỗi khi nó có chạy nhưng chết giữa chừng.

Về Second Brain (bộ nhớ, Wiki, cấu trúc vault), xem [Second Brain: bộ nhớ, Wiki, INGEST](13-second-brain-bo-nho-wiki.md).

## Cập nhật phiên bản

Phần này nằm ở **Hệ thống → Cài đặt → Cập nhật**. Khung Javis OS trên cùng hiển thị phiên bản đang chạy và cho biết có bản mới trên GitHub hay không.

- Có bản mới: "🆕 Có bản mới **v...** (đang chạy v...)" kèm nhãn môi trường (`Windows`, `Linux`, `macOS` hoặc `Docker / VPS`), và khối "Bản mới có gì" liệt kê tối đa 2 bản gần nhất.
- Đang mới nhất: "✅ Đang dùng bản mới nhất (v...)".
- Bấm **Kiểm tra lại** để so lại với bản mới nhất bất cứ lúc nào.

### Nút "⬆ Cập nhật ngay" hiện khi nào

Nút **⬆ Cập nhật ngay** chỉ hiện khi Javis tự cập nhật tại chỗ được. Javis không đoán theo tên nhà cung cấp: nó **dò thật** xem có container Watchtower đang lắng nghe không.

| Kiểu chạy | Cập nhật một chạm? |
|---|---|
| Windows | Có |
| Linux / macOS chạy trực tiếp | Có |
| Docker và Watchtower đang chạy | Có |
| Docker dựng từ compose cũ (chưa có Watchtower) | Không, khung nói rõ vì sao và cách lấy bản mới |

**Từ 0.55.56, Watchtower đi kèm sẵn** trong cả `docker-compose.yml` lẫn `docker-compose.hostinger.yml`. Cài mới là có nút ngay, không phải nhớ thêm lệnh nào.

**Vì sao máy này có nút mà máy kia không.** Trước 0.55.56 Watchtower nằm trong `profiles: ["update"]`, nên lệnh `docker compose up -d` quen tay **không bật nó**; còn stack Hostinger thì không kèm nó. Máy nào vẫn thiếu nút là đang chạy bằng file compose cũ đó. Lấy bản mới rồi dựng lại, ở thư mục chứa file compose:

```bash
curl -fsSLO https://git.javisos.com/javis-os/raw/docker-compose.yml
docker compose up -d --pull always
```

Hostinger thì vào Docker Manager bấm **Redeploy** (stack đọc lại compose từ URL). Chưa muốn đổi file compose thì bật riêng Watchtower cũng được: `docker compose --profile update up -d`.

Tải lại trang là nút hiện ra. Không muốn có Watchtower thì cập nhật tay vẫn được: `docker compose up -d --pull always`.

**Muốn Javis TỰ cập nhật, khỏi bấm nút**: thêm `JAVIS_AUTO_UPDATE=true` vào `.env` (Hostinger: ô Environment) rồi dựng lại. Mặc định tắt có chủ ý, vì tự cập nhật là app tự khởi động lại bất cứ lúc nào có bản mới, cắt ngang việc nền đang chạy. Chu kỳ mặc định 24 giờ, đổi bằng `JAVIS_AUTO_UPDATE_INTERVAL` (giây).

Khung Cập nhật tự phân biệt các trường hợp này và ghi đúng cách xử lý cho máy bạn.

### Thanh tiến trình 6 bước

Bấm **⬆ Cập nhật ngay**, Javis hỏi xác nhận ("Cập nhật Javis lên bản mới nhất? App sẽ tự khởi động lại; nếu lỗi hệ thống sẽ thử quay về bản cũ."). Đồng ý xong, một thanh tiến trình hiện ra và sáng dần qua 6 bước:

**Chuẩn bị → Tải code → Cài thư viện → Khởi động lại → Kiểm tra sức khoẻ → Xong**

Bước đang chạy có dấu ⏳, bước đã qua có ✅. Trong lúc chạy, dòng trạng thái ghi "⏳ Đang cập nhật… đừng tắt trang." Nếu mã nguồn trên máy có sửa đổi cục bộ, Javis báo "📦 Sửa đổi cục bộ đã được cất vào git stash." (cất đi chứ không xoá). Xong xuôi thì hiện "✅ Đã cập nhật xong. Đang tải lại trang…" và app tự tải lại sau khoảng 1,5 giây.

### Khi bản mới hỏng: lùi bản

Javis có sẵn đường lùi, không bỏ bạn kẹt ở bản lỗi:

- **Tự lùi:** nếu bản mới không qua được bước Kiểm tra sức khoẻ, Javis tự quay về bản cũ. Thanh tiến trình hiện "↩ Bản mới lỗi, đang tự quay về bản cũ…", xong thì báo "↩ Bản mới lỗi, đã **tự quay về bản cũ**."
- **Lùi tay trên Docker:** nếu sau một lúc phiên bản vẫn chưa đổi, Javis báo "⚠ Bản mới chưa lên sau một lúc - có thể lỗi." rồi hiện khối **Cách lùi bản Docker** với lệnh `docker compose pull && docker compose up -d`, kèm gợi ý pin image `git.javisos.com/javis-os:<phiên-bản-cũ>` rồi Redeploy.
- **Lỗi khác:** khung báo lỗi cụ thể và nhắc xem file `update.log`. Nếu server không lên lại sau khoảng 3 phút, khung ghi "Server chưa lên lại sau khoảng 3 phút - thử tải lại trang."

Bên dưới khung cập nhật là nhật ký phiên bản: từng bản có gì mới, chia trang, bản đang cài được đánh dấu.

## Server công khai: tạo admin sớm và bật 2FA

Từ bản này, lần cài đầu không cần mã kích hoạt: ai mở link Javis trước khi có tài khoản sẽ tạo được tài khoản chủ, nên hãy mở link và tạo tài khoản ngay sau khi cài (hoặc đặt sẵn `JAVIS_ADMIN_PASSWORD`). Lỡ người lạ tạo trước: điền `JAVIS_ADMIN_PASSWORD` và `JAVIS_RESET_2FA=1` trong cấu hình deploy (Hostinger: ô Environment) rồi Redeploy, Javis đặt lại tài khoản theo mật khẩu của bạn và đăng xuất mọi phiên. Khởi động lại thôi thì chưa đủ. Người đó đã có toàn quyền trên Javis, nên máy mới cài, chưa có dữ liệu gì thì chắc nhất là xoá cả dữ liệu (volume) rồi cài lại; máy đã có dữ liệu thì xem lại danh sách tài khoản, kết nối, plugin và việc hẹn giờ.

- **Cách khuyến nghị:** khi deploy, đặt sẵn hai biến môi trường `JAVIS_ADMIN_USER` và `JAVIS_ADMIN_PASSWORD` (`install.sh` đã hỏi sẵn hai giá trị này). Javis tự tạo tài khoản admin lúc khởi động, mở app ra là màn đăng nhập luôn, không có khoảng trống nào. Chi tiết biến môi trường xem [Cấu hình .env](16-cau-hinh-env.md).
- Không đặt sẵn thì mở link và tạo tài khoản ngay sau khi cài. Muốn bắt buộc mã như trước: đặt `JAVIS_REQUIRE_SETUP_CODE=1`. Khi đó Javis in mã vào nhật ký (Logs) ở dòng `JAVIS ACTIVATION CODE` mỗi lần khởi động (dùng được 24 giờ), hoặc chạy `docker compose exec javis python server/admin_setup.py` để lấy mã 15 phút.
- **Sau lần đăng nhập đầu:** bật xác thực 2 lớp (2FA) ở trang **Tài khoản**. Xem [Bảo mật & tài khoản](14-bao-mat-tai-khoan.md).

## Bảng tra nhanh nút và trạng thái

| Nút / dòng chữ | Ở đâu | Làm gì |
|---|---|---|
| **Bắt đầu sử dụng** | Bộ thiết lập | Hoàn tất thiết lập và mở Javis |
| **Kết nối Claude** | Models, thẻ Claude Code | Javis chạy `claude setup-token`, hiện link claude.ai để lấy token dài hạn |
| **Xác nhận mã** | Models, sau khi bấm Kết nối Claude | Gửi mã code lấy từ trang claude.ai |
| **Dán token** | Models, thẻ Claude Code | Dán token làm ở nơi khác bằng `claude setup-token` |
| **Lấy token mới** | Models, thẻ Claude Code (đã kết nối) | Đăng nhập claude.ai thêm một lần để có token dùng thêm 1 năm |
| **↻ Kiểm tra lại** | Models, thẻ Claude Code | Nạp lại trạng thái khi chưa kết nối |
| **Ngắt** | Models | Đăng xuất nhà cung cấp khỏi Javis |
| **Đổi model ▾** | Models, mục Main Model và Model việc nền | Mở bảng chọn model |
| **Về mặc định** | Models, mục Model việc nền | Trả việc nền về model mặc định của Claude Code |
| "○ Chưa đăng nhập" / "● Đã kết nối" | Models | Trạng thái nhà cung cấp |
| **Bật đồ thị** / **Tắt đồ thị** | Cài đặt, thẻ Đồ thị não | Bật hoặc tắt đồ thị tri thức |
| **Chuẩn hóa brain đang chọn** | Cài đặt, thẻ Chuẩn hóa brain | Gom thư mục brain về cấu trúc phẳng |
| **Giữ dấu** / **Gỡ dấu** | Cài đặt, thẻ Dấu nguồn gốc ảnh AI | Bật/tắt dấu C2PA trên ảnh Javis tạo |
| **Bật tự khởi động** / **Tắt tự khởi động** | Cài đặt, nhóm Khởi động cùng Windows | Cho Javis chạy nền khi đăng nhập Windows |
| **Kiểm tra lại** | Cập nhật | So phiên bản với GitHub |
| **⬆ Cập nhật ngay** | Cập nhật (chỉ hiện khi tự cập nhật được) | Chạy cập nhật 6 bước rồi tự tải lại trang |

## Mẹo

- Lưu mật khẩu admin trong trình quản lý mật khẩu.
- Sau khi vào app, nếu thấy báo chưa đăng nhập Claude, quay lại **Models** bấm **Kết nối Claude** một lần là xong.
- Đổi avatar và tên miền ở **Cài đặt → Chung**; giọng nói và tốc độ ở **Cài đặt → Giọng nói**.
- Sau khi cập nhật phiên bản, nếu giao diện không đổi, nhấn Ctrl+Shift+R để tải lại trang sạch.
- Chọn một model rẻ ở **Model việc nền** ngay từ đầu: loop, việc Kanban, nhắc hẹn, tự học và tiêu hoá nguồn chạy khá nhiều, để chung model đắt là tốn hạn mức nhanh. Theo dõi con số thật ở trang [Mức dùng](23-muc-dung-token.md).

## Sự cố thường gặp

- **Báo "Mật khẩu tối thiểu 8 ký tự":** đặt mật khẩu dài từ 8 ký tự trở lên.
- **Báo "Đã có tài khoản - hãy đăng nhập":** admin đã được tạo trước đó (ví dụ qua env). Dùng màn đăng nhập với tài khoản/mật khẩu đã đặt.
- **Claude báo chưa đăng nhập:** vào **Models**, ở thẻ Claude Code bấm **Kết nối Claude**, mở link, dán mã nếu trang hiện mã rồi bấm **Xác nhận mã**. Máy còn chạy kiểu đăng nhập cũ thì bấm **Chuyển sang token dài hạn**. Đường lui: chạy `claude auth login --claudeai` trong terminal server.
- **Claude báo token sắp hết hạn hoặc đã hết hạn:** vào **Models**, thẻ Claude Code, bấm **Lấy token mới** rồi đăng nhập claude.ai thêm một lần.
- **Quên mật khẩu admin:** ở màn đăng nhập bấm "Quên mật khẩu?" để xem hướng dẫn. Trên Windows bấm đúp `reset-auth.bat` trong thư mục cài Javis (Mac: `reset-auth.command`): mật khẩu cũ bị xoá, mở lại Javis rồi vào Tài khoản đặt mật khẩu mới. Trên máy chủ thì đổi `JAVIS_ADMIN_PASSWORD` rồi khởi động lại. Xem thêm [Bảo mật & tài khoản](14-bao-mat-tai-khoan.md).
- **Sai quá nhiều lần khi đăng nhập, bị báo "Quá nhiều lần sai":** Javis khóa tạm để chống dò mật khẩu. Đợi ít phút rồi thử lại.
- **Bấm cập nhật nhưng báo "Đang cập nhật rồi, chờ chút.":** một lần cập nhật khác đang chạy. Chờ tiến trình chạy xong rồi thử lại.
- **Docker/VPS báo "image Docker còn đang đóng gói":** bản mới vừa phát hành, image Docker thường xong sau 2 đến 5 phút. Thử lại sau ít phút. Nếu Watchtower chạy xong mà không thay được bản mới, trang báo lý do và nút bấm lại được ngay.
- **Không thấy nút "⬆ Cập nhật ngay":** bạn đang chạy Docker mà Watchtower chưa chạy. Khung Cập nhật nói rõ máy bạn thiếu gì. Trên VPS tự quản, chạy `docker compose --profile update up -d` một lần rồi tải lại trang - `docker compose up -d` thường lệ KHÔNG bật Watchtower vì nó nằm trong profile riêng. Trên Hostinger thì không bật được, dùng Redeploy.
- **Mở đúng cổng nhưng không thấy app:** kiểm tra địa chỉ có đúng `http://localhost:7777` (hoặc IP VPS kèm cổng 7777) không. Nếu vừa sửa code, khởi động lại server rồi thử lại.

Còn vướng, xem thêm [Khắc phục sự cố & FAQ](17-khac-phuc-su-co.md).

## Liên quan

- [Trò chuyện & giọng nói](02-tro-chuyen-va-giong-noi.md) - việc đầu tiên nên làm sau khi thiết lập xong.
- [Models & engine](10-models-va-engine.md) - chi tiết từng nhà cung cấp và cách đổi model.
- [Kết nối & số liệu kinh doanh](09-mcp-va-so-lieu.md) - đấu nguồn dữ liệu vào trang **Ứng dụng**.
- [Plugins](20-plugins.md) - thêm công cụ native cho mọi engine.
- [Việc / Kanban](21-viec-kanban.md) - giao việc chạy nền một lần.
- [Việc định kỳ & Nhắc hẹn](08-viec-dinh-ky.md) - việc lặp theo chu kỳ và nhắc theo giờ.
- [Tự học](22-tu-hoc.md) - hợp nhất bộ nhớ và soát sức khoẻ Wiki.
- [Mức dùng: token & chi phí](23-muc-dung-token.md) - xem token đã tiêu theo ngày và theo nhà cung cấp.
- [Bảo mật & tài khoản](14-bao-mat-tai-khoan.md) - siết quyền truy cập trước khi đưa lên VPS.
