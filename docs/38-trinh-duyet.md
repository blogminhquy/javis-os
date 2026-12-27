# 38 - Trình duyệt

***Tiếng Việt** · [English](en/38-browser.md)*

Trang **Trình duyệt** (nhóm Năng lực, ngay sau Coding) mở một Chromium thật chạy trên máy cài Javis và hiện hình của nó ngay trong dashboard. Bạn gõ địa chỉ, bấm, gõ chữ, mở nhiều tab như một trình duyệt bình thường, từ máy tính hay điện thoại đều được.

Việc chính của trang này là **đăng nhập tài khoản rồi lưu phiên cho Javis dùng**. Javis chạy trên VPS thì đăng nhập ngay từ máy đó, nên trang web thấy đúng IP mà Javis sẽ dùng về sau và ít bắt xác minh lại hơn. Không cần cài tiện ích Cookie-Editor, không cần xuất cookie bằng tay.

## Hình ảnh là ảnh chụp, không phải tab Chrome trên máy bạn

Trình duyệt chạy trên máy cài Javis. Dashboard chỉ nhận ảnh chụp màn hình liên tục (khi trang đứng yên thì gần như không có khung hình nào) và gửi ngược lại thao tác của bạn: bấm, cuộn, gõ phím. Vì vậy:

- Hình hơi mờ hơn trang thật một chút, chữ nhỏ có thể nhoè. Trang dành cho đăng nhập và thao tác cơ bản, không dành cho xem video hay đọc lâu.
- Trang mở ra đi từ IP của máy chạy Javis, không phải IP của bạn.
- Mật khẩu bạn gõ đi qua kết nối dashboard tới máy đó. Mở dashboard qua HTTPS nếu Javis nằm trên VPS.

## Thanh công cụ

- **Quay lại, Đi tới, Tải lại** như Chrome.
- **Ô địa chỉ:** gõ tên trang (`shopee.vn`) là mở trang, gõ chữ khác là tìm trên Google. Chỉ mở được địa chỉ `http` và `https`: `file://`, `javascript:` và `chrome://` bị từ chối.
- **Ngôi sao** cuối ô địa chỉ: lưu trang đang xem làm dấu trang (trên điện thoại nằm trong nút ba chấm).
- **Chip Lưu đăng nhập:** cất phiên của trang đang xem vào trang Cookies. Trang đã có đăng nhập trong kho thì chip hiện tên đăng nhập đó.
- **Mảnh ghép:** danh sách tiện ích. Tiện ích đang bật có biểu tượng riêng cạnh đó, tối đa 4 cái (trên điện thoại nằm trong nút ba chấm).
- **Nút tải xuống:** mở bảng Tệp đã tải.
- **Nút ba chấm:** đổi giao diện trang giữa Máy tính và Điện thoại, sao chép chữ đang chọn, mở trang Cookies, xem RAM đang dùng, và Tắt trình duyệt.
- **Dải tab** ở dưới thanh công cụ, tối đa 6 tab. Trang mở cửa sổ mới (liên kết `target=_blank`, nút đăng nhập bằng Google) thì cửa sổ đó thành một tab mới.

Trang không có tiêu đề trang (từ 14/12/2026 không trang nào còn): thanh bên đã ghi Trình duyệt, nên phần chiều cao đó dành cho trang web.

**Trang mở đầu.** Tab trống (lúc mới bật, hay bấm Tab mới) hiện một ô gõ địa chỉ lớn ngay giữa, gõ xong bấm mũi tên hoặc phím Đi trên bàn phím điện thoại. Trên máy tính ô này nhận bàn phím luôn; trên điện thoại chạm vào ô mới bật bàn phím, trừ khi vừa bấm Tab mới. Địa chỉ bị từ chối thì trang mở đầu quay lại, giữ nguyên chữ đã gõ. Mỗi tab giữ chữ riêng của nó, nên tab mới luôn bắt đầu bằng ô trống. Cửa sổ trống do chính trang web mở ra (hoá đơn, bản xem trước khi in) không có trang mở đầu che lên, vì trang có thể đã viết nội dung vào đó.

Hộp thoại của trang (thông báo, xác nhận, hỏi nhập chữ, hỏi "rời trang?") hiện thành popup của Javis với đúng nội dung và nút.

## Dấu trang

