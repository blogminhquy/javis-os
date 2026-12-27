# 31 - Messenger (Fanpage Facebook)

***Tiếng Việt** · [English](en/31-messenger.md)*

Từ 0.134.0 một Bot chuyên trách trả lời được hộp thư Fanpage Facebook, giống như bot đang trả lời trên Zalo hay Telegram: cùng Agent, cùng brain, cùng giờ trực, mọi cuộc chat vào Hộp thư, tiếp quản được khi cần người thật.

| | Messenger |
|---|---|
| Javis kết nối thế nào | Webhook: Meta gọi vào Javis, **cần tên miền HTTPS** |
| Nhóm | Không, chỉ chat riêng với Page |
| File | Ảnh và tài liệu, cả hai chiều. Bot gửi nhiều ảnh liền nhau thì khách nhận một album |
| Tin thoại | Chép thành chữ (cần một bộ nghe: gói ChatGPT, key Groq/OpenAI/Gemini hoặc bộ nghe offline) |
| Trả lời | Chỉ trong 24 giờ kể từ tin cuối của khách |
| Định dạng | Chữ thường: Messenger không hiện Markdown, Javis tự bỏ ký hiệu |
| Bình luận Fanpage | Có (từ 0.434.0): mỗi bình luận gốc là một hội thoại trong Hộp thư |

## Cách nhanh nhất: nút Đăng nhập Facebook (từ 0.434.0)

Không cần Graph API Explorer, không cần chép Page ID hay token. Làm lần đầu và muốn xem từng cú bấm trên trang Meta: [Nối Messenger từng bước](31-messenger-tung-buoc.md).

