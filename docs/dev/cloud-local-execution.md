# Chạy mã từ chat GitHub

## Kết nối ngay trong chat

Mở chat mới, chọn dự án GitHub và model. Bấm **Local → Cloud** cạnh tên dự án. Javis tự kiểm tra tài khoản và quyền GitHub. Nếu được nhắc, dùng nút đăng nhập rồi mở lại Cloud.

- **Codex**. Chọn **Kết nối và kiểm tra**. Khi hiện “Đã xác minh dự án trên Cloud”, xem lại bản nháp rồi bấm gửi. Nếu Codex chưa có quyền, mở Codex và cho phép truy cập dự án. Codex tự chọn phiên bản mã theo dự án, thường là nhánh mặc định. Nếu nhánh đã chọn có mã khác, dùng Local.
- **Claude Code**. Bấm **Mở Claude Code** và mở phiên mới đúng dự án, nhánh và model. Gửi một lời chào, dán địa chỉ trang phiên đó vào Javis rồi bấm **Kết nối và kiểm tra**. Sao chép dòng trả lời bắt đầu bằng `JAVIS_` vào Javis và xác nhận. Sau đó xem tiến độ trên Claude Code. Hãng chỉ báo nhận tin cho Javis.

Kiểm tra có dùng hạn mức của gói. Chỉ thực hiện với dự án được phép đưa lên Cloud. Javis gửi yêu cầu kiểm tra cố định, không gửi bản nháp. Trước lượt chat đầu, có thể bấm **Cloud → Quản lý kết nối Cloud → Ngắt kết nối và chọn Local**. Ngắt kết nối trong Javis không hủy phiên bên nhà cung cấp. Mỗi cuộc trò chuyện dùng phiên riêng. Nếu chưa gửi trong 30 phút, kiểm tra lại.

Javis so sánh tên dự án và mã commit do phiên trả lời với GitHub. Đây là kiểm tra dựa trên câu trả lời của model. Claude Code cần người dùng chọn đúng model và sao chép đúng phản hồi. Hai nhánh cùng mã commit không thể phân biệt bằng kiểm tra này. Chỉ dùng phiên riêng mới tạo, không chia sẻ quyền sửa phiên từ bên ngoài.

## Dùng trong dashboard

Sau khi cập nhật, mở hội thoại web mới. Bấm **Chọn dự án** hoặc mở dấu cộng và chọn **Repository GitHub**. Tìm repo, chọn model và kiểm tra nhãn ở mép trên ô nhập. Nút đổi nhánh nằm trong cùng menu GitHub. Không có repo thì ô chat vẫn hoạt động như cũ.

| Kết nối | Nơi chạy và dữ liệu có thể hiển thị |
| --- | --- |
| Codex qua ChatGPT, `openai-oauth` | Cloud mặc định nếu đủ điều kiện. Đọc sự kiện JSONL công khai, hoạt động công cụ, tệp, usage, câu trả lời và ID để tiếp tục. Chỉ mở URL chính chủ nếu CLI cung cấp. |
| Claude Code dùng phiên đăng nhập Claude.ai, `anthropic-cli` | Cloud mặc định nếu đủ điều kiện. Gửi vào một phiên, mở liên kết Claude và gửi tiếp. Xác nhận nhận tin không có nghĩa đã làm xong. |
| Claude qua API key, OpenAI API, Gemini, Grok, OpenRouter, Ollama và kết nối khác | Công cụ chạy ở Local, trên máy hoặc container đang chạy Javis. Model vẫn có thể dùng API từ xa. |

Bộ chọn hiện mặc định. Khi kết nối Cloud tương ứng chưa bật, repo mới chọn sẵn Local. Bấm nhãn cạnh tên repo để xem các lựa chọn. Chọn Cloud khi đã xác minh môi trường. Quyết định Local áp dụng cho repo hiện tại cho tới khi chọn Cloud, gỡ hoặc đổi repo. Nếu Cloud bị chặn, bản nháp vẫn ở ô nhập. Bấm nhãn để kiểm tra lại hoặc chọn Local. Kiểm tra nội dung trước khi gửi. Chỉ gửi văn bản đã được phép ra ngoài. Bộ lọc có thể bỏ sót bí mật chưa biết. Cloud không nhận tệp đính kèm, thư mục máy, brain hoặc lệnh thoại.