- **Lưu:** bấm ngôi sao, trang được lưu ngay. Ô nhỏ hiện ra để đổi tên hoặc xếp vào thư mục, không cần thì bỏ qua.
- **Mở:** trên máy tính, dấu trang nằm thành thanh dưới ô địa chỉ, kéo để đổi thứ tự hoặc thả vào thư mục. Trên cả máy tính lẫn điện thoại, tab mới hiện sẵn các dấu trang thành ô bấm.
- **Mang từ Chrome sang:** ở Chrome, Edge, Cốc Cốc hay Firefox mở trang quản lý dấu trang, chọn Xuất dấu trang. Ở Javis mở danh sách dấu trang (mũi tên cuối thanh, hoặc nút ba chấm trên điện thoại), bấm **Nhập** rồi chọn file vừa xuất. Dấu trang đã có thì được bỏ qua.
- Xoá nhầm thì bấm **Hoàn tác** ngay trên thông báo.

Dấu trang lưu trên máy chạy Javis, dùng chung cho mọi brain và mọi thiết bị mở dashboard.

## Tiện ích

Cài được tiện ích Chrome vào trình duyệt của Javis (ví dụ uBlock Origin Lite, Bitwarden, Google Dịch):

1. Bấm mảnh ghép rồi **Mở Chrome Web Store**, tìm tiện ích và mở trang của nó. Nút **Cài vào trình duyệt Javis** hiện ngay trên trang. Cũng có thể dán link của tiện ích vào ô trong danh sách, hoặc cài từ file `.crx`, `.zip`.
2. Javis tải về, kiểm chữ ký, rồi ghi rõ tiện ích đó được quyền làm gì. Bấm **Cài** mới cài thật.
3. Tiện ích đầu tiên làm trình duyệt mở lại một lần, các tab và phiên đăng nhập giữ nguyên. Trang đang mở từ trước cần tải lại thì tiện ích mới chạy ở đó.

Trong danh sách bạn bật, tắt, cập nhật, mở cài đặt hoặc gỡ từng tiện ích. Javis không tự cập nhật tiện ích: bấm **Cập nhật** khi cần, bản mới đòi thêm quyền thì Javis hỏi lại.

Cần **Chromium bản đầy đủ** (tải khoảng 210 MB) hoặc Chrome, Edge có sẵn trên máy, vì bản nhẹ không chạy được tiện ích. Chưa có thì danh sách tiện ích hiện nút **Tải về**. Khi có tiện ích đang bật, trình duyệt dùng bản đầy đủ và tốn thêm RAM; tắt hết tiện ích thì lần bật sau quay lại bản nhẹ.

Điều nên biết:

- **Chỉ cài tiện ích bạn tin.** Nhiều tiện ích đọc và sửa được mọi trang bạn mở, kể cả trang đang đăng nhập. Javis hiện quyền cho bạn xem nhưng không kiểm tra được bên trong nó làm gì.
- Tiện ích không đọc được file trên máy, không gọi được vào Javis, và không vào được địa chỉ của chính máy chạy Javis (`localhost`, `127.0.0.1`).
- Vì vậy khi có tiện ích đang bật, bạn cũng không mở được các địa chỉ đó trong tab. Cần mở thì tắt hết tiện ích, tắt trình duyệt rồi bật lại. Địa chỉ khác trong mạng nội bộ vẫn mở bình thường.
- Còn hai ngách không chặn: địa chỉ của máy đó trong mạng nội bộ, và tên khác trỏ về `127.0.0.1` (tên miền công cộng, hoặc tên đặt trong file hosts của máy). Dịch vụ khác chạy trên máy đó vẫn nên có mật khẩu.
- Máy chạy Javis ra mạng qua một proxy đặt trên chính nó, cài bằng file PAC hoặc trong cài đặt mạng của Linux: khi có tiện ích đang bật có thể không trang nào mở được. Tắt tiện ích rồi bật lại trình duyệt là trở lại bình thường.
- Cài đặt và dữ liệu của tiện ích nằm trên đĩa của máy chạy Javis và còn nguyên sau khi tắt trình duyệt. Gỡ tiện ích là xoá luôn dữ liệu đó. Cookie của các tab vẫn chỉ nằm trong RAM.
- Không chạy được: tiện ích theo chuẩn cũ (Manifest V2), phần nào cần chương trình cài kèm trên máy, và file do tiện ích tự tải về (file bạn bấm tải trên trang web vẫn vào brain như thường).

## Đăng nhập rồi lưu vào Cookies

1. Mở trang Trình duyệt, gõ địa chỉ trang cần đăng nhập, đăng nhập như trên Chrome, kể cả mã OTP và captcha.
2. Bấm chip **Lưu đăng nhập**. Popup ghi tên miền của trang. Trang đã có đăng nhập trong kho thì có lựa chọn **Cập nhật** đăng nhập cũ hoặc **Lưu thành đăng nhập mới**. Cập nhật chỉ thay cookie của những trang bạn chọn, cookie các trang khác của đăng nhập đó giữ nguyên.
3. Đăng nhập trải qua nhiều tên miền (ví dụ đăng nhập ở `accounts.abc.com` rồi chuyển về `abc.vn`) thì mở **Các trang khác cũng lưu** và thêm tên miền kia vào.
4. Bấm **Lưu**. Đăng nhập vào trang Cookies, mã hoá như mọi đăng nhập khác. Từ đó Javis đọc trang bằng phiên này (tool `javis_login`) và theo dõi trang cần đăng nhập được.