1. Trên [developers.facebook.com/apps](https://developers.facebook.com/apps), tạo app có trường hợp sử dụng Messenger và thêm bốn quyền `pages_read_engagement`, `pages_read_user_content`, `pages_manage_engagement`, `pages_manage_posts` (một lần).
2. Mở Javis bằng tên miền HTTPS, vào **Ứng dụng**, thẻ **Facebook Messenger**, bấm **Kết nối**. Form hiện sẵn hai địa chỉ kèm nút **Chép**:
   - **Địa chỉ quay về**: dán vào ô **Valid OAuth Redirect URIs** trong cài đặt **Facebook Login** của app (chưa có Facebook Login thì thêm sản phẩm đó trước).
   - **Link chính sách quyền riêng tư**: Javis tự phục vụ trang này. Dán vào **Cài đặt ứng dụng, Thông tin cơ bản**, ô Chính sách quyền riêng tư và ô Hướng dẫn xoá dữ liệu.
3. Dán **App ID** và **App secret**, chọn cách xử lý bình luận, bấm **Đăng nhập Facebook**. Một tab Facebook mở ra: đăng nhập, tick các Fanpage, đồng ý các quyền.
4. Quay lại tab Javis: danh sách Fanpage hiện ra, tick Trang muốn nối, bấm **Kết nối các Trang đã chọn**. Javis tự lấy token Trang không hết hạn, khai webhook, gắn Trang vào app và hiện bảng kiểm tra cho từng Trang.
5. Vào **Chatbot**, **Bot**, tick kênh vừa nối vào một bot và bật bot. Chưa có bot thì Javis chưa nhận tin.
6. Chuyển app sang chế độ **Live** (mục 4), rồi thử bằng một nick Facebook không có vai trò trong app.

## Đăng bài lên Fanpage (từ 0.438.0)

Cùng một lần nối ở thẻ Facebook Messenger, Javis đăng được bài lên Trang: chữ, ảnh, album, video, sửa và xoá bài. Nhắn Javis "đăng bài này lên Fanpage" để đăng ngay, hoặc "8 giờ sáng mỗi ngày đăng một bài" để đặt lịch. Cần quyền `pages_manage_posts` (nút Đăng nhập Facebook tự xin; app phải thêm quyền này trước, xem [hướng dẫn từng bước](31-messenger-tung-buoc.md)). Trang nối trước bản 0.438.0 thì Đăng nhập Facebook lại một lần. Bảng kiểm tra có dòng **Đăng bài lên Trang** báo còn thiếu quyền hay không. Kho cài đặt đã gỡ thẻ Facebook Trang; máy đã cài thẻ đó vẫn dùng như cũ.

## Instagram và số liệu bài viết (mặc định, từ 29/11/2026)

Nút **Đăng nhập Facebook** nay xin luôn quyền Instagram và quyền đọc số liệu, không còn ô tick nào. Nối xong, Javis đọc được:

- **Bài Facebook của Trang:** lượt share, số bình luận, số cảm xúc (like, thả tim...). Hỏi Javis "bài nào tuần này nhiều share nhất".
- **Bài Instagram của Trang:** like, bình luận, **lượt lưu**, lượt share, lượt tiếp cận, lượt xem.
- **Số liệu Trang:** lượt xem, người xem, tương tác, lượt theo dõi theo ngày, tuần, 28 ngày.

Facebook không cho đọc lượt lưu của bài Trang qua API, nên lượt lưu chỉ có ở bài Instagram.

App Meta phải có sẵn các quyền này, nếu chưa thì Facebook báo `Invalid Scopes` và từ chối cả lần đăng nhập. Cách thêm (một lần), ở developers.facebook.com, app của bạn, mục **Use cases**:

1. Dòng **Manage everything on your Page**, bấm **Customize**, tìm `read_insights` và bấm **Add**.
2. Thêm trường hợp sử dụng Instagram (**Manage messaging & content on Instagram**), bấm **Customize**, **Add** đủ `instagram_basic`, `instagram_manage_messages`, `instagram_manage_comments`, `instagram_manage_insights`.
3. Instagram phải là tài khoản chuyên nghiệp (doanh nghiệp hoặc nhà sáng tạo) đã gắn vào Trang.

Chưa kịp thêm quyền, hoặc không dùng Instagram: lúc đang chờ đăng nhập, bấm **Chỉ Messenger** ngay dưới nút. Javis đăng nhập lại chỉ với quyền của Trang; tin nhắn, bình luận và đăng bài vẫn chạy, chỉ thiếu Instagram và số liệu.

Trang đã nối từ trước thì bấm **Đổi token** và đăng nhập lại một lần. Bảng kiểm tra có dòng **Đọc số liệu bài viết** và dòng Instagram báo token Trang đã đủ quyền chưa.

## Bình luận Fanpage (từ 0.434.0)

Giống cách Pancake hiển thị: **mỗi bình luận gốc dưới bài viết là một hội thoại riêng** trong Hộp thư, các trả lời bên dưới bình luận đó (của khách khác, hay của Page) gom chung vào hội thoại ấy. Bạn gõ trả lời trong Hộp thư thì câu đó hiện **công khai ngay dưới bình luận gốc** trên Facebook. Ảnh gửi kèm được, file khác thì không (bình luận chỉ nhận ảnh).

Từ 30/11/2026, cũng giống Pancake:

- **Hội thoại mang tên khách** đã viết bình luận gốc (bài viết vẫn hiện ở thẻ trên đầu cuộc chat). Bạn tự đổi tên thì giữ tên bạn đặt. Facebook không gửi kèm tên thì Javis tự đọc tên người bình luận bằng quyền của Trang.
- **Mỗi bình luận hiện tên người viết**, và dưới mỗi bình luận có hai nút:
  - **Trả lời**: ô nhập ghi rõ đang trả lời ai, câu gửi đi nằm ngay dưới đúng bình luận đó. Instagram chỉ cho trả lời dưới bình luận gốc nên Javis gắn `@tên` của người đó vào đầu câu.
  - **Nhắn riêng**: mở chat Messenger (hoặc tin nhắn Instagram) riêng với người đó, tách hẳn khỏi hội thoại bình luận. Chưa có chat riêng thì khung chat vẫn chuyển sang chat riêng với người đó, ghi rõ **chưa nhắn riêng** (cả bạn lẫn A.I.), kèm ô gõ tin đầu tiên; mũi tên ở đầu khung đưa bạn về bình luận. Gửi xong là mở luôn chat riêng vừa tạo. Một khách vừa bình luận vừa nhắn riêng thì có hai hội thoại: một cho bình luận, một cho tin nhắn riêng.

Mỗi Fanpage chọn một trong ba cách, ở form kết nối hoặc trong danh sách Fanpage đã nối:

- **Hiện ở Hộp thư, bạn trả lời** (mặc định): bình luận vào Hộp thư, bot không tự trả lời. Bấm nhờ bot soạn câu trả lời vẫn được như mọi hội thoại khác.
- **Bot tự trả lời công khai**: bot trả lời như tin nhắn, nhưng được dặn rằng câu trả lời ai cũng đọc được nên ngắn gọn, không nêu thông tin riêng, cần thì mời khách nhắn tin cho Page. Bot không tự nhắn riêng được, nên cũng được dặn không bao giờ nói là đã nhắn riêng hay đã gửi gì qua Messenger.
- **Tắt**: bỏ qua bình luận.

Bình luận cần thêm quyền `pages_read_user_content` và `pages_manage_engagement` (nút Đăng nhập Facebook tự xin). Bảng kiểm tra có dòng **Nhận bình luận Trang**: vàng là còn thiếu quyền hoặc Trang chưa gửi bình luận sang Javis, bấm Đăng nhập Facebook lại rồi **Sửa tự động**. Thiếu quyền bình luận thì tin nhắn Messenger vẫn chạy bình thường.

## Cách dán token (từ 0.311.0)

Phần dễ sai nhất khi tự làm là token: dán token người dùng thay vì token Trang (lỗi 100, lỗi 210), token ngắn hạn chết sau một giờ, hoặc webhook lưu mà chưa tick `messages` nên bot im lặng. Thẻ này làm hộ các bước đó.

1. Trên Meta, tạo app có trường hợp sử dụng Messenger và kết nối Trang (bước 1.1 đến 1.3 bên dưới, chưa cần bấm Generate).
2. Mở [Graph API Explorer](https://developers.facebook.com/tools/explorer), chọn đúng app, thêm quyền `pages_show_list`, `pages_messaging`, `pages_manage_metadata`, `pages_read_engagement`, bấm **Generate Access Token** và tick đúng Trang. Chép chuỗi `EAA...`.
3. Mở Javis bằng tên miền HTTPS, vào **Ứng dụng**, thẻ **Facebook Messenger**, bấm **Kết nối**, rồi bấm **Dán token thay vì đăng nhập**. Dán App ID, App secret, Page ID và token vừa chép, bấm **Kết nối và kiểm tra**.
4. Javis đổi sang token Trang không hết hạn, khai webhook của app với `messages`, `messaging_postbacks` và `message_echoes` (để bot thấy file nhân viên gửi từ hộp thư Trang), gắn Trang vào app, lưu kênh rồi hiện bảng kiểm tra từng dòng xanh hoặc đỏ kèm cách sửa.
5. Vào **Chatbot**, **Bot** để tạo bot cho kênh vừa nối (mục 3).

Brain nào cũng thấy đủ các Trang đã nối trên thẻ này. Mỗi Trang đã nối có nút **Kiểm tra**, **Sửa tự động** (khai lại webhook và gắn lại Trang) và **Đổi token**. Bộ não nào cũng gọi được tool `messenger_check` và `messenger_repair` khi bot im lặng. Muốn Javis nhắn khách từ khung chat ("trả lời chị Lan là còn size M"), bộ não dùng `inbox_find` để tìm cuộc chat và `inbox_reply` để gửi, đi đúng Page hoặc Instagram của cuộc đó. `inbox_reply` gửi được cả ảnh, file có sẵn trong brain ("gửi chị Lan bảng giá trong attachments"). Messenger chỉ nhận tin trong 24 giờ kể từ tin cuối của khách. Xác minh doanh nghiệp và nộp duyệt `pages_messaging` (mục 4) vẫn làm trên trang Meta.

Cách làm tay bên dưới vẫn dùng được.

## 1. Tạo app Meta (một lần)

1. Mở [developers.facebook.com/apps](https://developers.facebook.com/apps), bấm **Create app**. Chọn mục đích nhắn tin với khách trên Messenger, gắn với Business portfolio của bạn.
2. Trong app, vào **Messenger → Messenger API settings**.
3. Mục **Generate access tokens**: bấm **Connect** (hoặc **Add Page**), chọn Fanpage, rồi bấm **Generate** để lấy **Page access token**. Chép lại.
4. Vào **App settings → Basic**, bấm **Show** ở **App secret**. Chép lại.
5. Lấy **Page ID**: hiện ngay cạnh tên Page ở bước 3, hoặc ở mục Giới thiệu → Minh bạch trang của Fanpage.

## 2. Thêm tài khoản Messenger trong Javis

> Đã nối Fanpage ở thẻ Facebook Messenger trang Ứng dụng thì **bỏ qua mục này**: Trang đó đã có sẵn trong danh sách kênh, sang thẳng mục 3. Thẻ đó cũng hiện Địa chỉ webhook và Mã xác minh nếu bạn cần dán tay.

1. Mở Javis **bằng tên miền HTTPS** (không phải localhost hay IP), vào trang **Chatbot**, tab **Bot**, bấm **Thêm kênh**, chọn **Messenger**.
2. Form hiện **Địa chỉ webhook** và **Mã xác minh**. Quay lại app Meta, mục **Configure webhooks** của Messenger: dán hai thứ này vào Callback URL và Verify token, bấm **Verify and save**. Tick ba trường **messages**, **messaging_postbacks** và **message_echoes**.
3. Về Javis, dán vào ô token ba thứ cách nhau dấu cách: `Page ID`, `Page access token`, `App secret`. Bấm **Kiểm tra** (Javis hỏi Meta tên Page), rồi **Lưu**.

## 3. Gắn bot

- **Dùng lại bot đang trực Zalo:** mở bot đó ở trang Chatbot, bấm **Sửa**, tick thêm tài khoản Messenger vừa tạo, **Lưu**. Bot trả lời cả Zalo lẫn Messenger bằng cùng một Agent và cùng giờ trực.
- **Hoặc tạo bot mới** chỉ cho Messenger.

Bật bot. Lúc bật, Javis tự đăng ký Page với webhook của app (bạn không phải làm bước này tay); lỗi gì thì thẻ bot báo bằng lời. Nếu token thiếu quyền để tự đăng ký, bot vẫn chạy và thẻ bot nhắc bạn gắn tay một lần: app Meta, Messenger, Webhooks, **Add Subscriptions** cho Page.

## 4. Thử, rồi mở cho mọi người

- Khi app còn ở chế độ phát triển, **chỉ người có vai trò trong app** (admin, developer, tester) nhận được trả lời. Thử bằng chính tài khoản Facebook của bạn: nhắn cho Page một câu.
- Để bot trả lời **mọi người**, chuyển app sang chế độ **Live**. Meta đòi một link chính sách quyền riêng tư: dùng **Link chính sách quyền riêng tư** Javis hiện ở form kết nối.
- Theo tài liệu của Meta, app chỉ nhắn tin cho **Fanpage của chính bạn** thì không cần App Review. Một số người vẫn gặp lỗi khi bot trả lời người lạ dù app đã Live, nên hãy thử bằng **một nick Facebook không có vai trò gì trong app**. Nếu Meta vẫn chặn, nộp **App Review** cho quyền **pages_messaging** (thường kèm xác minh doanh nghiệp), mẫu hồ sơ ở [hướng dẫn từng bước, mục 5.3](31-messenger-tung-buoc.md).
- **Dấu hiệu app chưa có quyền nâng cao:** Hộp thư chỉ có tin "Nhân viên" (tin Page tự trả lời, tin chào, tin nhân viên gõ tay), tên khách hiện thành dãy số, còn tin của người có vai trò trong app hoặc Page thì vẫn về. Khi đó Meta **không gửi tin của khách thường về Javis**, kể cả khi app đã Live (báo cáo ngày 24/11/2026). Javis không sửa được việc này từ phía mình: cần xin **Advanced Access** cho `pages_messaging`.

## Lỗi hay gặp

| Javis báo | Nghĩa là | Cách sửa |
|---|---|---|
| quá 24 giờ kể từ tin cuối | Khách nhắn đã hơn một ngày | Chờ khách nhắn lại, hoặc trả lời từ Meta Business Suite |
| app chưa có quyền nhắn tin cho người ngoài (200) | App còn ở chế độ phát triển, hoặc Meta đòi App Review | Chuyển app sang Live (mục 4); vẫn bị thì nộp xét duyệt pages_messaging |
| Facebook báo URL bị chặn khi đăng nhập | Chưa dán Địa chỉ quay về vào app | Chép Địa chỉ quay về ở form, dán vào Valid OAuth Redirect URIs của Facebook Login |
| app chưa có quyền trả lời bình luận | Thiếu quyền pages_manage_engagement | Bấm Đăng nhập Facebook lại, đồng ý đủ quyền |
| Page access token hết hạn hoặc sai (190) | Token tạm hoặc đã bị thu hồi | Tạo lại token ở bước 1.3, dán lại vào tài khoản kênh |
| Javis chưa tự gắn được Page vào webhook | Token thiếu quyền pages_manage_metadata | Bot vẫn chạy nếu Page đã gắn tay; chưa thì bấm Add Subscriptions cho Page ở Messenger, Webhooks, hoặc tạo lại token khi đang là quản trị viên Page |
| App secret không khớp với app đã tạo Page access token | Chép App secret của app khác | Lấy lại App secret ở App settings, Basic của đúng app đã tạo token. Sai secret thì Meta gửi tin tới mà Javis không tin được chữ ký, nên Javis chặn ngay từ lúc lưu |
| Meta báo không verify được webhook | Callback URL không phải HTTPS, hoặc sai mã | Mở Javis bằng tên miền HTTPS rồi lấy lại địa chỉ ở form |
