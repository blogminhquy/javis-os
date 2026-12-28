# Phong cách thiết kế Javis: đọc trước khi làm giao diện

Chủ dự án chốt 15/11/2026: gom các luật thiết kế đã chốt vào một file để phiên sau làm theo, không phải nhắc lại. File
này gom các luật rút từ 2.028 commit (28/06 đến 15/11/2026), `CHANGELOG.md`, chú thích trong mã và các lần sửa giao
diện tháng 10-11/2026. Phần chung áp cho mọi thứ làm ngoài Javis (trang web, giao diện khác).

Luật mới ghi vào đúng mục, kèm ngày, viết bằng lời của mình. Không trích lời chủ (`docs/quy-uoc-dev.md`, mục "Không
trích lời chủ repo").

Áp cho: dashboard (`dashboard/`), trang HTML của gói trong kho `javis-store`, và mọi trang HTML làm cho chủ xem. Luật
cứng đã có test thì vẫn nằm ở `docs/quy-uoc-dev.md`; file này dẫn sang chứ không chép lại.

Gặp hai luật ngược nhau: cái có ngày mới hơn thắng (xem mục 11).

---

## 0. Kiểm trước khi gửi

Chạy hết danh sách này trước khi báo xong một việc có giao diện:

1. **Màn mới hoặc thiết kế lại:** đã có bản HTML cho chủ duyệt chưa? Bản đó dựng từ HTML đang có của Javis, không vẽ
   lại từ đầu. Chỉ bỏ bước này khi chủ bảo làm thẳng.
2. **Chụp ảnh thật:** khổ điện thoại 390px và máy tính, giao diện sáng và tối. Không tràn ngang, không chữ nào bị cắt,
   bị đè, hay nằm chồng lên ảnh.
3. **Cỡ:** chữ để đọc từ 16px; ô nhập 16px (iPhone không tự phóng to); vùng bấm từ 44px.
4. **Gọn:** không lặp tiêu đề trang; câu giải thích dài hơn khoảng 100 ký tự nằm trong nút (i).
5. **Thẳng hàng:** một mép trái chung, khoảng cách đều, không có gì dính vào nhau.
6. **Nhấn:** chỉ in đậm thứ quan trọng; icon đủ nghĩa thì bỏ chữ.
7. **Icon:** dùng Lucide; không emoji (trừ 6 emoji thả cảm xúc); logo hãng phải là logo thật.
8. **Chữ:** đi qua `t("...")` hoặc `localefmt.chu(...)`; không có ký tự gạch ngang dài.
9. **Đồng bộ:** đổi khung chat thì áp cho mọi màn có khung chat, trong cùng PR.
10. **Không làm mất gì:** sửa chỗ này mà không xoá nút, icon, chức năng đang có ở chỗ khác.

---

## 1. Gu chung

- **Gọn và tiết kiệm chỗ** (01/11). Cái gì không cần thì bỏ: nút làm xong khi
  đã có dấu tích, nút loa, nút like, chuông, chỉ số thừa, dòng ghi chú.
- **Vuông vức, đều nhau, thẳng hàng** (04/11). Bố cục gọn, các khối thẳng mép và đều nhau, dễ nhìn. Lỗi hay gặp là
  mỗi thứ đặt lệch một nơi.
- **Ít chạm.** Việc chính xong trong tối đa 3 lần chạm. Popup thay cho mở trang mới, kéo thả thay cho nhiều nút.
- **Học app người ta đã quen,** không tự nghĩ kiểu lạ:
  - app Claude: khung chat, chip và bảng chọn model, gợi ý câu trả lời bấm Tab;
  - Zalo: nhắn tin, thả cảm xúc;
  - Facebook: bình luận mở popup, ảnh bìa;
  - Skool: phần đầu trang cộng đồng;
  - mặt đồng hồ gốc của Garmin: độ mượt.
- **Trong Javis, trang Nhiệm vụ là mẫu phong cách.** Webhook, Link chia sẻ, GitHub, Models đều được làm lại theo phong
  cách trang Nhiệm vụ.
- **Đẹp, hiện đại, mượt.** Font hiện đại, nét không răng cưa, icon không méo. Icon nào đang đẹp thì giữ khi sửa chỗ
  khác (09/11).
- **Dùng hết bề ngang** khi màn rộng (câu trả lời tới 100ch), nhưng không để lỏng lẻo hay phải cuộn ngang.
- **Sáng và rõ** hơn kiểu ấm, giấy cũ (09/11).

## 2. Chữ

- **Font:** dashboard dùng Be Vietnam Pro, tự host ở `dashboard/fonts/`, khai trong `--font` của `style.css`. Montserrat
  chỉ dùng cho chữ thương hiệu "JAVIS OS". Mọi nút, ô nhập dùng font của app, không để trình duyệt tự chọn.
- **Cỡ để đọc:** 16px là mức dưới (chữ chat, thẻ, nút, mọi thứ trên điện thoại). Khung chat 16px, giãn dòng 1.75. Trang
  của gói dùng 17px cho thân bài.
- **Ngoại lệ, chữ phụ ở chỗ hẹp được nhỏ hơn:** thanh bên, menu thư mục, cột việc, nhãn Node/Link được 12-14px. 16px ở mấy
  chỗ đó đã bị sửa vì quá to (22/09, 16/10, 26/10). Đừng ép 16px vào chỗ chật.
- **Độ rộng dòng:** câu trả lời tới 100ch.
- **In đậm** chỉ cho việc quan trọng hoặc quá hạn: in đậm tràn lan thì không còn gì nổi lên (04/11).
- **Số:** có dấu tách nghìn, chỉ viết "K" từ 10k trở lên, viết gọn ("3,8 ngày").
- **Chữ phải hiện trọn:** không cắt mất tên, không đè lên ảnh, không chữ chèn lên ảnh bìa che mất tên.

## 3. Điện thoại là chính

Chủ thử trên iPhone, iPad và app thêm vào màn hình chính, thường gửi ảnh chụp.

- **Khổ điện thoại:** từ 860px trở xuống, thanh bên thành ngăn kéo, một cột. Không xếp hai hàng hai ô: trên điện
  thoại rất khó nhìn (15/09).
- **Chọn, xem thêm, (i):** trên máy tính là popup mở sát ngay chỗ bấm; trên điện thoại là bảng kéo từ dưới lên. Riêng
  trang Models dùng bảng kéo lên ở mọi màn (05/11).
- **Không có gì chỉ hiện khi rê chuột.** Điện thoại dùng nút luôn hiện, menu "..." hoặc nhấn giữ.
- **Kéo thả để sắp xếp,** điện thoại thì nhấn giữ rồi kéo. Không dùng mũi tên lên xuống (05/11).
- **Kỹ thuật:**
  - vùng bấm 44px;
  - ô nhập 16px;
  - chừa vùng an toàn `env(safe-area-inset-*)`;
  - chiều cao màn hình dùng `100dvh`;
  - không cuộn ngang;
  - bàn phím mở thì không che ô nhập.
- **Luôn có đường thoát:** nút đóng; nút Back đóng ảnh, PDF, popup. Nút nổi không được che dòng cuối.
- **Điện thoại theo máy tính** nếu được (09/11). Chỉ ẩn trên điện thoại thứ thật sự thừa ở đó, và ẩn ở điện thoại thì
  không kéo theo ẩn ở máy tính.
- **Khung chọn ở khung chat (22/11, thay luật 11/11):** trên điện thoại model, mức suy nghĩ và vòng hạn mức là 3 nút riêng
  như máy tính, chữ 13px cho hiện trọn tên: điện thoại đủ chỗ cho 3 nút, chữ nhỏ hơn một chút để hiện thêm thông tin.
  Bấm nút nào thì bảng kéo lên chỉ chứa phần của nút đó. Trong bảng chữ 15px (ô tìm vẫn 16px).
- **Khung chat kiểu Claude (21/11, sửa 22/11):** trên máy tính trong khung chỉ một hàng, nút +, ô chữ, ghi âm và gửi,
  chữ bắt đầu ngang hàng và cùng một tâm với các nút. Trên điện thoại hai dòng: ô chữ trọn dòng trên, dưới nó nút +
  bên trái, ghi âm và gửi bên phải, vì chữ gợi ý chung hàng với các nút thì quá chật. Áp cho cả chat chính, Nhóm và Hội
  thoại. Dưới khung, ngoài viền: model, mức suy nghĩ, vòng hạn mức bên phải.
- **Thư mục và repo ở khay trên khung chat (22/11, thay luật 21/11):** đặt phía trên khung cho dễ nhìn trên điện
  thoại, theo mẫu app Claude. Thư mục đang ghim và repo nằm trong một khay xám dính
  trên mép khung, hẹp hơn khung một chút, bo hai góc trên; chưa ghim gì thì khay ẩn. Khay có hàng riêng nên trên điện
  thoại ghim cả hai vẫn hiện đủ tên (bỏ kiểu chỉ còn icon của 21/11), tên dài thì cắt "…", nút X luôn còn. Trang Nhóm
  vốn để chip thư mục, repo ngay trên ô nhập nên giữ nguyên.
- **Viên ghim dưới khung chat có nút X (21/11):** bỏ ghim phải có nút X rõ ràng, ở khung chat lẫn trong bảng
  chọn. Viên thư mục và viên repo là một nhóm: tên mở bảng chọn, nút X ở cuối bỏ ghim trong một lần chạm. Nút X luôn
  hiện (nền tròn nhạt), không chờ rê chuột, kể cả khi hai viên chỉ còn icon. Trang Nhóm theo cùng kiểu.
- **Đầu khung chat trên điện thoại là hai hàng** (27/12), giống nhau ở trang Trò chuyện, Coding và Cộng sự: hàng trên là
  các nút, chip thư mục nằm ở mép phải; hàng dưới bên trái là tên (tên đoạn chat, hoặc ảnh và tên cộng sự), bên phải là
  nút mục lục. Trước đó trang Trò chuyện dồn hết vào một hàng nên ở màn 360px tên chỉ còn chừng 40px. Kiểu nút nằm một
  chỗ trong `console.css` ("Phone chat top bar").
- **Nút mục lục "≡ n/m" không đè lên tin nhắn** (30/11, sửa 27/12): trên điện thoại nó đứng cuối hàng tên, ở màn Javis
  thì cạnh nút phóng to, và có từ câu hỏi đầu tiên. Màn có khung chat mới thì chừa chỗ cho nó ở hàng tên
  (`chat-marks.js`, `choNut`).
- **Nút cài app:** luôn có nút "Cài lên điện thoại" trong menu; đã cài thì ẩn đi.

## 4. Màu, sáng và tối

- **Giao diện sáng là mặc định** ở mọi giờ, bỏ mặc định tối (05/11). Tối và tự động theo giờ chỉ là
  lựa chọn của người dùng (`localStorage["javis.theme"]`, `dashboard/theme.js`).
- **Màu chỉ lấy từ biến của `dashboard/style.css`,** không viết mã màu trần (`tests/python/test_theme_tokens.py`). Màu
  chính:
  - cam nhấn `--accent`: #e85d1f khi sáng, #ff7a3c khi tối;
  - nền cam đặc dưới chữ trắng `--accent-solid`: #c2410c khi sáng. Đây là màu của nút chính toàn app (`.s-btn`, 13/12);
  - tím phụ `--accent2`: không dùng cho nút chính, chỉ mang nghĩa AI trong hòm thư và tin từ Javis.
- **Nút phải thấy rõ:** có viền, đạt chuẩn tương phản AA, không mờ (25/10). Nút đứng cạnh ô nhập cao bằng
  ô đó (`--ctl-h`).
- **Màu theo trạng thái:**
  - đỏ: cần bạn;
  - xanh dương: đang làm;
  - xanh lá: xong;
  - vàng hổ phách: model dự phòng đang thay.
- **Trạng thái cộng sự là vòng quanh ảnh** (02/12, chỉnh 03/12): vòng báo khung CHAT nào đang bận, không báo việc chạy
  ngầm. Xanh dương quay khi cộng sự đang trả lời trong chat (đứng yên khi máy tắt hiệu ứng), xanh lá khi đã trả lời mà
  chủ chưa xem, đỏ khi cần duyệt. Việc nền đang chạy, đang chờ hay đã xong không tô màu. Cộng sự đang trả lời lên khối
  "Đang chạy" ngay dưới Javis Core. Màu đã nói thì không ghi lại bằng chữ: thẻ không còn "Đang làm n", chỉ giữ "Cần bạn
  n" vì đó là việc phải bấm vào xem.
- **Nền nhạt để tách nhóm:** trắng tinh toàn bộ thì các nhóm lẫn vào nhau (04/11).
- **Thẻ đặc, không trong suốt** (16/10).
- **Logo hãng là logo thật,** nền trong suốt, to bằng logo bên cạnh, nhìn rõ cả khi giao diện tối. Logo nào file gốc có nền trắng (Zalo, 30/11: logo phải đúng bản gốc, nền trắng trông thiếu chuyên nghiệp) thì cắt nền thành trong suốt và cắt sát viền (`logos/zalo-mark.png`), không đặt trên ô trắng, không vẽ tay một hình na ná.
- **Mỗi bộ icon một tông màu.**

## 5. Bố cục và mật độ

- **Không lặp tiêu đề trang;** phần tổng quan đầu trang chỉ một hàng thấp. Luật đầy đủ ở `docs/quy-uoc-dev.md`, mục
  "Không lặp lại tiêu đề trang".
- **Một mép trái chung cho cả trang.** Mục không có dấu sao vẫn thẳng hàng với mục có sao, không thụt vào.
- **Bo góc lồng nhau phải song song:** góc trong bằng góc ngoài trừ khoảng đệm. Không bo quá tròn trên điện thoại. Khung
  chat và thẻ lớn bo 24px.
- **Khoảng cách đều,** không có gì dính sát vào chữ (05/11).
- **Một dịch vụ có hai cách nối thì vẫn là một khối** (14/12): bảng nối chỉ có một nút chính cho cách dùng được cho
  hầu hết mọi việc, cách còn lại là một dòng phụ ngay dưới, ghi rõ khi nào mới cần (Cloudflare: đăng nhập web là nút
  chính, API key chỉ cần khi deploy Wrangler). Hai hàng ngang nhau đọc thành hai dịch vụ và người dùng phải tự đoán
  chọn cái nào. Khai cách chính ở `GROUP_META.<nhóm>.primary` trong `console-apps.js`.
- **Hàng tóm tắt chỉ hiện con số;** chi tiết mở trong popup. Danh sách dài thì mỗi trang 20 mục, có ô tìm.
- **Ảnh, file, link của một cuộc chat làm như Zalo** (19/11: file và link trong nhóm cần phân trang, theo kiểu
  Zalo): bảng Thông tin chỉ hiện vài mục mới nhất (6 ảnh, 3 file,
  3 link) và nút "Xem tất cả"; bấm vào mở "Kho lưu trữ" ngay trong bảng đó, có nút quay lại, tab Ảnh/File/Link kèm số,
  ô tìm, xếp theo ngày (ảnh theo tháng), phân trang. Mẫu ở tab Thông tin của trang Nhóm (`teams.js`, `assetsHtml`).
- **Sửa một đoạn chữ thì mở khung rộng, không dùng `prompt()` của trình duyệt** (19/11: khung sửa phải
  rộng cho dễ sửa). Dùng chung `JavisTextEdit.open(...)` (`dashboard/text-edit-dialog.js`): ô chữ tự giãn, đếm ký tự,
  lựa chọn dạng chip, Ctrl+Enter lưu; điện thoại là bảng kéo lên. Danh sách dài thì nút Thêm đứng cạnh ô tìm ở trên
  đầu, không nằm cuối danh sách.
- **Popup thay cho thả xuống** với nội dung chi tiết, và popup đứng yên tới khi người dùng tự đóng. Danh sách ngắn, đơn
  giản thì mở ngay tại chỗ, không cần popup (07/11).
- **Mở file (HTML, .md, PDF) ngay trong khung,** bấm mới phóng toàn màn hình.
- **Phó nhóm nổi bật trong danh sách thành viên của team** (18/11, vì phó nhóm điều phối
  cả team): đứng ngay dưới trưởng nhóm, nền màu nhấn nhạt, viền trái màu nhấn,
  huy hiệu "Phó nhóm" có ngôi sao. Ảnh và chữ vẫn thẳng mép trái với các hàng khác.
- **Đã có cột lọc thì danh sách không chia nhóm lại** (20/11, trang Công cụ: cột bên đã chia loại, nên mục
  Tất cả không chia lại thành 3 phần mà dùng tag). Mục Tất cả là một danh sách liền, xếp theo tên;
  nguồn của từng dòng là một tag nhỏ, và loại mặc định (có sẵn) không cần tag.
- **Nhiều người cùng làm thì gộp một hàng** (24/11, trang Nhóm trên iPhone). Từ hai người trở
  lên: ảnh chồng sát nhau, một câu đếm ("3 cộng sự đang làm việc"), mũi tên lên ở cuối hàng; bấm mới xổ danh sách từng
  người lên trên. Một người thì giữ một dòng có tên. Mẫu ở `teams.js`, `typingHtml`.
- **Khung trang trên điện thoại bám chiều cao đo được, không bám `bottom: 0`** (24/11: khoảng trắng dưới
  đáy quá dài). `.cview` dùng `--app-h` giống khung chat chính, nên ô nhập luôn nằm sát vạch Home.
- **Project dùng chung một khuôn ở mọi cột lịch sử** (30/11: một cộng sự làm được
  nhiều dự án, nên lịch sử chat của cộng sự cũng chia theo project như khung Trò chuyện). Tab Lịch sử của cộng sự
  có đúng thanh project của trang Trò chuyện (cùng bảng chọn, cùng menu "...", cùng nút tạo), không dựng bản thứ hai.
  Mỗi cột nhớ project đang chọn riêng, số đếm là của chính danh sách đó; khung chat của cộng sự hiện chip project ở thanh
  trên, cạnh nút mở cột phải. Lịch sử của quy trình thì không có project.
- **Tiêu đề nhóm trong danh sách không được giống một dòng mục** (30/11, bảng chọn kênh Chatbot). Tiêu đề là một dải nền nhạt có khoảng trống phía trên, tên đậm kèm số mục; ô tích "chọn cả nhóm" ở mép phải, còn ô tích của từng mục ở mép trái.
- **Hội thoại bình luận mang tên khách, như Pancake** (30/11, theo mẫu
  Pancake). Mỗi bình luận hiện tên người viết; dưới bình luận là hàng nút **Trả lời** và **Nhắn riêng**, luôn hiện.
  Nhắn riêng mở chat riêng với khách, không ghi vào hội thoại bình luận.
- **Bàn với cộng sự ngay cạnh việc đang làm** (30/11, trang Hội thoại: chuyển sang chat với cộng sự
  ngay trong trang). Cột phải có hai tab ở chỗ tiêu đề cũ (Thông tin, Bàn với Agent) và một nút mở nhanh ở đầu cuộc chat; tab
  chat rộng hơn tab thông tin. Thứ Agent đề xuất (tin gửi khách, bài học) là thẻ có nút, người bấm vẫn là chủ.
- **Danh sách tài khoản dùng MỘT khuôn dòng cho mọi số lượng** (14/12, trang Ứng dụng, phần đã kết nối: một dịch vụ nối vài chục
  tài khoản thì đám chip tràn cả màn hình). 3, 12 hay 42 tài khoản đều là cùng một kiểu dòng: chấm trạng thái, tên,
  quyền, nút "...". Không đổi bố cục theo ngưỡng số lượng. Thẻ hiện 5 dòng đầu và một nút "Xem tất cả"; dòng cần
  xử lý luôn lên đầu và không bao giờ bị gập; dòng đang tích cũng luôn hiện, để thao tác hàng loạt không chạm vào
  dòng không nhìn thấy. Không chia nhóm tài khoản, không ô tìm riêng trong thẻ, không phân trang, không popup quản
  lý riêng: ô tìm của trang lo việc tìm. Mẫu ở `dashboard/connect-accounts.js`, `accPlan` và `accRow`.
- **Ô tích hiện sẵn từ hai mục trở lên** (14/12, cùng trang). Không có nút bật chế độ "chọn nhiều": một mục thì
  không có ô tích, từ hai mục thì mỗi dòng có ô tích ngay. Tích xong mới hiện thanh thao tác chung (đổi quyền,
  tạm dừng, xoá) ở chân thẻ; trên điện thoại thanh này chia hai dòng, nút có chữ.
- **Trên điện thoại, thông tin phụ của một dòng nằm dưới tên** (14/12), không chen thêm cột. Dòng danh sách chỉ
  còn ô tích, chấm, tên và nút "..."; quyền và trạng thái là dòng chữ nhỏ bên dưới.
- **Thẻ nhiều cài đặt thì ngoài gọn, bấm vào mới mở** (21/12, trang Models). Thẻ trong danh sách chỉ có logo, tên, một
  dòng trạng thái, nhãn và mũi tên; việc cần xử lý ngay hiện một dòng vàng kèm một nút. Mọi cài đặt nằm trong cửa sổ
  giữa màn hình trên máy tính, tấm kéo lên trên điện thoại. Các khối trên cùng một trang rộng bằng nhau (760px). Mẫu ở
  `dashboard/models-panel.js` và `models-panel.css`.
- **Thẻ trong lưới cao bằng nhau, mỗi thẻ một hàng nút** (28/12, Javis Store). Ngoài thẻ chỉ có nút chính và nút "Xem chi
  tiết", rộng bằng nhau; gói nào có thêm việc riêng (mã kích hoạt, bản trước, quyền, công cụ) thì đặt hết trong cửa sổ
  chi tiết. Trong cửa sổ, việc hiếm và việc nguy hiểm nằm cuối, nút xoá chữ đỏ có icon thùng rác và vẫn hỏi lại. Mẫu ở
  `dashboard/pack-details.js`.
- **Đặt chỗ theo việc:** thứ bấm nhiều ở trên, thứ nguy hiểm ở cuối. Khung viết bài, khung bình luận ghim ở chỗ dễ với.

## 6. Nút, icon, điều khiển

- **Icon thay chữ** khi icon đủ nghĩa; không thêm chữ giải thích icon: icon lửa kèm số 12 là đủ (04/11).
- **Tới 3 hành động thì hiện thẳng 3 icon,** không gom vào "...". Nhiều hơn thì một nút "..." cho cả hàng; hàng
  trong danh sách hội thoại cũng dùng một nút "..." như app Claude.
- **Nút hành động trong khung chat chỉ để icon** (27/11, khung chat Chatbot: nút Javis soạn và nút Gửi chỉ
  còn icon). Tên nằm ở `title` (hiện khi rê chuột) và `aria-label`, mọi
  cỡ màn hình. Khung chat chính và trang Nhóm vốn đã như vậy.
- **Số đứng bên phải icon của nó.**
- **Bộ icon:** Lucide (`dashboard/icons.js`), cộng hai icon riêng của Javis (ngôi sao linh vật, mạng nơ-ron). Biểu tượng
  của Javis là ngôi sao.
- **Danh sách:**
  - nút X để bỏ một mục;
  - kéo để đổi chỗ;
  - không có mũi tên lên xuống (ngoại lệ 17/12: hộp Sắp xếp dùng chung, `reorder-dialog.js`, giữ cả tay cầm kéo
    lẫn hai nút mũi tên 48px, vì hộp đó có cả hai từ trước và màn Sắp xếp menu của tài khoản phải bấm được trên điện
    thoại; ngoại lệ 21/12: trang Models, thẻ nhà cung cấp và dòng tài khoản có hai mũi tên nhỏ để đổi thứ tự ngay ở
    ngoài, vẫn kéo được);
  - không có nút mắt ẩn hiện.
- **Thứ đã cài thì đang bật, không có nút bật tắt** (20/12, thẻ gói trên Javis Store). Cài xong là chạy, không dùng
  thì gỡ. Màn đồng ý cài không có công tắc "bật ngay sau khi cài"; cảnh báo mã trên màn đó là lời đồng ý. Gói nào lỡ
  đang tắt sẵn (tắt từ trước, bản Javis không hỗ trợ) chỉ có nút Bật để khỏi kẹt, không bao giờ có nút Tắt.
- **Quyền ghi rõ trên từng dòng, bằng chữ có màu cảnh báo, không đóng khung** (14/12, trang Ứng dụng). Mỗi tài khoản
  hiện mức quyền của nó là chữ kèm icon khiên, không phải một viên có viền. Màu theo mức rủi ro: Toàn quyền đỏ,
  Ghi nháp cam, Chỉ đọc xanh dương. Không giấu quyền vào menu, kể cả trên điện thoại.
- **Việc cần sửa của một dòng là link chữ, không phải nút có khung** (14/12). "Kết nối lại" hay "Đăng nhập" đứng
  ngay cạnh lý do ("Hết phiên đăng nhập"), chữ gạch chân màu cảnh báo. Nút có viền đỏ lặp lại ở nhiều dòng làm
  danh sách nặng và thô.
- **Danh sách chọn nhiều mục, chống bấm nhầm (21/11, bảng chọn repo):** thao tác phải khó chọn nhầm.
  Mục đã chọn là một dòng KHÔNG bấm được, chỉ nút X ở cuối dòng mới bỏ; mục chưa chọn có dấu cộng, chạm một lần
  là thêm. Không dùng kiểu "chạm cả dòng để bật tắt dấu tích": dấu tích trông như chọn một, và một lần chạm lạc là mất
  mục. Thêm và bỏ là hai yêu cầu riêng, cái này lỗi không được hoàn lại cái kia.
- **Ô chọn không bao giờ chọn sẵn một người hay một mục** (28/11, Ngoại lệ theo cuộc chat của form bot: không
  được chọn nhầm, ô tìm phải dễ dùng). Bỏ kiểu hộp thả xuống
  luôn hiện sẵn dòng đầu cạnh nút Thêm: nhìn như đã chọn rồi, bấm Thêm là thêm nhầm. Thay bằng nút "+ Thêm ..." mở ô
  tìm (chữ 16px, có icon kính lúp, nút X đóng, Esc đóng) và danh sách kết quả: mỗi dòng có chữ cái đầu, tên, dòng ID,
  một dòng phụ (tài khoản khi có nhiều, lần nhắn gần nhất) và dấu cộng; chạm một lần là thêm rồi ô tìm tự đóng, dòng
  mới hiện ở trên với viền màu nhấn. Ô tìm dùng `type="text"`, không `type="search"`: trình duyệt tự vẽ thêm một dấu X
  thứ hai. Mẫu ở `chatbots.js`, `drawExcResults`.
- **Chọn người hay nhóm thì hiện ID dưới tên, và tìm được bằng ID** (09/12, ô chọn ngoại lệ và ô chọn người, nhóm của
  form bot). Tên hiển thị trùng nhau được, ID thì không, nên ID nằm một dòng riêng ngay dưới tên, ở cả kết quả tìm lẫn
  dòng đã chọn, và không bao giờ bị cắt (xuống dòng chứ không thành dấu ba chấm). Tên đã là ID thì không lặp lại.
  Ô tìm ghi rõ "tên hoặc ID". Nhãn đọc màn hình của nút thêm, bỏ cũng kèm ID để hai người trùng tên không đọc
  giống nhau.
- **Thanh công cụ của trình sửa file (.md, .html, .txt), 30/11:** thanh cũ quá nhiều nút, trên điện thoại rất rối, nên
  rút gọn và dùng dropdown nhiều hơn. Cả hai
  khung sửa (mở từ cây file và bật lên từ link trong chat) dùng chung `dashboard/editor-bar.js`:
  - **một hàng ở mọi cỡ:** Lùi/Tiến, tên file, Sửa/Nguồn, Chia sẻ, nút ⋯, Phóng to, Đóng. Việc ít dùng (chép đường dẫn,
    vị trí file, mở tab mới, tải về, đổi tên, xoá) nằm trong ⋯: popup trên máy tính, khay kéo lên trên điện thoại; Xoá ở
    cuối, chữ đỏ, hỏi lại ngay trong menu; đổi tên sửa ngay trên tên file. Chia sẻ để ngoài trên máy tính;
  - **dropdown chỉ cho nhóm chọn một trong nhiều** (kiểu đoạn, kiểu danh sách, đồ chèn), mỗi dòng ghi phím tắt; việc bấm
    liên tục (đậm, nghiêng, link) để ngoài trên máy tính;
  - **không có nút Lưu:** dòng nhỏ dưới tên file báo Đã lưu, Đang lưu, hoặc chữ đỏ "chưa lưu được, bấm để thử lại", kèm
    số từ; tự lưu khi bấm OK, Ctrl+S, nút X hoặc rời màn;
  - **điện thoại: thanh định dạng chỉ hiện lúc gõ, nằm sát trên bàn phím**, thứ tự T, Danh sách, Link, Chèn, Mic, OK. Đậm
    và nghiêng nằm trong T; ba kiểu danh sách (gạch đầu dòng, số, checkbox) là một dropdown; menu của ba nút này bật
    lên ngay trên bàn phím; nút OK (thay nút Xong) nền cam đặc cho nổi, lưu và ẩn bàn phím;
  - **bôi đen chữ thì hiện thanh nhỏ sát chỗ bôi** cho tiện khi viết: chỉ icon, đậm, nghiêng, H1, H2, trích dẫn, gạch
    đầu dòng, danh sách số. Máy tính: ngay trên chỗ bôi; điện thoại: ngay dưới, vì menu chép/dán của điện thoại nằm ở trên;
  - **đo theo bề rộng của chính thanh** (container query), không theo cửa sổ: trình sửa nằm trong cột chat hẹp giữa một màn
    rộng vẫn gọn một hàng.
- **Việc bị chặn vì sẽ mất dữ liệu thì hỏi ngay tại dòng đó,** hai nút: giữ lại, hoặc vẫn làm (đỏ, nói rõ mất gì). Không
  để một câu lỗi ở cuối bảng rồi hết đường đi.
- **Ô tích có hiệu lực ngay,** không bắt bấm Lưu riêng.
- **Ít lựa chọn thì dùng nút chọn tròn (radio),** đừng dùng hộp thả xuống.
- **Nút nguy hiểm** (ngắt, xoá, chạy lại) đứng riêng, ở cuối, màu đỏ, không đặt sát nút hay bấm như nút Chép.
- **Gợi ý nhỏ thì làm nhỏ:** mũi tên gợi ý chỉ là ">" nhỏ ngay sau chữ, không làm thành nút tròn (13/11).
- **Thao tác trên tin nhắn** nằm thành một hàng dưới bong bóng. Thả cảm xúc kiểu Zalo ở góc bong bóng.
- **Giờ của tin nhắn** (27/12): tin hôm nay chỉ ghi giờ (`16:31`), tin ngày khác ghi thêm ngày tháng năm ngay cạnh
  (`22:58 · 22/12/2026`), trên một dòng. Ngày không được chỉ nằm ở chữ rê chuột: điện thoại không rê chuột được. Dùng
  `JavisActs.timeHtml` (`chat-acts.js`), nó tự thêm ngày cho trang mở qua nửa đêm.
- **Cảm xúc người khác thả hiện như Zalo** (chủ repo chốt 30/11): một viên nhỏ nằm trên mép dưới bong bóng, gần góc
  phải: các emoji đã thả (nhiều nhất đứng đầu, tối đa 3) rồi tổng số. Không in tên lên viên. Rê chuột (điện thoại: chạm)
  mở một thẻ trơn: mỗi dòng một emoji rồi tên. Bong bóng có nút Thích của chủ ở góc thì viên đứng ngay bên trái nút đó.
- **Thẻ nào chờ bạn cũng trả lời được, không chỉ có nút cố định** (17/11 thẻ duyệt, 19/11 việc nhóm dừng giữa chừng: phải
  trả lời và trao đổi lại được). Cạnh nút quyết định có nút **Trả lời** mở ô gõ ngay trên thẻ: chọn kiểu trả
  lời (làm tiếp, hỏi lại...), gợi ý bấm nhanh, Ctrl+Enter gửi, Esc đóng. Câu trả lời hiện vào khung chat, trích lý do ở
  trên. Dùng chung khung `.tm-ap-rp` của thẻ duyệt.

## 7. Câu chữ trên màn hình

- **Tiếng Việt như văn nói,** không thuật ngữ khó, không viết tắt lạ. Mô tả ngắn gọn, dễ hiểu (31/07).
- **Từ trung tính,** không gắn với một nghề hay một người dùng: tránh những từ như tiền, đơn, đăng bài (05/08).
- **Tên gọi đã chốt:**
  - Cộng sự (không gọi trợ lý);
  - trong team: **Trưởng nhóm** là bạn, người tạo team; **Phó nhóm** là cộng sự dẫn team (không gọi "điều phối", 17/11);
  - Nơ-ron (không gọi đồ thị; trước 13/12 là "Mạng nơ-ron");
  - Node, Link;
  - Tags;
  - "Của Javis" và "Của tôi";
  - Claude, Codex, Grok (không viết CLI hay tên nội bộ);
  - Tài khoản bot;
  - **Javis soạn** cho nút và chế độ để Javis viết sẵn câu trả lời khách (không gọi "A.I. soạn", 19/11).
- **Đặt tên theo lợi ích người dùng thấy** ("Tiết kiệm token", không gọi "Chẩn đoán").
- **Xưng hô theo người dùng.** Chủ là "anh", đừng gọi "chị".
- **Ngôn ngữ giao diện:** chỉ tiếng Việt và tiếng Anh, qua i18n (`docs/quy-uoc-dev.md`, mục "Chữ hiện lên màn hình").
- **Không dùng ký tự gạch ngang dài,** cả em dash lẫn en dash.
- **Lỗi:**
  - một câu thường nói chuyện gì xảy ra và phải làm gì;
  - không hiện JSON hay mã lỗi trần;
  - không bắt chủ làm việc chủ không sửa được.
- **Không im lặng:** nút bị ẩn phải nói vì sao; lỗi không tự biến mất sau vài giây.
- **Thẻ "Cần bạn" phải nói việc cần làm và có nút làm việc đó** (30/11/2026). Ghi cách gỡ, không ghi tình trạng máy;
  nút mở đúng chỗ sửa và nút Thử lại chạy thật. Nút chỉ hiện khi bấm có nghĩa, gọi tên theo việc người dùng nhờ ("Nhờ
  kiểm tra lại", chỉ trên việc đã xong). Việc kẹt ở chỗ Javis không tự gỡ được thì tự đóng sau vài ngày kèm tin báo,
  không nằm mãi trên màn hình.
- **Thẻ "Cần bạn" mở đầu bằng quyết định** (09/12/2026, tab Công việc của cộng sự). Dòng đầu gọi tên việc phải làm
  ("Trả lời để chạy tiếp", "Nhận kết quả hay sửa lại", "Duyệt kết quả", "Cho phép làm thật") kèm đã chờ bao lâu; thân thẻ
  nói ai nói gì (câu hỏi đầy đủ của cộng sự, từng chỗ máy tự kiểm thấy chưa đạt), rồi "Đã làm" để quyết mà không mở
  việc. Nút giải quyết nằm ngay trên thẻ, một nút chính nền cam đặc; Mở và Huỷ việc ở chân thẻ, Huỷ cuối và màu đỏ.
  Không lặp nhãn trạng thái mà tiêu đề khu đã nói, không chip vai mặc định, không tên cộng sự trong tab của chính cộng
  sự, đường dẫn file rút thành tên file. Mẫu ở `dashboard/agent-jobs.js`, `askHtml`.
- **Thẻ "máy kiểm chưa đạt" nói chuyện đã xảy ra, không hỏi lại** (15/12/2026, đổi phần dòng đầu của luật trên cho
  riêng loại này). Dòng đầu "Xong, còn N chỗ chưa đạt", viền và chữ màu cam vì việc đã xong, đỏ để dành cho lỗi thật.
  Thứ tự: "Đã làm" trước (ba dòng, nút Xem đủ, không lộ dấu markdown), rồi mỗi chỗ chưa đạt một dòng ngắn bằng lời
  thường có ô tích; mã, giờ phút gập vào "Xem chi tiết". Chưa tích gì thì "Dùng kết quả" là nút chính, tích chỗ nào thì
  "Làm lại N chỗ" thành nút chính và chỉ gửi những chỗ đó; lời dặn không bắt buộc, nằm sau "Thêm lời dặn". Dòng nhắc
  lặp lại trên mọi thẻ thành nhãn nhỏ ở chân thẻ. Lỗi nhỏ (lệch vài phút, câu chữ) không thành thẻ: việc tự xong, lỗi
  nhỏ đi kèm kết quả. Tin báo về chỉ ba phần: kết quả kèm số chỗ, các chỗ chưa đạt, cách trả lời, kèm hai nút bấm được
  ngay trên Telegram. Mẫu ở `dashboard/agent-jobs.js`, `checkBodyHtml`.
  **Quyết ngay trong khung chat** (15/12/2026, bổ sung): thẻ việc trong khung chat có đủ như tab Công việc (đã làm, ô tích,
  hai nút, lời dặn), đọc trạng thái thật của việc mỗi lần vẽ, nút gọi thẳng route chứ không gửi tin cho AI. Quyết ở đâu
  thì mọi thẻ cùng việc tự đổi thành một dòng kết quả (sự kiện `javis:agent-jobs-changed`). Việc báo về cuộc trò chuyện
  khác thì khung đang mở hiện một dòng nhắc có nút "Mở". Mẫu ở `dashboard/chat-viec.js`, `checkHtml`.
- **Thẻ "Đang chờ" nói chờ cái gì** (09/12/2026, tab Công việc của cộng sự). Không nhãn trạng thái màu (tiêu đề khu đã
  nói), viền xám vì chưa cần người dùng. Dòng lý do gọi tên việc đang chắn trước nếu có, chân thẻ ghi đã vào hàng bao lâu.
  Việc sẽ không tự chạy (AI tự vận hành tắt) thì không được trông như chờ thường: viền cam, nói rõ lý do, nút gỡ ngay
  trên thẻ. Mẫu ở `dashboard/agent-jobs.js`, `waitHtml`.
- **Không lộ máy móc cho khách:** ẩn dấu vết máy móc để khách thấy như người thật đang trả lời.

## 8. Giải thích, hướng dẫn, trạng thái trống

- **Giải thích dài vào nút (i):** luật cứng, có test, ở `docs/quy-uoc-dev.md`, mục "Chữ giải thích gập vào nút (i)".
  Bấm (i) thì mở popup cạnh nút; trên điện thoại là bảng kéo lên.
- **Giao diện tốt thì không cần ghi chú.** Chỉ để ngoài một câu ngắn khi có rủi ro mất tiền hay mất dữ liệu.
- **Hướng dẫn từng bước:**
  - bước có số tròn;
  - mỗi bước một câu;
  - chia tab theo nền tảng (ví dụ ChatGPT, Claude, Khác);
  - nói rõ dán vào đâu, không chỉ đưa một nút Chép.
- **Trạng thái trống:** hiện nút tạo hoặc một gợi ý việc nên làm, không chỉ một câu "chưa có gì".
- **Việc chạy nền phải thấy được nhưng gọn:**
  - một viên thuốc kèm popup;
  - khối công cụ đóng sẵn;
  - không đổ danh sách nhắc việc vào khung chat.
- **Báo câu trả lời mới theo nơi đang xem** (chủ chốt 16/11/2026): từng cuộc chat có chấm đỏ khi có câu trả lời chưa
  đọc. Thanh chọn dự án và các dòng trong bộ chọn chỉ báo đỏ cho dự án khác đang có câu trả lời chưa đọc; dự án đang
  xem dùng chấm đỏ ở từng chat, không báo trùng ở thư mục. Mở dự án không đánh dấu các chat là đã đọc.
- **Chuông chỉ giữ thứ cần bạn, câu trả lời là chấm đỏ trên menu** (chủ chốt 19/11/2026: câu trả lời của cộng
  sự, trò chuyện và team không cần thông báo, chấm đỏ ở menu là đủ). Câu trả lời nằm trong một cuộc chat có chấm đỏ riêng (Trò chuyện, Cộng sự, Team) thì không vào chuông;
  mục đó trên menu có chấm đỏ (`dashboard/rail-unread.js`), nhóm menu đang gập cũng có chấm. Chuông chỉ còn: câu hỏi,
  xin duyệt, nhắc hẹn chủ tự đặt, lỗi chủ phải sửa, và lần chạy tự báo có chuyện cần chủ ra tay. Việc chạy theo lịch
  chạy trót lọt không kêu. Tiêu đề thông báo nói KẾT QUẢ trong một dòng ngắn, không thuật lại việc đang làm
  ("Em kiểm tra..."), dòng dưới không lặp lại tiêu đề.
- **Thông báo điện thoại: hai dòng phải có ích** (chủ chốt
  23/11/2026). Dòng 1 là kết quả kèm con số, dòng 2 là việc chủ cần làm, không có thì để trống; câu trả lời chat
  lấy tên cuộc chat làm dòng 1, không dùng chữ "Javis". Chỉ rung khi chủ phải làm gì, việc đó gấp và chủ chưa biết;
  tin đáng xem mà không gấp vào bản tin gộp; có trần số lần rung mỗi ngày (`server/push_policy.py`).
- **Dòng trạng thái trên cùng, kiểu điện thoại** (chủ chốt 29/11/2026: khoảng trống của thanh trên
  cùng hiện thông báo gần nhất, như thanh trạng thái điện thoại, tối giản). Khoảng giữa thanh trên cùng
  (`#statusLine`, `dashboard/status-line.js`) có ba lớp:
  - **việc chạy ngầm** dài hết dòng, nền xám nhạt, chỉ chấm xanh là có màu, thời gian chạy ở mép phải; việc kẹt nền
    vàng với tam giác cảnh báo thay chấm, không gắn nhãn "chưa chạy". Bấm thì danh sách thả xuống, rộng bằng viên (tối
    đa 760px), mỗi việc một dòng;
  - **tin mới** trượt xuống phủ kín dòng, chỉ có chữ (không nhãn loại, không nút Mở), 8 giây (điện thoại 6 giây và phủ
    cả nút menu, chuông), rê chuột thì đứng yên. Chỉ tin cần chủ; kết quả của hội thoại đang mở thì không; từ 3 tin gộp
    một dòng;
  - **lịch hẹn sắp tới** đếm ngược từ lúc nhắc tới lúc bắt đầu, việc ngầm lùi thành chip bên phải.
  **Dòng này không để mất tin mới** (chủ chốt 30/11/2026: người dùng phải biết đâu là tin
  mới nhất): đếm ngược chỉ chạy khi chủ đang xem (tab đang mở, cửa sổ ở trước); tin đến lúc chủ ở tab
  khác thì chờ, quay lại mới đếm rồi ẩn. "Chưa đọc" ở đây là CHƯA THẤY (chủ chốt cùng ngày): tin đã nằm đủ thời gian
  trên màn lúc chủ đang xem, hoặc chủ bấm X, bấm vào tin, mở chuông, là đã thấy, không bao giờ hiện lại. Mở app thì tin
  mới nhất chưa thấy được ghim trên dòng (không thanh chạy) tới khi đọc, mở, hoặc bấm X. Trên điện thoại tin ghim chỉ
  nằm giữa nút menu và chuông, không che hai nút đó.
- **Tab cột phải trang Cộng sự chỉ là icon ở mọi độ rộng** (chủ chốt 30/11/2026, máy tính giống điện
  thoại): tab đang chọn hiện thêm tên, tên các tab khác nằm trong tooltip. Tab Công việc không có nút "Giao việc":
  giao việc trong khung chat.
  Màu chỉ dùng khi cần chủ (vàng kẹt, cam tin mới và lịch hẹn), trạng thái bình thường thì trầm.
- **Chuông chỉ là biểu tượng ở mọi độ rộng** (chủ chốt
  29/11/2026), số chưa đọc nổi ở góc trên.
- **Chuông: một danh sách, một nút lọc** (chủ chốt 29/11/2026: một danh sách có nút lọc, đẹp,
  đơn giản, trên điện thoại hiện được nhiều chữ hơn; thay luật hai tab và "Đọc tất cả theo tab" cùng ngày). Tin chia theo
  Hôm nay, Hôm qua, Trước đó. Bốn loại, mỗi loại một chấm màu nhỏ: đỏ cần bạn, xanh lá kết quả, xanh dương nhắc hẹn, tím
  tin từ Javis (thẻ nền tím nhạt riêng). Mỗi tin MỘT cột: dòng nhỏ (chấm, loại, giờ, chấm cam chưa đọc, nút ⋯), rồi tiêu
  đề và mô tả, mỗi phần tới hai dòng, chạy hết bề ngang; không ô icon to, không cột giờ bên phải. Việc phụ (đã đọc, có
  ích, không cần báo, xoá) nằm trong nút ⋯; tin cần bạn có nút chính trên thẻ. Tin Javis Core lọc bớt và cài đặt bộ lọc
  ở cuối menu lọc. "Đọc hết" đọc đúng loại đang xem. Mẫu ở `dashboard/bell-panel.js`.
- **Thông báo đẩy trong chuông là một dòng có công tắc** (chủ chốt 30/11/2026: gọn, ít nút, bỏ
  được ô tích nào thì bỏ, chiếm ít chỗ). Gửi thử và báo mỗi câu trả lời nằm trong "Cài đặt bộ lọc" (tuỳ chọn ẩn nội dung bị bỏ, chỉ còn hiện cho ai đang bật để tắt đi); làm mới là biểu tượng cạnh nút đóng,
  nhật ký cập nhật ở cuối menu lọc. Đáy chuông không còn hàng nút nào khác.
- **Tạo động lực:** trang Nhiệm vụ có chuỗi ngày, sao, gợi ý việc khi trống (kiểu trò chơi, 04/11).

## 9. Trang HTML của gói trong Javis Store

Mẫu là trang của gói `javis.gate` 2.2.2 (`packs/javis.gate/plugins/javis-gate/plugin.py`, hàm `_trang_cai_dat`). Thứ
tự trên trang:

1. trạng thái (sẵn sàng, hoặc lỗi kèm cách sửa);
2. việc chính (một nút lớn);
3. cài đặt dạng thẻ chọn;
4. danh sách có nút riêng cho từng dòng;
5. phần ít dùng thu gọn;
6. vùng nguy hiểm ở cuối, viền đỏ.

Mọi giải thích nằm sau nút (i), đóng sẵn.

- Thân chữ 17px, tối thiểu 16px; nút cao 48px; không tràn ngang ở 390px; chụp cả sáng lẫn tối.
- JS của trang viết thành chuỗi thường, đọc đường dẫn từ một khối JSON, để khỏi nhân đôi ngoặc trong f-string.
- **Sáng/tối, màu và font theo dashboard** (từ `javis.gate` 2.2.2):
  - một đoạn script trong `<head>` đọc `localStorage["javis.theme"]`, cùng phép tính với đoạn đầu
    `dashboard/index.html`; chưa chọn thì sáng;
  - màu lấy theo biến của `dashboard/style.css`;
  - font Be Vietnam Pro từ `/static/fonts/fonts.css`, mở được khi chưa đăng nhập.

  Trang gói mới chép `_JS_GIAO_DIEN` và `_CSS` của gói đó. Không dùng `prefers-color-scheme`.

## 10. Cách làm việc thiết kế với chủ

- **Đọc kỹ ảnh chụp chủ gửi:** đó là bản mô tả lỗi.
- **Tự phản biện trước:** liệt kê chỗ chưa ổn của màn hiện tại, rồi mới đề xuất. Việc thiết kế lại luôn bắt
  đầu bằng bước tự phản biện.
- **Duyệt trước, code sau:** màn mới hoặc thiết kế lại thì làm bản HTML cho chủ duyệt trước (05/11). Dựng từ HTML hiện có của Javis, không vẽ lại từ đầu.
- **Gửi ảnh trước và sau** ở khổ điện thoại, kèm danh sách ngắn những gì đã đổi.
- **Không thiết kế lại thứ đã có** (ví dụ khung chọn mức suy nghĩ). Cái gì có rồi thì
  dùng lại, đừng bê nguyên một bản sao.
- **Sửa một màn thì rà mọi màn giống nó** và sửa cùng lúc (01/11).
- **Báo cáo ngắn, đọc được trên điện thoại.** Chủ quyết nhanh; việc sửa đường đơn giản hơn thì bỏ code
  (lần vệt mờ iOS 09/11).

## 11. Những lần đổi ý: cái mới nhất thắng

| Chủ đề | Trước | Bây giờ |
|---|---|---|
| Giao diện mặc định | tối, rồi tự động 06:00-18:00 | **sáng ở mọi giờ** (05/11) |
| Độ rộng câu trả lời | 76, rồi 72 ký tự | **tới 100ch** (09/11) |
| Kiểu trả lời trong chat | văn nói, không bảng | **trình bày cho mắt đọc**, có bảng khi so sánh (09/08) |
| Thả cảm xúc | 6 nút kèm bảng lý do | **một like kiểu Zalo**, bỏ bảng lý do |
| Cảm xúc của trợ lý | chip "emoji + tên" dưới bong bóng | **viên emoji + số kiểu Zalo**, tên trong thẻ khi rê (30/11) |
| Menu linh vật | mũi tên, nút mắt | **kéo thả, nút X cho mọi mục** (05/11) |
| Linh vật trên điện thoại | 150px | **100px** |
| Chữ nút "Cho sao" ở thanh bên | 16px | **13px** (16px to quá) |
| Xưng hô mặc định | bạn/mình | **theo người dùng** (14/09) |
| Ngôn ngữ giao diện | có cả tiếng Đức | **chỉ Việt và Anh** (08/11) |
| Sao ưu tiên | 3 sao một ngày | **1 sao** |
| Dải công cụ cạnh chọn model | bỏ hẳn | **chỉ 3 công cụ gần nhất** |
| Tên vai trong team | trưởng nhóm, rồi điều phối | **phó nhóm** cho cộng sự dẫn team, **trưởng nhóm** là bạn (17/11) |
| Model, mức suy nghĩ, hạn mức ở khung chat trên điện thoại | gộp một viên, mở một bảng chứa cả ba (11/11) | **3 nút riêng như máy tính, mỗi nút mở bảng của nó, chữ nhỏ hơn** (22/11) |
| Khung chat trên điện thoại | một hàng: +, ô chữ, ghi âm, gửi (21/11) | **hai dòng: ô chữ ở trên, + bên trái và ghi âm, gửi bên phải ở dưới**; máy tính giữ một hàng (22/11) |
| Chip repo GitHub ở khung chat | trong hàng nút, rồi một dải trên khung, rồi dưới khung bên trái (21/11) | **khay xám dính trên mép khung, cùng thư mục ghim, hiện đủ tên cả trên điện thoại** (22/11) |
| Bảng chọn repo | chạm cả dòng để bật tắt dấu tích | **dòng đã chọn có nút X, dòng chưa chọn có dấu cộng**; viên dưới khung chat cũng có nút X (21/11) |
| Viên việc chạy ngầm ở chat chính | viên một dòng trên khung nhập (15/10) | **dòng trạng thái trên cùng, dài hết dòng, mọi trang** (29/11) |
| Chuông thông báo | hai tab Của tôi, Tin tức và tab Bộ lọc; "Đọc tất cả" đọc cả hai tab (0.204.0), rồi theo tab (29/11) | **một danh sách có nút lọc, "Đọc hết" theo loại đang xem** (29/11) |
| Trạng thái cộng sự ở trang Cộng sự | chấm 4 màu (thêm cam đang chờ) chỉ ở dải ảnh thu gọn, chữ khi rê (16/10) | **vòng 3 màu quanh ảnh ở mọi chế độ, chỉ báo khung chat đang chạy, cộng sự đang trả lời lên đầu danh sách** (02/12, 03/12) |
| Thanh công cụ trình sửa file | hai hàng, 28 nút, nút Lưu; điện thoại rớt thành sáu hàng | **một hàng và nút ⋯, định dạng bằng dropdown, dòng trạng thái thay nút Lưu, điện thoại có thanh định dạng trên bàn phím và nút OK** (30/11) |
| Việc team chờ bạn trong khung chat | thẻ dài ở đầu khung chat | **viên thuốc một dòng trên khung nhập** như việc nền ở chat chính, tự ẩn khi bạn đã nhắn sau lúc việc dừng (17/11) |
| Tài khoản đã nối ở trang Ứng dụng | mỗi tài khoản một chip kèm nhãn quyền, xếp tràn theo hàng | **danh sách dòng một khuôn, 5 dòng đầu rồi "Xem tất cả", ô tích từ hai tài khoản, quyền là chữ màu cảnh báo** (14/12) |
| Thẻ "máy kiểm chưa đạt" | dòng đầu hỏi "Nhận kết quả hay sửa lại", viền đỏ, "Sửa lại" là nút chính (09/12) | **"Xong, còn N chỗ chưa đạt", viền cam, mỗi chỗ một dòng có ô tích, "Dùng kết quả" là nút chính tới khi tích chỗ cần làm lại; lỗi nhỏ tự nhận** (15/12) |
| Quyết việc "chưa đạt" từ khung chat | chữ kèm nút trả lời, bấm là gửi tin cho AI đọc rồi mới làm; ô tích chỉ có ở tab Công việc | **thẻ đầy đủ ngay trong khung chat, nút chạy thẳng, khung chat và tab Công việc luôn khớp nhau** (15/12) |
| Gói đã cài trên Javis Store | nút Tắt/Bật cạnh Gỡ cài đặt; gói có mã cài xong mặc định tắt | **cài là bật, không có nút Tắt; không dùng thì gỡ** (20/12) |
| Thẻ mục tiêu trong khung chat | thẻ dài: cách hiểu, tiêu chí, giả định, nút "Đúng ý / Chưa đúng ý", xin phép ghi file (0.175.0 tự thu gọn sau khi xác nhận) | **một dòng trạng thái, mũi tên mở chi tiết, không còn nút duyệt nào**; thẻ cũ của cùng việc ẩn hẳn (14/12) |

## 12. Luật thiết kế theo ngày

Để tra nhanh khi gặp lại một chủ đề; lý do đầy đủ ở commit và PR tương ứng.

- **31/07:** mô tả ngắn gọn, dễ hiểu.
- **05/08:** từ trung tính, không gắn với một nghề.
- **06/08:** khung brain đủ lớn để thấy nội dung.
- **07/08:** giãn dòng nhiều hơn cho dễ đọc.
- **15/09:** không xếp hai hàng hai ô trên điện thoại.
- **18/10:** lời giải thích gập vào nút (i).
- **25/10:** nút phải đủ tương phản.
- **27/10:** sắp lại phần team trên điện thoại cho gọn.
- **29/10:** (i) mở popup, không xổ chú thích ra bên dưới.
- **01/11:**
  - không lặp tiêu đề trang, tiết kiệm chỗ;
  - popup thay cho thả xuống;
  - sửa một màn thì rà mọi màn giống nó.
- **04/11:**
  - bố cục vuông vức, thẳng hàng;
  - đường bo lồng nhau phải song song;
  - chỉ in đậm thứ quan trọng;
  - nền nhạt để tách nhóm.
- **05/11:**
  - giao diện sáng là mặc định;
  - kéo thả thay cho mũi tên lên xuống;
  - làm bản HTML cho chủ duyệt trước khi code;
  - logo nhà cung cấp phải là logo thật;
  - đổi khung chat thì rà mọi màn có khung chat.
- **06/11:** nút thành icon theo phong cách trang Nhiệm vụ; bỏ nút lịch sử và nút reset thừa.
- **07/11:** bỏ dòng vai trò màu xám khó đọc, không mang thông tin.
- **09/11:**
  - kéo rộng để tận dụng màn hình;
  - điện thoại làm giống bản máy tính;
  - giữ icon đẹp đang có.
- **10/11 (trang web làm ngoài Javis):**
  - nhấn giữ rồi kéo thả thay cho nhiều nút;
  - trang giới thiệu: một ảnh lớn, slide ảnh đặt ở cuối.
- **11/11 (trang web làm ngoài Javis):** bản điện thoại gọn hơn; trang quản trị phải tự phản biện rồi thiết kế lại.
- **13/11:**
  - bỏ chữ trên tab, giữ lại các nút khác;
  - mũi tên gợi ý chỉ là ">" nhỏ.
- **14/11:** popup chọn model không được nhảy xa khỏi khung.
- **15/11:**
  - hướng dẫn gọn vào nút (i), các bước dễ đọc;
  - tự phản biện UX/UI trước khi thiết kế lại.
- **16/11:**
  - việc của team theo trải nghiệm trang Nhiệm vụ, nhiều icon, ít nút;
  - bấm vào việc đã xong thì có tóm tắt những gì đã làm.
- **17/11:**
  - thông tin việc gập gọn và để xuống dưới, như việc Kanban chạy nền;
  - "Điều phối" đổi thành "Phó nhóm", người tạo nhóm mặc định là "Trưởng nhóm";
  - đã nhắn xử lý một thông báo trong khung chat thì thông báo đó tự tắt;
  - phần chia việc làm dạng tag, trên một dòng;
  - thứ tự tab: Việc, Thông tin, rồi Team (chưa có việc thì mở tab Thông tin).
- **21/11:** repo GitHub đang ghim có nút X rõ ràng, ở khung chat lẫn bảng chọn; thao tác khó chọn nhầm.
- **22/11:** chữ gợi ý ô chat trên điện thoại lên dòng riêng; thông báo có link dài không tràn viền.
- **22/11:** khung Effort thẳng hàng; điện thoại có 3 nút riêng như máy tính.
- **22/11:** thư mục và repo GitHub lên khay phía trên khung chat.
- **27/11:** nút "Javis soạn" và "Gửi" ở khung chat Chatbot chỉ còn icon, tên hiện khi rê chuột.
- **09/12:** thẻ "Cần bạn" mở đầu bằng quyết định, giải quyết ngay trên thẻ; thẻ "Đang chờ" nói chờ cái gì, gỡ được khi AI tự vận hành tắt.
- **15/12:** thẻ "máy kiểm chưa đạt" gọn, dễ đọc: nói kết quả trước, tích chỗ cần làm lại thay vì gõ chữ, lỗi nhỏ không làm phiền chủ, tin báo bấm nút được. Cùng ngày: quyết được ngay trong khung chat, nút chạy thẳng không qua AI, quyết ở đâu thì nơi kia tự cập nhật.
- **14/12 (việc Javis tự theo đuổi ở nền):**
  - trong khung chat chỉ hiện một dòng: việc gì, đang ở trạng thái nào; chi tiết mở tại chỗ bằng mũi tên;
  - không bắt chủ duyệt: không nút xác nhận cách hiểu, không xin phép ghi file, không chờ nghiệm thu; chủ hủy sau nếu chưa đúng ý;
  - lỗi do máy gây ra thì máy tự sửa, không đẩy sang "Cần bạn";
  - việc gì bấm nút được thì cũng ra lệnh được bằng lời trong chat (dừng, tạm dừng, làm tiếp).
- **30/11 (trình sửa file):**
  - thanh menu gọn lại, dùng dropdown nhiều hơn;
  - gạch đầu dòng, danh sách số, checkbox gộp thành một dropdown;
  - đậm, nghiêng trên điện thoại gộp vào dropdown T; nút Xong thành nút OK;
  - Chia sẻ để ngoài;
  - bôi đen chữ thì hiện thanh định dạng nhỏ sát chỗ bôi (đậm, nghiêng, H1, H2, trích dẫn, hai kiểu danh sách).
- **14/12 (trang Ứng dụng, tài khoản đã kết nối):**
  - danh sách tài khoản một khuôn cho mọi số lượng, hiện 5 dòng đầu;
  - ô tích luôn có từ hai tài khoản, không có nút bật chọn nhiều;
  - không chia nhóm tài khoản;
  - nút sửa lỗi và nhãn quyền trên điện thoại phải nhẹ, không đóng khung;
  - quyền phải thấy rõ trên từng dòng, màu chữ theo đúng mức cảnh báo.
- **20/12 (Javis Store):**
  - thẻ gói đã cài chỉ còn nút Gỡ cài đặt, không có nút Tắt;
  - cài gói nào cũng bật luôn, kể cả gói có chạy mã; màn đồng ý vẫn hiện đủ cảnh báo mã.
- **28/12 (chat chạy trên cloud):**
  - đang chạy thì không có dòng thông báo dưới ô nhập: khung chat và nút Dừng đã cho thấy; dòng đó chỉ dành cho lỗi và việc chủ cần làm;
  - lối sang trang của nhà cung cấp là một icon ở cuối bên phải thanh dự án, không kèm chữ, tên hiện khi rê chuột;
  - ô nhập luôn nhận tin trong lúc chạy, và dòng nhỏ dưới tin nói khi nào tin được đọc.