Phiên mới bật sẵn **Cho Javis dùng** và **Cho bấm và điền form**, giống form Thêm cookie. Câu rủi ro hiện ngay trên nút Lưu, giải thích chi tiết nằm trong nút (i).

## Đăng nhập lại khi phiên hết hạn

Ở trang Cookies, mỗi thẻ có nút **Đăng nhập lại trong Trình duyệt**. Bấm thì Javis sang trang Trình duyệt, xoá cookie cũ của trang đó trong trình duyệt và mở trang kiểm tra của đăng nhập (chưa đặt trang kiểm tra thì mở tên miền đầu tiên). Đăng nhập xong bấm chip, popup đã chọn sẵn **Cập nhật** đúng đăng nhập đó.

Form **Thêm cookie** cũng có lựa chọn **Đăng nhập trong Trình duyệt** đứng đầu. Cách dán cookie từ Cookie-Editor vẫn giữ nguyên.

## Phiên đăng nhập nằm ở đâu

- Mỗi lần bật, trình duyệt chạy trong một hồ sơ riêng giống cửa sổ ẩn danh: **cookie chỉ nằm trong RAM**, không ghi ra đĩa.
- Lúc bật, Javis nạp sẵn mọi đăng nhập trong trang Cookies (mỗi tên miền một đăng nhập), kể cả đăng nhập đang tắt công tắc Cho Javis dùng, vì công tắc đó dành cho AI. Nhờ vậy gõ địa chỉ là vào thẳng trang đã đăng nhập.
- Tắt trình duyệt là mất phiên **chưa lưu**. Phiên đã gắn với một đăng nhập trong kho thì Javis lưu ngược bản mới nhất vào kho trước khi tắt, nhưng chỉ khi lần tải trang gần nhất vẫn còn đăng nhập.

## Tự tắt khi rảnh

Không ai xem trang Trình duyệt, hoặc tab dashboard bị ẩn, quá **10 phút** thì Javis tự tắt trình duyệt để trả RAM. Mở lại trang là trình duyệt bật lại trong khoảng một giây, các tab cũ hiện lại ở dạng "ngủ" (bấm vào mới tải). Chỉ một thiết bị xem được một lúc: mở trang ở thiết bị khác thì thiết bị trước hiện nút **Dùng ở đây** để lấy lại.

Để không, trình duyệt dùng khoảng 150 MB RAM. Trang thật như Shopee hay Facebook nặng hơn nhiều, ước 100 đến 250 MB mỗi tab, nên giới hạn mặc định là 6 tab. Số RAM đang dùng hiện trong nút ba chấm. Máy còn dưới 300 MB RAM trống thì Javis không bật và nói rõ lý do.

## Trên điện thoại

- Trang mở ở giao diện **Điện thoại**: trang web thấy một điện thoại, bố cục gọn theo màn hình. Đổi sang **Máy tính** trong nút ba chấm khi trang bản di động thiếu chức năng; lúc đó cả trang máy tính được thu nhỏ cho vừa màn hình.
- Chạm để bấm, vuốt để cuộn, chụm hai ngón để phóng to hình (bấm nhãn % để về 100%).
- Bàn phím không tự bật như trên app thật. Chạm vào ô nhập trên trang, nút **bàn phím** trên thanh công cụ sáng lên: bấm nó để gõ. Gõ tiếng Việt (Telex, VNI, bàn phím điện thoại) ra đúng chữ.
- Danh sách tab và menu mở thành tấm trượt từ dưới lên.

## Tệp đã tải

File tải về từ trang lưu vào brain, thư mục `attachments/browser/<ngày>/`, nên mở được ngay trong trình xem tệp của Javis và gắn vào ghi chú. Mỗi file tối đa 200 MB.

Bảng **Tệp đã tải** (nút tải xuống trên thanh công cụ) liệt kê file theo ngày, kèm nhãn **đang dùng** khi một ghi chú, dự án hay cuộc chat còn trỏ tới file đó. Ở đây bạn:

- **Mở** file hoặc **Xoá** từng file. File đang dùng thì Javis hỏi lại trước khi xoá.
- Bấm **Dọn dẹp**: chọn xoá file cũ hơn 7, 30, 90 ngày hoặc tất cả. Javis đếm trước số file và dung lượng sẽ giải phóng rồi mới hỏi bạn xác nhận. File đang dùng luôn được giữ, kể cả khi chọn Tất cả: muốn xoá thì xoá riêng từng file. Bấm xoá thì Javis chỉ xoá đúng những file đã hiện trong bản xem trước: file tải về sau đó vẫn được giữ.
- Bật **Tự dọn file cũ hơn 30 ngày** nếu muốn Javis tự dọn mỗi ngày (mặc định tắt).