Với nhiều repo, từ nhãn nơi chạy trong chat mới chưa gửi chọn **Giữ repo này và thêm repo trên Local**. Chat đã có thư mục, nhiều repo, chat riêng của trợ lý và các kênh khác giữ luồng cũ. Khi nhóm hội thoại cấp một repo cho chat web mới, Javis yêu cầu lựa chọn trước thao tác gắn thư mục. Hãy mở chat trống nếu cần repo khác với nhóm.

Sau khi máy chủ nhận lượt đầu, bấm ổ khóa để ở lại hoặc mở chat mới với cùng repo và nhánh gốc. Kiểm tra thay đổi đã đẩy trước khi đổi phiên. Nội dung nội bộ, dữ liệu chưa lưu và lịch sử suy luận không chuyển sang hãng khác. Một tin đang chờ trong tab chỉ được gửi sau khi kết thúc lượt phù hợp. Đóng tab có thể mất tin chưa gửi. Không có nút hủy từ xa.

## Cấu hình tùy chọn cho quản trị viên

Thiết lập trong chat không yêu cầu thay đổi cấu hình máy chủ. Khi không đặt cờ của hãng, chủ dashboard có thể tự kết nối cho từng chat. Đặt cờ của hãng bằng `0` để chặn cả thiết lập này. Cờ `JAVIS_CLOUD_CLAUDE_LOGIN=0` chặn dùng đăng nhập Claude.ai riêng khi Local dùng setup-token. Thiết lập trong chat không thay đổi cấu hình Local hoặc bật Cloud cho chat khác.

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

Mỗi lượt Codex dùng một thư mục Git trống tạm thời, không origin hay mã nguồn. Codex exec chỉ chọn môi trường bằng `--env`. Chỉ khai báo `pinned_sha` sau khi xác minh môi trường đó buộc checkout đúng commit bất biến cho tác vụ. Nếu chưa bảo đảm điều này, giữ Codex Cloud tắt. Javis đối chiếu lại tài khoản, repo và SHA trước khi gửi lượt đầu sau thời gian chờ.

