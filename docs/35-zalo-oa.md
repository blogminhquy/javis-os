# 35 - Zalo OA (Official Account)

***Tiếng Việt** · [English](en/35-zalo-oa.md)*

Từ 0.412.0 một Bot chuyên trách trả lời được hộp thư **Zalo Official Account** (trang doanh nghiệp khách bấm Quan tâm), giống bot đang trả lời trên Zalo Bot, Messenger hay Telegram: cùng Agent, cùng brain, cùng giờ trực, mọi cuộc chat vào Hộp thư, tiếp quản được khi cần người thật.

Kênh này khác hai kênh Zalo có sẵn:

- **Zalo Bot** (tài liệu 26): bot tạo trong "Zalo Bot Manager", tên phải mở đầu bằng chữ Bot. Không cần tên miền.
- **Zalo cá nhân** (tài liệu 12): chính nick Zalo của bạn, đăng nhập bằng QR.
- **Zalo OA** (tài liệu này): trang Official Account của doanh nghiệp, đi qua API chính thức OA Open API v3.

| | Zalo OA |
|---|---|
| Javis kết nối thế nào | Webhook: Zalo gọi vào Javis, **cần tên miền HTTPS** |
| Nhóm | Không, chỉ chat riêng với OA |
| File | Nhận ảnh, file, tin thoại. Gửi ảnh JPG/PNG/GIF (tối đa 1MB) và PDF, DOC, DOCX (tối đa 5MB) |
| Tin thoại | Chép thành chữ (cần một bộ nghe: gói ChatGPT, key Groq/OpenAI/Gemini hoặc bộ nghe offline) |
| Trả lời | Bằng "tin tư vấn", chỉ trong khung thời gian Zalo cho phép sau tin cuối của khách |
| Định dạng | Chữ thường: Zalo không hiện Markdown, Javis tự bỏ ký hiệu |

## 1. Tạo app trên Zalo for Developers (một lần)