Thư mục này không bị bộ dọn ảnh tự động của Javis đụng tới: file tải về chỉ mất khi bạn xoá hoặc bật tự dọn.

## An toàn

- Trang Trình duyệt đòi **đăng nhập dashboard thật**, giống trang Cookies và Terminal. Token API, kể cả token toàn quyền, không mở được, không xem được hình và không lưu được đăng nhập.
- **AI không điều khiển trình duyệt này.** Đây là trình duyệt của riêng bạn. AI vẫn dùng trình duyệt Playwright riêng của nó (trang Ứng dụng) và chỉ lấy phiên đăng nhập qua trang Cookies.
- Trang web mở trong đó không gọi được vào chính Javis (cổng của Javis trên máy) hay dịch vụ thông tin của máy chủ đám mây (`169.254.169.254` và tương tự). Các cổng khác trong mạng nội bộ vẫn mở bình thường (có tiện ích đang bật thì chặt hơn, xem mục Tiện ích).
- Không lưu mật khẩu, không đồng bộ tài khoản Google. Tiện ích chỉ có khi bạn tự cài (mục Tiện ích).

## Cài trình duyệt

Javis dùng theo thứ tự: đường dẫn trong biến `JAVIS_BROWSER_PATH`, bản Chromium đã tải ở trang Công cụ (bản headless shell nhẹ hơn được ưu tiên), rồi Chrome hoặc Edge có sẵn trên máy. Có tiện ích đang bật thì bản đầy đủ được ưu tiên. Chưa có cái nào thì trang hiện nút sang trang Công cụ để tải Chromium.

## Cấu hình

| Biến | Nghĩa | Mặc định |
|---|---|---|
| `JAVIS_BROWSER` | `0` tắt hẳn trang Trình duyệt trên máy này | Bật |
| `JAVIS_BROWSER_PATH` | Đường dẫn tới Chromium, Chrome hoặc Edge muốn dùng | Tự tìm |
| `JAVIS_BROWSER_IDLE_MIN` | Số phút không ai xem thì tự tắt | `10` |
| `JAVIS_BROWSER_MAX_TABS` | Số tab tối đa | `6` |
| `JAVIS_BROWSER_MAX_DOWNLOAD_MB` | Cỡ tối đa một file tải về | `200` |
| `JAVIS_BROWSER_SEARCH` | Địa chỉ tìm kiếm, `%s` là chỗ điền chữ | Google |

## Chi tiết kỹ thuật

Javis chạy Chromium không cửa sổ và điều khiển nó qua Chrome DevTools Protocol bằng đường ống (`--remote-debugging-pipe`): trên Linux và macOS không mở cổng mạng nào. Trên Windows thì dùng một cổng ở `127.0.0.1`, trang mở trong trình duyệt không gọi được vào cổng đó, và trình duyệt nằm trong một Job object của Windows: Javis tắt kiểu gì, kể cả bị treo hay bị tắt từ Task Manager, trình duyệt cũng tắt theo. Hình lấy bằng `Page.startScreencast` (JPEG). Javis đo độ trễ và tốc độ đường truyền tới dashboard rồi gửi khung hình vừa đúng sức đường truyền đó: khung mới nhất đứng chờ, khung cũ bị bỏ, và khi trang đang chuyển động trên mạng chậm thì khung nhẹ hơn. Cuộn và rê chuột được gộp lại trước khi gửi, nên dừng tay là trang dừng. Gõ chữ đi qua một ô nhập ẩn: mỗi lần ô đó đổi, dashboard tính số ký tự cần xoá và chữ cần chèn, nên bộ gõ tiếng Việt và bàn phím điện thoại sửa chữ giữa chừng vẫn ra đúng.

Mã nguồn: `server/browser_panel.py` (vòng đời trình duyệt, tab, hình, thao tác, nạp và lưu đăng nhập), `server/browser_stream.py` (nhịp gửi hình và gộp thao tác), `server/browser_bookmarks.py` (dấu trang), `server/browser_extensions.py` và `server/browser_ext_host.py` (tiện ích), `server/cdp_client.py` (kết nối DevTools), `server/browser_downloads.py` (tệp đã tải, dọn dẹp), `server/routes/browser.py` (WebSocket `/ws/browser` và các route `/browser/...`), trang `dashboard/browser-panel.js`, `dashboard/browser-marks.js`, `dashboard/browser-exts.js` và `dashboard/browser-panel.css`. Đặc tả: `docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt`.