Cấu hình môi trường ở [Codex](https://chatgpt.com/codex/cloud/settings/general) hoặc [Claude Code](https://claude.ai/code). Đọc hướng dẫn repo, tệp runtime, manifest, lockfile, `.env.example` ở môi trường đó. Chỉ cấp biến cần thiết cho sandbox. Dùng database thử riêng nếu cần. Máy Javis chỉ đọc danh sách tên và object ID ở gốc repo. Nếu đã xác minh setup thành công, có thể thêm `setup_passed` bằng true, `recipe` là tên ngắn và `fingerprint` từ `cloud_results.environment(gh, pick)`. Cache chỉ lưu nhãn theo repo, tài khoản, môi trường, runtime và dấu vết đầu vào. Không cài dependency hoặc chạy lệnh setup của repo trên Local cho tác vụ Cloud.

## Kết quả, CI và log

- Khi có kết quả trên GitHub, mở khóa cấu hình để nhập nhánh kết quả và SHA đầy đủ. Chỉ dùng ref chính mình đã đối chiếu với phiên Cloud. Javis kiểm tra repo, nhánh, commit đi sau SHA gốc và thông tin PR. Kiểm tra GitHub chứng minh trạng thái ref, không chứng minh tác giả của thay đổi. Xem commit hoặc diff PR, chọn tạo PR nháp khi cần và đã xem workflow của repo. Mở PR có thể kích hoạt CI. Javis không tự merge hoặc gọi chuỗi commit/push Local.
- Watcher dùng chung tính trạng thái CI theo SHA, đọc tối đa bốn lượt đang chờ hoặc chưa có CI mỗi chu kỳ, trong 24 giờ đầu. Mở lại phiên hoặc kiểm tra lại để lấy trạng thái mới. Nếu nhánh đã di chuyển, xác nhận SHA mới trong lượt mới. Không tự đưa kết quả vào quy trình review chéo hoặc chạy tiếp của Local.
- Gate chỉ cho phép một nguồn JSONL cục bộ có đường dẫn tuyệt đối `JAVIS_CLOUD_LOG`, tên dịch vụ `JAVIS_CLOUD_SERVICE` gồm chữ, số, gạch dưới, gạch nối. Mỗi dòng cần `timestamp` là Unix giây và `status` là số nguyên HTTP. Dùng tệp thường do quản trị viên quản lý. Quyền một lần có hạn 60 giây theo chủ, brain, phiên, lượt, máy và nguồn. Đọc tối đa 32 KiB, 100 dòng cuối trong 5 phút. Chỉ tổng số theo mã HTTP vào bản nháp để chủ tự kiểm tra và gửi. Không chuyển log thô, không có shell, SSH hoặc callback tự động từ Cloud.

## Khôi phục và rollback

Schema SQLite bổ sung `cloud_bindings`, `cloud_runs`, `cloud_events`, `cloud_recipes`, `cloud_claims` khi mở SessionStore. Bảng cuối giữ mã băm ID phiên Claude đã cấp kể cả khi xóa chat để chặn tái sử dụng. Không chuyển đổi hàng loạt các phiên cũ. Khi khởi động lại, lượt đang xử lý chuyển sang `unknown`. Với Cloud, kiểm tra trực tiếp ở nhà cung cấp. Không tự gửi lại khi thiếu ID, cần xác nhận hoặc kết quả chưa rõ. Nếu cần tiếp tục sau khi kiểm tra kết quả chưa rõ, mở phiên mới. Xóa lịch sử trên Javis không hủy tác vụ bên nhà cung cấp. Dữ liệu sự kiện giới hạn 256 mỗi lượt, dashboard đồng bộ tối đa 64 sự kiện gần nhất và tải tin cuối qua luồng lịch sử hiện có.

Để dừng mở phiên mới, tắt picker và các cờ adapter, Gate rồi khởi động lại sau khi đối chiếu lượt đang chạy. Giữ SQLite, thư mục hồ sơ và bản mã có hỗ trợ khóa để đọc lịch sử. Chat Local cũ và phiên Local đã khóa vẫn dùng được. Tắt cờ không hủy tác vụ ở nhà cung cấp. Nếu phải quay về bản mã trước tính năng, dùng bản sao lưu nhất quán trước thử nghiệm ở môi trường cô lập. Bản cũ không hiểu khóa Cloud.

## Nguồn đối chiếu và kiểm thử

- [Codex changelog](https://learn.chatgpt.com/docs/changelog) và [Codex PR 65586](https://github.com/openai/codex/pull/65586). Kiểm tra help của cả exec và exec resume. Bản 0.179.0 nhận `--env`. Bản cũ không hỗ trợ bị chặn.
- [Claude Code on the web](https://code.claude.com/docs/en/claude-code-on-the-web) và [Cloud environments](https://code.claude.com/docs/en/cloud-environments). Khi tự mở phiên trên pool, Javis cần nhánh trên GitHub và dùng Git tạm với độ sâu 1 và filter tree:0, đối chiếu origin và SHA, không checkout. Nếu CLI cần tải thêm dữ liệu thì không coi adapter đã được xác minh.
- `python tests/run.py test_cloud_ github project_repos test_route_access --jobs 3 -v` chạy hợp đồng giả lập và tích hợp nội bộ. `python tests/run.py --js --jobs 3 -v` và `python tests/run.py --py --jobs 4 --timeout 1200 -v` chạy hồi quy. Phân biệt test fixture với lệnh smoke dùng quota ở trên.
