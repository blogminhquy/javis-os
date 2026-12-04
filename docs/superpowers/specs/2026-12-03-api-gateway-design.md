# Cổng API nâng cao: dán key là dùng được cả nền tảng (API Gateway)

Ngày: 2026-12-03. Trạng thái: bản nháp đã qua một lượt đọc soát, chờ chủ duyệt.

## 1. Mục đích

Nhiều nền tảng (POS, CRM, vận chuyển, hoá đơn điện tử, phần mềm Việt nói chung) có REST API và API key nhưng không
có MCP. Mục tiêu: chủ chỉ cần đấu key (và nếu cần, địa chỉ gốc hoặc link tài liệu) là mọi bộ não của Javis thao tác
được trên TOÀN BỘ nền tảng đó, đọc lẫn ghi, kể cả qua code mode (`javis_code`) để nối nhiều lệnh trong một bước.

Chủ chọn cách A ngày 2026-12-03: một cổng "tìm + gọi" chạy theo bản đồ API của từng kết nối, xây tiếp trên thẻ
"API tuỳ chỉnh (API key)" đang có.

## 2. Hiện trạng, đo trên code

| Phần | Hôm nay | Hệ quả |
|---|---|---|
| Thẻ `http-api` (`server/http_api_mcp.py`, PR #1497) | Một tool `api_request`. Key mã hoá, gắn ở server, chỉ gửi tới đúng origin của địa chỉ gốc, mọi giá trị bí mật bị che khỏi kết quả | Nền móng đúng, giữ nguyên các luật này |
| Xác thực | Chỉ key cố định: Bearer, header bất kỳ, tham số query, Basic (`_auth`) | Nền tảng phải đổi client_id/secret lấy token, đăng nhập lấy token hay ký từng request thì không nối được |
| Biết nền tảng có lệnh gì | Model tự đoán từ `docs_url` và ghi chú của chủ | Mỗi lượt phải đọc lại tài liệu, hay gọi sai đường dẫn |
| Kết quả lớn | Connector tự cắt ở `MAX_OUT = 24_000` ký tự (`http_api_mcp.py:318`), kể cả khi code mode gọi | Script trong code mode nhận chuỗi JSON gãy thay vì dữ liệu; lật trang dữ liệu lớn hỏng |
| Code mode | Chỉ đọc: `_dispatch` từ chối mọi lời gọi không qua `tool_result_tools.is_plain_read` (`code_mode.py:262`) | GET qua `api_request` đã chạy được (catalog khai `call_rules` theo `method`), nhưng script không tạo hay sửa gì được |
| Gói Store | `packs._TRANSPORT_CAM = ("internal",)`: gói không được khai connector dùng transport internal | Không ship được "thẻ làm sẵn" cho một nền tảng dựa trên `http_api` |
| Test | Chưa có test nào cho code mode gọi API tuỳ chỉnh (`tests/python/test_code_mode.py` không nhắc `api_request`) | Lỗi cắt 24k không ai thấy |

Lớp bảo vệ có sẵn mà thiết kế dựa vào: mọi lời gọi tool kết nối đi qua `mcp_hub._guard`, nơi phân loại từng lời gọi
theo đối số (`mcp_catalog.classify`), kiểm mức quyền của kết nối và của phiên (`mcp_catalog.allowed`), giới hạn tần
suất, ghi nhật ký và đánh dấu lượt có hành động bên ngoài (`turn_ledger`). Code mode gọi qua đúng đường đó
(`mcp_client.call_route` tới entry `call` mà hub đã bọc).

## 3. Mục tiêu, không làm, phản mục tiêu

**Mục tiêu**
- Một nền tảng có file OpenAPI, Swagger hoặc Postman: chủ dán địa chỉ gốc, key và link tài liệu, Javis tự biết mọi
  lệnh và tự biết cách gửi key.
- Một nền tảng có gói mẫu trên Store: chủ chỉ dán key.
- Một nền tảng chỉ có trang tài liệu cho người đọc: Javis soạn bản đồ từ tài liệu và học thêm khi dùng.
- Code mode đọc trọn trang dữ liệu lớn, và ghi được qua cổng khi kết nối để Toàn quyền.
- Tốn token không tăng theo số lệnh của API: API 20 lệnh hay 2.000 lệnh thì model vẫn chỉ thấy vài tool.

**Không làm**
- Không biến mỗi endpoint thành một tool riêng (cách B, đã loại).
- Không làm MCP server cho từng nền tảng trong lõi. Thẻ làm sẵn cho từng nền tảng nằm ở kho Store, không ở lõi.
- Không làm OAuth có màn hình đăng nhập của người dùng (authorization code). Thẻ OAuth đầy đủ là việc của connector
  riêng, như các thẻ hiện có.
- Không hỗ trợ GraphQL như một bản đồ riêng trong đợt này (xem mục 8).

**Phản mục tiêu** (chạy được mà vẫn là thất bại)
- Key hay token lọt tới model, vào bản đồ, vào nhật ký, hoặc tới một máy chủ khác máy chủ đã khai.
- Một script viết sai xoá hay gửi hàng loạt trước khi có gì chặn lại.
- Chủ phải điền thêm một loạt ô cấu hình mà máy tự suy ra được.
- Bản đồ sai (do model học nhầm hoặc tài liệu bị cài chữ lạ) mở được một quyền mà kết nối không có.

## 4. Ràng buộc

- Chạy trên cả 11 bộ não qua MCP Hub, không phụ thuộc engine nào.
- Không thêm thư viện nặng. Có sẵn `httpx` và `pyyaml`.
- Mô tả tool và câu gửi model viết tiếng Anh; chữ hiện cho người dùng đi qua `localefmt.chu` (server) và i18n
  (dashboard). Tên trong mã viết tiếng Anh.
- Chữ guide và risk trong catalog mỗi dòng tối đa 200 ký tự (`test_catalog_guides`, `test_canh_bao_rui_ro`).
- Giao diện theo `docs/dev/design-style.md`: thẻ kết nối xếp một cột, giải thích dài vào nút (i), không thêm ô mà máy
  tự suy ra được.
- Dữ liệu kết nối không lên git (bản đồ nằm trong `STATE_DIR`, như `mcp_servers.json`).
- Lõi trung lập lĩnh vực: không lấy một nền tảng cụ thể làm mẫu trong lõi.

## 5. Các cách đã cân nhắc

| Cách | Nội dung | Được | Mất |
|---|---|---|---|
| **A. Tìm + gọi theo bản đồ** (chủ chọn) | Mỗi kết nối giữ một bản đồ API. Model có `api_search` để tìm lệnh và `api_request` để gọi; code mode nối hai tool này | Token cố định dù API lớn; xây tiếp trên thẻ có sẵn; chạy cả khi nền tảng không có file máy đọc | Model phải tìm trước khi gọi (thêm một bước nhỏ) |
| B. Mỗi lệnh một tool | Đọc OpenAPI, sinh một tool cho mỗi endpoint | Model thấy rõ tham số từng lệnh | Nền tảng lớn sinh hàng trăm tool; nền tảng không có OpenAPI thì không làm được |
| C. Chỉ gói mẫu viết tay | Mỗi nền tảng một gói làm sẵn | Chắc nhất cho từng nơi | Nền tảng mới phải đợi người viết gói |

A bao luôn phần mạnh của C: gói mẫu chỉ là một bản đồ cộng cách xác thực làm sẵn (mục 6.7).

## 6. Thiết kế

### 6.1 Bản đồ API

Một file JSON cho mỗi kết nối: `STATE_DIR/api_maps/<conn_id>.json`. Xoá kết nối thì xoá file.

```json
{
  "version": 1,
  "title": "Tên API theo tài liệu",
  "sources": [{"kind": "openapi", "url": "https://...", "fetched_at": "2026-12-03T10:00:00"}],
  "auth_hint": {"style": "X-API-Key: {key}", "from": "openapi"},
  "operations": [
    {"method": "GET", "path": "/orders/{id}", "summary": "Get one order", "tags": ["orders"],
     "params": [{"name": "id", "in": "path", "required": true, "type": "string", "description": "..."}],
     "body": null, "source": "openapi", "verified": false}
  ]
}
```

- Mỗi `operation` là một lệnh: phương thức, đường dẫn dạng mẫu, tóm tắt, nhóm, tham số, khung body rút gọn.
- `source`: `preset` (gói Store), `openapi` (file máy đọc), `learned` (model soạn hoặc học khi dùng).
- `verified`: đã có lần gọi trả 2xx khớp lệnh này (khớp theo phương thức và mẫu đường dẫn).
- Trần: tối đa 5.000 lệnh, file tối đa khoảng 8 MB; mô tả mỗi trường cắt ngắn; khung body rút gọn tới độ sâu 3.
- Bản đồ không bao giờ chứa key, token hay giá trị bí mật nào (mục 6.9).

**Nguồn và thứ tự ưu tiên** khi trùng một lệnh: `preset` thắng `openapi`, `openapi` thắng `learned`. Lệnh `learned`
không bao giờ ghi đè lệnh từ hai nguồn kia, chỉ bổ sung lệnh còn thiếu.

### 6.2 Nhập bản đồ từ file máy đọc

Đọc được ba dạng: OpenAPI 3.x, Swagger 2.0, Postman Collection v2.1 (nhiều nền tảng Việt chỉ phát hành dạng này).
JSON hoặc YAML (`yaml.safe_load`).

Tìm file theo thứ tự:
1. `docs_url` trả về JSON hoặc YAML đọc được thành một trong ba dạng trên.
2. Thử vài đường dẫn quen thuộc trên máy chủ của địa chỉ gốc: `/openapi.json`, `/openapi.yaml`, `/swagger.json`,
   `/v3/api-docs`, `/api-docs`, `/swagger/v1/swagger.json`.
3. Không thấy thì bản đồ để trống, thẻ báo "Chưa có bản đồ" (mục 6.8), model học dần (mục 6.4).

Khi nào chạy: lúc lưu hoặc kiểm tra kết nối (cạnh bước `validate` trong `mcp_hub`, sau lời gọi thử), và khi chủ bấm
"Làm mới bản đồ". Chạy ở nền, không làm chậm việc lưu.

Tự suy cách gửi key: file có `securitySchemes` (OpenAPI 3) hoặc `securityDefinitions` (Swagger 2) thì suy ra
`auth_style` (apiKey trong header hay query kèm tên, http bearer, http basic). Luật áp dụng (quyết định của em):
- Chỉ khi ô "Cách gửi key" để trống, và file khai đúng MỘT cách mà cổng hỗ trợ. File khai nhiều cách, hoặc hai cách
  phải gửi cùng lúc, thì không suy, thẻ ghi rõ lý do.
- Chỉ tự áp cho kết nối MỚI (lần nhập bản đồ đầu tiên lúc tạo). Kết nối đã chạy được với mặc định Bearer thì không bao
  giờ bị đổi ngầm: thẻ chỉ hiện cách suy ra như một gợi ý.
- Ô chủ đã điền luôn thắng. Thẻ hiện cách đang dùng và nguồn của nó.
- File khai một cách cổng chưa hỗ trợ (ví dụ `oauth2` kiểu `clientCredentials`): thẻ báo nền tảng này cần gói mẫu
  (mục 6.6, 6.7).

An toàn khi đọc file: tải file từ `docs_url` KHÔNG kèm key, trừ khi cùng origin với địa chỉ gốc (một số API bắt xác
thực mới cho xem file, và key vẫn chỉ đi tới đúng máy chủ của nó). Trần kích thước 10 MB. Chỉ giải `$ref` nội bộ trong
file, có giới hạn độ sâu; không tải `$ref` trỏ ra ngoài.

### 6.3 Tool cho model

Mỗi kết nối `http-api` có các tool sau (hub đặt tên theo kết nối như hiện nay). Mô tả tool viết tiếng Anh.

**`api_search(query, limit=10)`**: tìm lệnh theo từ khoá trên tóm tắt, đường dẫn, nhóm, tên tham số. Trả danh sách
gọn: phương thức, đường dẫn, tóm tắt, tham số bắt buộc, nguồn và `verified`. Lệnh `learned` chưa kiểm được ghi rõ
"learned, unverified" để model biết đó là gợi ý chưa chắc. Truyền `detail: "GET /orders/{id}"` thì trả đủ tham số và
khung body của một lệnh. Bản đồ trống thì trả một câu hướng dẫn: đọc `docs_url` bằng tool web rồi lưu lệnh bằng
`api_map_save`. Đây là thao tác đọc, chạy được ở mọi mức quyền và trong code mode.

**`api_request`**: giữ nguyên hợp đồng và mọi luật hiện có. Thêm:
- Trong ngữ cảnh `tool_result_shaper.audience() == "raw"`, kết quả trả nguyên tới `code_mode.CALL_RESULT_MAX` (3 triệu
  ký tự) thay vì cắt ở 24.000; giới hạn đọc từ mạng nâng tương ứng. Ngữ cảnh "raw" không chỉ là code mode: `javis_query`
  (`tool_result_tools.py:196`) và `result_view` của `javis_run_tool` (`mcp_hub.py:2135`) cũng đặt nó. Nâng trần cho cả
  ba là CỐ Ý: cả ba tự cất kết quả lớn vào kho kết quả và chỉ đưa model một bản xem có ref, nên không có gì tràn vào
  hội thoại. Ngoài ngữ cảnh "raw" giữ trần 24.000 như cũ.
- Gọi xong mà trả 2xx và khớp một lệnh trong bản đồ thì đánh `verified` cho lệnh đó.

**`api_map_save(connection, operations)`**: model thêm lệnh vào bản đồ (tối đa 50 lệnh mỗi lần gọi), đánh
`source: learned`. Đây là tool dựng sẵn của hub (`source_type: builtin`, như `javis_code`), KHÔNG phải tool của
connector, với `effect: write` và `required_mode: safe`. Quyết định của em, vì một bản đồ bị cài lệnh sai sẽ dẫn đường
cho model của chủ về sau:
- Bot trả lời khách không có tool này (`for_bot`), nên người lạ nhắn bot không sửa được bản đồ.
- Việc nền `suggest` không gọi được (mức `safe` trở lên mới gọi được).
- Không phải lời gọi đọc của kết nối, nên `is_plain_read` từ chối: không bị ghi vào công thức lặp lại
  (`job_recipes`) và không gọi được từ trong script.
- Ghi được kể cả khi kết nối để Chỉ đọc, vì nó không chạm nền tảng bên ngoài.
- Từ chối lệnh có giá trị trùng key hay bí mật của kết nối, từ chối đường dẫn tuyệt đối trỏ sang máy chủ khác.

### 6.4 Học bản đồ khi chưa có file máy đọc

Hai đường, dùng chung `api_map_save`:
- **Học khi dùng:** `api_search` trả trống thì model đọc tài liệu, gọi đúng lệnh cần, rồi lưu lệnh đó. Lần sau đã có.
- **Soạn trước bằng việc nền:** thẻ có nút "Để Javis soạn bản đồ". Nút chạy THẲNG một việc nền riêng, theo kiểu
  `server/scout.py`, không qua Kanban (quyết định của em). Lý do: kết nối và bản đồ dùng chung cho mọi brain, còn hàng
  Kanban thuộc một brain, và "AI tự vận hành" tắt sẵn trên brain mới nên việc sẽ nằm chờ mãi. Việc chạy bằng mô hình
  nền, mức `auto`, với chỉ dẫn: đọc các trang tài liệu từ `docs_url`, liệt kê lệnh, lưu bằng `api_map_save`, gọi thử
  vài lệnh GET để đánh `verified`. Kết quả báo về hộp thư của brain mặc định. Mỗi kết nối chỉ một việc soạn chạy cùng
  lúc.

Thẻ ghi rõ bản đồ do AI soạn và bao nhiêu lệnh đã được kiểm.

### 6.5 Code mode ghi được qua cổng

Đổi trong `code_mode._dispatch`: ngoài lời gọi qua `is_plain_read`, cho phép lời gọi **ghi** khi tool là
`api_request` của một kết nối dùng `http_api`. Mọi lời gọi ghi đi qua đúng entry đã bọc `_guard`, nên:
- kết nối phải để **Toàn quyền**, và phiên phải ở mức cho phép hành động bên ngoài (chat của chủ, việc nền `full`);
  việc nền `auto` hay `suggest` bị hub chặn như hôm nay;
- vẫn có nhật ký và đánh dấu lượt (`turn_ledger`).

Lưu ý: hub KHÔNG có giới hạn tần suất cho thẻ `http-api`. Catalog không khai `rate_limit` cho nó
(`system/mcp-catalog.json`), nên `_rate_ok` luôn cho qua (`mcp_hub.py:390-392`). Cũng không thể dùng `rate_limit` của
catalog để chặn ghi: `_rate_ok` đếm mọi lời gọi, kể cả lời đọc, nên sẽ làm hỏng việc lật trang trong script. Vì vậy
code mode tự có hai lớp chặn, chỉ đếm lời gọi ghi:
- **Trần lời gọi ghi mỗi lần chạy:** `JAVIS_CODE_MODE_MAX_WRITES`, mặc định 10, khoảng 0 tới 200; 0 là tắt ghi trong
  script. Vượt trần thì `call()` ném `ToolError`, các lời gọi đọc vẫn chạy tiếp. Cũng chỉnh được bằng
  `mcp.code_mode_max_writes` trong settings.
- **Cửa sổ trượt theo kết nối, dùng chung cho mọi lần chạy:** mặc định tối đa 30 lời gọi ghi từ script trong 10 phút
  cho mỗi kết nối (`JAVIS_CODE_MODE_WRITES_PER_10MIN`). Chặn trường hợp model gọi `javis_code` lặp lại nhiều lần trong
  một lượt để vượt trần mỗi lần chạy. Lời gọi ghi trực tiếp ngoài script không bị cửa sổ này đếm.
- **Dòng đầu kết quả tách riêng lời gọi ghi**, ví dụ `calls: shop__api_request x12; writes: POST /orders x3`, để chủ
  và model thấy script đã thay đổi gì.
- **Dừng giữa chừng phải nói thật.** Hôm nay khi script quá giờ, bị giết vì CPU hay bộ nhớ, hay sập, `_fallback` báo
  "nothing was read or changed" (`code_mode.py:220`). Khi script ghi được, câu đó sai và khiến model ghi lại lần nữa.
  Server đếm lời gọi ghi lúc chuyển đi (trước khi chờ kết quả), nên khi dừng sớm, câu trả về liệt kê các lệnh ghi đã
  xong, và lệnh ghi đang chạy dở được báo "chưa rõ kết quả, kiểm tra trên nền tảng trước khi làm lại". Câu "nothing
  was changed" chỉ còn dùng khi đúng là không có lời gọi ghi nào.
- **Nhóm có cổng duyệt** (`team_gate.HUB_MODE`): từ chối ghi trong script, vì mỗi lời gọi ghi ở đó cần chủ duyệt từng
  cái; model gọi thẳng `api_request` bên ngoài script.
- Bot trả lời khách không có code mode (giữ như hiện nay, `for_bot`).
- Cập nhật `DESCRIPTION` của `javis_code`, `CODE_MODE_HINT` trong `mcp_hub`, và tài liệu biến môi trường
  (`docs/16-cau-hinh-env.md` và bản tiếng Anh).

Các tool kết nối khác (MCP thật, plugin) trong script vẫn chỉ đọc như hôm nay (quyết định của em, xem mục 9).

### 6.6 Xác thực nâng cao

Giữ `auth_style` cho key cố định. Thêm `auth_flow`, CHỈ do gói mẫu khai (quyết định của em, xem gạch cuối mục này).
Các ô chủ cần dán đến từ `fields` của gói mẫu, nên thẻ dựng từ gói mẫu có đúng các ô đó:

| `auth_flow` | Chủ dán (ô do gói mẫu khai) | Server làm |
|---|---|---|
| `oauth2_client_credentials` | client_id, client_secret (token_url và scope do gói mẫu khai) | Đổi lấy token, giữ tới gần hạn (`expires_in` trừ 60 giây), gặp 401 thì đổi lại một lần |
| `login_token` | tên đăng nhập, mật khẩu hoặc mã | Gọi lệnh đăng nhập theo khuôn khai sẵn, lấy token theo đường dẫn JSON, gắn theo khuôn header, gặp 401 thì đăng nhập lại một lần |
| `hmac_signature` | key và secret | Ký từng request theo công thức khai báo: thuật toán, chuỗi cần ký dựng từ các phần (phương thức, đường dẫn, query đã sắp xếp, body, thời điểm), mã hoá hex hoặc base64, đặt vào header hay query |

- Token chỉ giữ trong bộ nhớ của server; không bao giờ vào bản đồ, kết quả hay nhật ký (bị che như key).
- Máy chủ lấy token phải là https và cùng origin với địa chỉ gốc, hoặc do gói mẫu khai, và thẻ hiện máy chủ đó cho
  chủ thấy trước khi dán.
- Thẻ "API tuỳ chỉnh" giữ đúng một ô key, không thêm ô cho các luồng này. Lý do: các ô chỉ cần cho một số ít nền tảng,
  mà thẻ dựng ô theo catalog cố định; làm ô hiện ra theo file OpenAPI là thêm một kiểu giao diện mới cho một ca hiếm.
  Nền tảng cần các luồng này thì làm gói mẫu. File OpenAPI khai `oauth2` kiểu `clientCredentials` thì thẻ tuỳ chỉnh
  báo "nền tảng này cần gói mẫu" (mục 6.2). Nếu sau này nhiều người cần, mới làm ô hiện theo file.

### 6.7 Gói mẫu trên Store (hồ sơ API)

Một loại nội dung gói mới: `provides.api_profiles`. Mỗi hồ sơ là DỮ LIỆU, không phải connector tự do:

```json
{
  "id": "vendor-x",
  "name": "Vendor X",
  "icon": "assets/vendor-x.png",
  "base_url": "https://api.vendor-x.com/v2",
  "auth": {"style": "Token: {key}"},
  "fields": [{"key": "api_key", "label": "API key"}],
  "map": "maps/vendor-x.openapi.json",
  "docs_url": "https://docs.vendor-x.com",
  "notes": "..."
}
```

- `packs.py` dựng hồ sơ thành một thẻ kết nối chạy trên `http_api` (transport internal do LÕI đặt, gói không khai
  transport). Nhờ vậy giữ được luật `_TRANSPORT_CAM` cho connector tự do.
- Kiểm khi cài gói: `base_url` và máy chủ lấy token phải https và không phải máy nội bộ; `id` không trùng kho gốc
  (luật hiện có); file bản đồ nằm trong gói; icon trong gói.
- Nền tảng cấp mỗi cửa hàng một địa chỉ riêng: `base_url` được có ĐÚNG MỘT chỗ trống, và chỉ ở nhãn trái nhất của
  tên máy, ví dụ `https://{shop}.vendor.vn/api`. Chỗ trống lấy từ một ô trong `fields`; giá trị chủ điền phải là một
  nhãn DNS (chữ, số, gạch ngang, không dấu chấm). Kiểm lúc cài và màn đồng ý dùng phần cố định (`*.vendor.vn`); thẻ hiện
  tên máy thật sau khi chủ điền.
- Màn đồng ý khi cài và chính thẻ hiện "Key sẽ gửi tới: <máy chủ>", vì một gói giả mạo có thể trỏ key đi chỗ khác.
- Hồ sơ không được tự khai lệnh ghi là lệnh đọc: phân quyền vẫn theo phương thức (GET đọc, còn lại cần Toàn quyền).
- Hồ sơ nằm ở kho `javis-store`, không ở lõi.

### 6.8 Giao diện thẻ

Thẻ `http-api` (và thẻ dựng từ hồ sơ) thêm:
- Một dòng trạng thái bản đồ: "Bản đồ: 312 lệnh (OpenAPI)", "Bản đồ: 18 lệnh do Javis học, 11 đã kiểm", hoặc "Chưa
  có bản đồ".
- Một dòng cách gửi key đã suy ra (nếu có) và máy chủ nhận key.
- Hai nút: "Làm mới bản đồ", "Để Javis soạn bản đồ" (chỉ hiện khi chưa có file máy đọc).
- Ô `docs_url` đổi nhãn thành "Link tài liệu hoặc file OpenAPI/Postman".
- Giải thích dài (bản đồ là gì, AI soạn có thể sai) vào nút (i).

### 6.9 Luật an toàn (gom lại)

1. Key, secret, token không bao giờ tới model, bản đồ, nhật ký; mọi giá trị bí mật bị che khỏi kết quả.
2. Key chỉ đi tới origin của địa chỉ gốc, và máy chủ lấy token đã khai; chuyển hướng sang máy chủ khác không mang key.
3. Bản đồ chỉ là gợi ý cho model. `api_request` không tin bản đồ: máy chủ, phương thức, phân quyền vẫn kiểm như cũ, nên
   bản đồ sai hay bị cài chữ lạ không mở thêm quyền nào. Chỉ chủ (chat của chủ và việc nền từ mức `auto`) thêm được
   lệnh vào bản đồ; lệnh học được mà chưa kiểm luôn được ghi rõ khi tìm.
4. Ghi trong script: chỉ qua cổng API, kết nối Toàn quyền, phiên cho phép, trần mỗi lần chạy, cửa sổ 10 phút theo kết
   nối, có nhật ký; dừng giữa chừng thì báo đúng những gì đã ghi.
5. Tải file tài liệu không kèm key (trừ khi cùng origin), có trần kích thước, không theo `$ref` ra ngoài.

## 7. Chia đợt

Mỗi đợt một PR, dùng được ngay khi xong.

| Đợt | Nội dung | Sau đợt này chủ được gì |
|---|---|---|
| 1 | Bản đồ (6.1), nhập OpenAPI/Swagger/Postman và tự suy cách gửi key (6.2), `api_search`, sửa cắt 24k trong code mode (6.3), code mode ghi qua cổng có trần (6.5), dòng trạng thái và nút "Làm mới bản đồ" trên thẻ (6.8) | Nền tảng có file máy đọc: dán key, địa chỉ gốc, link là dùng được trọn vẹn, kể cả trong script |
| 2 | `api_map_save`, học khi dùng, nút "Để Javis soạn bản đồ" (6.4) | Nền tảng chỉ có trang tài liệu cũng có bản đồ |
| 3 | Xác thực nâng cao (6.6) và hồ sơ API trên Store (6.7), kèm gói mẫu cho các nền tảng đầu tiên | Nền tảng có gói mẫu: chỉ dán key; nền tảng cần đổi token hay ký request nối được |

Thứ tự đợt 2 và 3 có thể đảo, tuỳ các nền tảng chủ cần trước. Gói mẫu cho nền tảng nào thì chốt khi bắt đầu đợt 3.

## 8. Để người làm tự quyết

- Cách chấm điểm tìm kiếm trong `api_search` (khớp từ khoá có trọng số là đủ; xem `skill_finder` hay `memory_index`
  trước khi viết mới).
- Khớp mẫu đường dẫn để đánh `verified`, cách gộp lệnh trùng giữa các nguồn.
- Chi tiết rút gọn khung body và giải `$ref`.
- Câu chữ trên thẻ (theo `design-style.md`, đi qua i18n).
- GraphQL: chưa có bản đồ riêng. API GraphQL vẫn gọi được qua `api_request`, nhưng mọi lệnh là POST nên cần Toàn
  quyền kể cả khi chỉ đọc. Ghi rõ giới hạn này trong (i) của thẻ.

## 9. Quyết định của em, chủ xem lại khi duyệt

Lượt đọc soát (2026-12-03) không để lại câu hỏi nào chỉ chủ trả lời được. Các chỗ em tự chốt, chủ sửa nếu không hợp:

1. **Ghi trong script chỉ qua cổng API**, không mở cho mọi tool kết nối. Lý do: chủ hỏi về nền tảng dùng API key; tool
   gửi tin (Zalo, mạng xã hội) gọi lặp trong một vòng có nguy cơ bị khoá tài khoản, và giới hạn tần suất của chúng
   được chỉnh cho từng lời gọi lẻ.
2. **Trần ghi:** 10 lời gọi ghi mỗi lần chạy, 30 lời gọi ghi từ script mỗi 10 phút cho mỗi kết nối (mục 6.5).
3. **Xác thực nâng cao chỉ qua gói mẫu**, thẻ tuỳ chỉnh giữ một ô key (mục 6.6).
4. **Tự suy cách gửi key chỉ cho kết nối mới**, file khai đúng một cách; kết nối cũ chỉ nhận gợi ý (mục 6.2).
5. **`api_map_save` là tool của hub, chỉ chủ dùng được**, không cho bot, không cho việc nền `suggest`, không vào công
   thức lặp lại (mục 6.3).
6. **Nút soạn bản đồ chạy thẳng việc nền** kiểu `scout.py`, không qua Kanban (mục 6.4).
7. **Nâng trần 24k cho mọi ngữ cảnh "raw"**, không chỉ code mode (mục 6.3).
8. **Gói mẫu cho phép một chỗ trống ở nhãn trái nhất của tên máy** cho nền tảng cấp mỗi cửa hàng một địa chỉ (mục 6.7).

## 10. Kiểm thử

- `tests/python/test_http_api_connector.py`: kết quả không bị cắt trong ngữ cảnh code mode, vẫn cắt ngoài code mode;
  tự suy `auth_style` từ `securitySchemes`; key không lọt vào bản đồ; tải file tài liệu không kèm key khi khác origin.
- Test mới cho bản đồ: nhập OpenAPI 3, Swagger 2, Postman 2.1 (file mẫu nhỏ trong `tests/fixtures/`), trần số lệnh,
  thứ tự ưu tiên nguồn, `$ref` vòng.
- `tests/python/test_code_mode.py`: script đọc một trang lớn qua `api_request` nhận JSON nguyên vẹn; ghi bị từ chối khi
  kết nối Chỉ đọc, chạy khi Toàn quyền, dừng ở trần mỗi lần chạy và ở cửa sổ 10 phút qua nhiều lần chạy; lời đọc không
  bị cửa sổ đếm; tool kết nối khác vẫn chỉ đọc; nhóm có cổng duyệt từ chối ghi; script quá giờ sau khi đã ghi thì câu
  trả về liệt kê lệnh đã ghi và không có câu "nothing was changed".
- `api_map_save`: không có trong bộ tool của bot, bị từ chối ở việc nền `suggest`, `is_plain_read` trả False, từ chối
  lệnh chứa key; `api_search` ghi rõ lệnh learned chưa kiểm.
- Tự suy cách gửi key: file khai hai cách thì không suy; kết nối cũ không bị đổi.
- Test cho hồ sơ API trong `packs`: từ chối `base_url` http hoặc máy nội bộ, không được khai transport, thẻ dựng ra
  chạy trên `http_api`; chỗ trống chỉ ở nhãn trái nhất, giá trị có dấu chấm bị từ chối.
- Grep `tests/` theo chuỗi mô tả cũ của `javis_code` và `CODE_MODE_HINT` trước khi đổi (có test soi nguyên văn).