1. Mở [developers.zalo.me](https://developers.zalo.me), đăng nhập bằng tài khoản quản trị OA, bấm **Tạo ứng dụng**.
2. Trong app, mục **Official Account**, liên kết OA của bạn với app.
3. Chép **App ID** và **Khóa bí mật của ứng dụng** (App secret key) ở trang Thông tin ứng dụng.

## 2. Xác thực tên miền và đặt webhook

Zalo chỉ gửi tin vào một địa chỉ HTTPS trên tên miền đã xác thực, và máy chủ Zalo phải gọi tới được địa chỉ đó từ Internet. Địa chỉ `.ts.net` của chế độ Tailscale trong Javis chỉ máy trong tailnet của bạn mở được, nên Zalo không gọi tới (form Javis có cảnh báo). Dùng tên miền riêng (Cài đặt, Tên miền) hoặc Cloudflare Tunnel.

1. Mở Javis **bằng tên miền HTTPS**, vào **Chatbot**, tab **Bot**, bấm **Thêm kênh**, chọn **Zalo OA**. Form hiện **Địa chỉ webhook** và ô **Mã xác thực tên miền Zalo**.
2. Trên Zalo, mục **Xác thực tên miền**, nhập tên miền của Javis, chọn cách xác thực bằng **file HTML**. Zalo cho tên file dạng `zalo_verifier<mã>.html`.
3. Dán tên file đó (hoặc thẻ meta Zalo đưa) vào ô của Javis, bấm **Lưu mã**. Javis bắt đầu phục vụ đúng file đó. Quay lại Zalo bấm **Xác thực**.
4. Vào mục **Webhook** của app, dán **Địa chỉ webhook** Javis hiện (dạng `https://<tên miền>/zalo-oa/webhook`), bật các sự kiện **user_send_text**, **user_send_image**, **user_send_file**, **user_send_audio**, **user_send_sticker**, **user_send_location**. Bật thêm **oa_send_text**, **oa_send_image**, **oa_send_file** để bot thấy tin và file nhân viên gửi cho khách từ app OA (xem mục dưới).
5. Bấm **Kiểm tra** rồi **Cập nhật**. Lúc này Javis chưa có OA secret key nên chưa kiểm được chữ ký, nhưng vẫn trả 200 cho lượt thử của Zalo (tin chưa ký thì bỏ, không tới bot nào), nên Zalo lưu được webhook.
6. Lưu xong, mục Webhook hiện **OA secret key** (khóa bí mật của OA). Chép lại cho bước 4 bên dưới: Javis dùng nó để kiểm chữ ký từng tin, tin không đúng chữ ký bị bỏ.

## 3. Khai báo Callback URL cho OAuth v4 (một lần)

Zalo đã chuyển việc cấp quyền OA sang **OAuth v4** (mã cấp quyền kèm PKCE). Javis làm đúng luồng đó nên bạn không phải lấy refresh token tay nữa.

1. Ở form **Thêm kênh**, **Zalo OA**, Javis hiện **Callback URL** dạng `https://<tên miền>/zalo-oa/oauth/callback`.
2. Trên developers.zalo.me, trong app, mục **Official Account**, dán địa chỉ đó vào ô **Callback URL** rồi lưu. Tên miền phải là tên miền đã xác thực ở bước 2.

## 4. Thêm tài khoản Zalo OA trong Javis

### Cách nhanh: Cấp quyền bằng Zalo (OAuth v4)

1. Ở ô Token của form **Thêm kênh**, **Zalo OA**, dán ba thứ cách nhau dấu cách:

   ```
   <App ID> <App secret key> <OA secret key>
   ```

   Muốn chắc thứ tự hai khoá ngắn thì ghi tên: `app_secret=...` và `oa_secret=...`.
2. Bấm **Cấp quyền bằng Zalo**. Một tab Zalo mở ra: chọn đúng OA, bấm **Cho phép**. Tab tự đóng.
3. Javis đổi mã cấp quyền lấy cặp access token và refresh token, đọc tên OA rồi tự lưu kênh. Không cần bấm Kiểm tra hay Lưu.
4. Vào **Chatbot**, **Bot** để tạo bot hoặc gắn bot có sẵn cho kênh này. Bot bật lên là bắt đầu trả lời khách nhắn OA.

Access token chỉ sống khoảng 25 giờ, refresh token khoảng 3 tháng và mỗi cái chỉ dùng **một lần**. Javis tự làm mới và lưu ngay cặp mới vào kho tài khoản đã mã hoá, nên bot chạy đều thì không bao giờ phải cấp quyền lại.

**Cấp quyền lại:** nếu refresh token chết (Javis tắt quá 3 tháng, hoặc bạn thu hồi quyền của app), mở **Sửa** kênh Zalo OA, bấm **Cấp quyền lại bằng Zalo**. Javis dùng khoá đã lưu, ô Token để trống cũng được. Bot đang trực tự chạy lại với cặp token mới.

### Cách cũ: dán refresh token từ API Explorer

Vẫn dùng được nếu bạn chưa khai báo Callback URL.

1. Mở **API Explorer** trên developers.zalo.me (mục Công cụ), chọn loại **OA Access Token**, đúng app và OA, bấm lấy token, cho phép app truy cập OA, chép **Refresh token**.
2. Ở ô Token, dán bốn thứ: `<App ID> <App secret key> <OA secret key> <Refresh token>`.
3. Bấm **Kiểm tra** rồi bấm **Lưu** ngay sau đó. Lúc kiểm tra, refresh token vừa dán đã bị dùng mất; cặp mới nằm chờ trong Javis khoảng 30 phút và được ghi vào tài khoản khi bạn lưu.

## 5. Khi bot im lặng

- **Bot báo thiếu OA secret key:** Javis không cho bot chạy khi thiếu khoá này, vì mọi tin sẽ bị từ chối chữ ký mà không ai biết. Sửa kênh, dán lại đủ khoá.
- **Trang Zalo báo sai redirect_uri / callback:** Callback URL trên app Zalo phải đúng y địa chỉ Javis hiện ở form (bước 3), và bạn phải mở Javis bằng chính tên miền đó.
- **"Zalo không làm mới được token":** refresh token sai, đã dùng rồi, hoặc quá 3 tháng. Mở Sửa kênh, bấm **Cấp quyền lại bằng Zalo**.
- **Lỗi -230 hoặc báo khách lâu không nhắn:** Zalo chỉ cho OA trả lời trong một khung thời gian sau tin cuối của khách. Khách nhắn lại là mở lại.
- **Lỗi -224:** gói dịch vụ của OA chưa cho dùng tính năng này qua API. Kiểm tra gói ở [oa.zalo.me](https://oa.zalo.me).
- **Bot không biết báo giá nhân viên vừa gửi:** bật các sự kiện oa_send_text, oa_send_image, oa_send_file ở mục Webhook của app. Từ đó tin nhân viên gửi từ app OA hiện trong Hộp thư (nhãn Nhân viên), và bot đọc được nội dung file: PDF, Word, Excel đọc thẳng, ảnh thì nhờ một bộ não đã kết nối có mắt (model chính, gói ChatGPT hoặc Claude Code) đọc hộ. Bot chỉ ghi nhận, không tự trả lời tin của nhân viên.
- **Bấm Kiểm tra webhook, Zalo báo lỗi 408:** máy chủ Zalo không gọi tới được Javis trong thời gian chờ. Hay gặp nhất là địa chỉ `.ts.net` (Tailscale chỉ mở trong tailnet). Thử từ chính máy chủ thì vẫn chạy, vì máy chủ nằm trong tailnet, nên đừng dựa vào lượt thử đó. Thử bằng điện thoại tắt Wi-Fi, tắt Tailscale, mở `https://<địa chỉ>/zalo-oa/webhook`: không mở được là Zalo cũng không tới được.
- **Không có tin nào tới:** kiểm tra webhook đúng địa chỉ HTTPS của Javis và đã bật sự kiện user_send_*. Zalo bỏ webhook nếu Javis không trả lời nhiều lần liền, khi đó bật lại ở trang app.

Javis không đọc lại được tin nhắn cũ của OA trước lúc nối: Hộp thư bắt đầu từ tin đầu tiên tới qua webhook.
