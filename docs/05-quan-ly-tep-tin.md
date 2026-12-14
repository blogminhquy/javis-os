# Quản lý tệp tin

***Tiếng Việt** · [English](en/05-file-manager.md)*

Trang "Tệp tin" là trình quản lý tệp ngay trong dashboard Javis. Bạn tìm file, duyệt thư mục, mở và sửa file văn bản (.md, .txt...) trực tiếp trên trình duyệt rồi lưu, tải file lên, tải file về (mọi loại file), tải cả thư mục về dạng .zip, tạo thư mục, đổi tên và xoá. Điểm vào luôn là "brain" (bộ não) bạn đang chọn, không cần mở File Explorer hay dùng lệnh.

## Tính năng này là gì

Mỗi brain của Javis thực chất là một thư mục trên máy/VPS chứa toàn bộ tri thức: ghi chú nguồn, Wiki, bộ nhớ, agents, workflows... Trang "Tệp tin" cho bạn xem và chỉnh sửa các file đó một cách trực quan:

- Tìm file trong toàn brain theo **tên** hoặc theo **nội dung**.
- Duyệt cây thư mục (nhấp vào thư mục để đi sâu vào, có breadcrumb để quay lại).
- Mở file để đọc: trình sửa mở **ngay trong trang**, chiếm chỗ danh sách file (không phải cửa sổ bật lên). Đúng trình sửa mà bạn dùng ở khung chat, nên .md có soạn thảo trực quan, thanh định dạng, Lùi/Tiến giữa các note; ảnh, PDF, Excel và Word xem tại chỗ.
- Sửa file dạng chữ (.md, .txt, .json...) rồi bấm lưu.
- Tải file từ máy bạn lên brain, hoặc tải file trong brain về máy (mọi loại file, không riêng .md).
- Tải cả một thư mục về máy: Javis nén thành .zip rồi mới gửi.
- Tạo thư mục mới, tạo file mới, đổi tên, xoá.

## Phạm vi duyệt: tới đâu là hết

Điểm vào mặc định luôn là thư mục gốc của brain đang chọn. Nhưng **trần duyệt** (chỗ nút "↑ Lên" không đi lên được nữa) thì tuỳ cách bạn chạy Javis:

| Cách chạy | Trần duyệt | Ý nghĩa |
|---|---|---|
| Chạy cục bộ, không bắt đăng nhập (localhost) | **Ổ đĩa chứa brain** | Bạn duyệt và sửa được cả file ngoài brain, vì máy là của chính bạn |
| Nghe public / bắt buộc đăng nhập (Docker, VPS) | Thư mục brain | Khoá cứng trong brain, không hở ổ đĩa ra web |
| Đặt `JAVIS_FILES_ROOT=brain` (hoặc `vault`) | Thư mục brain | Khoá trong brain kể cả khi chạy cục bộ |
| Đặt `JAVIS_FILES_ROOT=drive` (hoặc `root`) | Ổ đĩa chứa brain | Ép mở rộng tới ổ đĩa |
| Đặt `JAVIS_FILES_ROOT=<đường dẫn>` | Đúng thư mục đó | Trần tuỳ ý, phải là thư mục có chứa brain |

Vì thế trên máy cá nhân, bấm **↑ Lên** nhiều lần có thể đưa bạn ra ngoài brain tới tận gốc ổ đĩa. Nút **⌂ Brain** đưa bạn về nhà ngay lập tức. Khi đã đứng ở trần, nút **↑ Lên** tự ẩn đi. Javis luôn chặn các đường dẫn cố vượt quá trần (kiểu `../../`), và brain luôn nằm trong trần.

Cách chỉnh biến môi trường xem [Cấu hình .env](16-cau-hinh-env.md).

## Mở ở đâu trong Javis

1. Mở dashboard Javis (mặc định ở cổng 7777).
2. Trên rail điều hướng bên trái, mở nhóm **Bộ não** rồi bấm mục **Tệp tin**.
3. Trang hiện ô tìm kiếm ở trên cùng, dưới đó là thanh công cụ, dưới nữa là danh sách file/thư mục. Lần đầu vào, Javis hiển thị thư mục gốc của brain đang chọn.

Nếu danh sách báo lỗi kiểu "Máy chủ Javis chưa có chức năng Tệp tin", hãy khởi động lại server (chạy `stop-javis.bat` rồi `start-javis.vbs`) và tải lại trang. Xem thêm [Khắc phục sự cố & FAQ](17-khac-phuc-su-co.md).

## Chọn brain đang làm việc

Trình quản lý tệp luôn thao tác trên brain đang được chọn. Bạn đổi brain bằng ô chọn ở góc trái thanh trên cùng của dashboard:

1. Tìm ô danh sách brain trên thanh trên cùng (mặc định là "Brain Default").
2. Bấm vào ô đó và chọn brain bạn muốn. Mỗi brain hiển thị dạng "🧠 tên brain" (kèm số note nếu có).
3. Trang Tệp tin **tự nạp lại** theo brain mới ngay khi bạn đổi, không cần bấm ↻ cũng không cần F5. Cây vault ở cột trái cũng làm mới theo.

Cạnh ô chọn brain còn có ba nút nhỏ:

| Nút | Ý nghĩa |
|---|---|
| ➕ | Tạo brain mới trong thư mục brains |
| 🗑 | Xoá brain đang chọn (phải gõ đúng tên để xác nhận) |
| 📁 | Chọn brain từ folder ngoài bất kỳ |

Về nút 🗑, có ba điều cần nhớ:

- Với brain thật (🧠): xoá **toàn bộ** brain, không phải xoá một file. Hộp xác nhận ghi rõ não này sẽ được chuyển vào **THÙNG RÁC (giữ 30 ngày rồi tự xoá hẳn)**, và việc xoá sẽ **ĐỒNG BỘ sang mọi máy khác**. Bạn phải gõ chính xác tên brain mới xoá được.
- Với mục folder ngoài (📁): nút này chỉ **gỡ khỏi danh sách chọn**, không đụng dữ liệu trên ổ đĩa. Hộp xác nhận nói rõ "Chỉ gỡ khỏi menu chọn não, KHÔNG xoá dữ liệu trên ổ đĩa."
- Brain mặc định không xoá được, Javis báo "Không thể xoá Brain mặc định (não khởi đầu)."

Đừng nhầm nút này với nút "Xoá" từng dòng file bên trong trang Tệp tin. Chi tiết về brain và bộ nhớ xem [Second Brain: bộ nhớ, Wiki, INGEST](13-second-brain-bo-nho-wiki.md).

## Giao diện trang Tệp tin

**Hàng trên cùng - tìm kiếm**, gồm:

- Ô tìm với biểu tượng 🔍, chữ mờ **Tìm file trong toàn brain...**. Có chữ rồi thì hiện nút **✕** (chú thích: "Xoá tìm kiếm").
- Hai chip chọn phạm vi: **Tên** (chú thích: "Tìm theo tên file") và **Nội dung** (chú thích: "Tìm trong nội dung file text"). Mặc định đang ở **Tên**.
- Dòng meta bên phải cho biết trạng thái: lúc rảnh là "Tìm trong toàn brain" (hoặc "Quét nội dung file text" nếu đang ở chip Nội dung), lúc có kết quả là "12 kết quả · tên file".

**Hàng thứ hai - thanh công cụ**, gồm:

- **Breadcrumb** bên trái: bắt đầu bằng "🏠 tên thư mục gốc", rồi lần lượt các thư mục con bạn đang đứng. Bấm vào bất kỳ mắt xích nào để nhảy thẳng về cấp đó.
- Nút **↑ Lên**: lùi lên thư mục cha một cấp. Tự ẩn khi bạn đã ở trần duyệt.
- Nút **⌂ Brain** (chú thích: "Về thư mục brain"): quay thẳng về gốc brain, dù bạn đang lạc ở đâu.
- Nút **+ Thư mục**: tạo thư mục mới.
- Nút **+ File**: tạo file mới (rỗng).
- Nút **⤒ Tải lên**: chọn file từ máy để tải lên (chọn được nhiều file cùng lúc).
- Nút **⤓ Tải thư mục**: nén cả thư mục đang mở thành .zip rồi tải về máy.
- Nút **↻**: tải lại danh sách hiện tại.

Bên dưới là danh sách. Mỗi dòng gồm biểu tượng loại file, tên, dung lượng (với file), và một nhóm nút thao tác. Nhóm nút này luôn hiện (hơi mờ) và rõ hẳn khi bạn rê chuột vào dòng; trên máy tính bảng nó hiện rõ sẵn vì màn hình cảm ứng không có thao tác rê chuột.

**Trên điện thoại** màn hình hẹp nên trang được xếp gọn lại:

- Thanh phía trên chỉ còn một dòng: nút **Lên**, đường dẫn (vuốt ngang để xem phần bị khuất), nút **+** và nút **⋯**. Chạm **+** để chọn Thư mục, File hoặc Tải lên. Chạm **⋯** để về thư mục Brain, tải cả thư mục hoặc làm mới danh sách.
- Mỗi hàng là tên file (dài thì xuống tối đa hai dòng), dung lượng ghi nhỏ ngay bên dưới, và một nút **⋯** ở cuối hàng. Chạm vào tên là mở file hoặc vào thư mục. Chạm **⋯** thì hiện menu: Sửa hoặc Xem, Đổi tên, Tải, Xoá.
- Kết quả tìm kiếm cũng theo cách này.

Các nút vẫn là những nút trên máy tính, chỉ gom vào menu cho đỡ chật.

## Cách dùng (từng bước)

### Tìm file trong toàn brain

1. Bấm vào ô **Tìm file trong toàn brain...** ở trên cùng trang.
2. Chọn phạm vi: chip **Tên** để khớp tên file, chip **Nội dung** để quét chữ bên trong file.
3. Gõ từ khoá. Javis tự tìm sau khi bạn ngừng gõ một chút; muốn tìm ngay thì nhấn **Enter**.
4. Danh sách bên dưới đổi thành kết quả tìm kiếm. Mỗi dòng gồm: tên file, đường dẫn của nó, đoạn trích (nếu tìm theo nội dung), và nhãn loại khớp - **Tên file** hoặc **Trong nội dung · dòng 42**.
5. Bấm nút **Mở** (hoặc bấm thẳng vào tên file) để mở file đó ngay.
6. Bấm nút **⤓ Tải** để tải thẳng file đó về máy, khỏi cần đi vào thư mục chứa nó.
7. Bấm nút **Vị trí** để nhảy về thư mục chứa file, Javis cuộn tới đúng dòng và tô sáng nó.
8. Xoá hết chữ trong ô tìm (hoặc bấm **✕**, hoặc nhấn **Esc**) để quay lại danh sách thư mục.

Vài điều nên biết về tìm kiếm:

- Phạm vi quét luôn là **gốc brain**, kể cả khi trần duyệt của bạn đang mở tới cả ổ đĩa. Javis cố ý không quét cả ổ đĩa vì sẽ rất chậm.
- Tìm theo **tên** không phân biệt dấu tiếng Việt: gõ `bao cao` vẫn ra `báo-cáo.md`. Áp dụng cho mọi loại file.
- Tìm theo **nội dung** chỉ quét file dạng chữ (.md, .txt, .json, .yaml, .csv, .py, .js...), bỏ qua file nặng hơn 1MB, và bỏ qua các thư mục kỹ thuật `.git`, `node_modules`, `__pycache__`, `.obsidian`, `.trash`, `.venv` cùng mọi thư mục ẩn.
- Chế độ **Nội dung** cần ít nhất 2 ký tự. Gõ 1 ký tự thì Javis nhắc "Nhập ít nhất 2 ký tự để tìm trong nội dung."
- Không có kết quả thì hiện `Không tìm thấy file phù hợp với "<từ khoá>".`
- Ô **Tìm note...** ở cột VAULT bên trái dùng chung đường tìm này từ bản **0.52.9**. Trước đó nó tự bò cả vault từ trình duyệt, mỗi thư mục một lượt hỏi máy chủ, nên qua mạng tới VPS thì chậm hẳn so với ô tìm ở trang này. Nay hai ô nhanh như nhau.

### Duyệt thư mục

1. Bấm vào **tên thư mục** (dòng có biểu tượng 📁) để đi vào trong.
2. Dùng breadcrumb ở trên, nút **↑ Lên**, hoặc nút **⌂ Brain** để quay ra.
3. Bấm vào **tên file** (hoặc biểu tượng của nó) cũng mở file luôn: file chữ, ảnh, PDF, Excel (.xlsx, .xlsm) và Word (.docx) mở trong trình sửa ngay tại trang, các loại còn lại mở ở tab mới.
4. Thư mục trống thì danh sách hiện "Thư mục trống."

### Mở và sửa file văn bản

1. Rê chuột vào dòng file, bấm nút **Sửa**. (Hoặc bấm thẳng vào tên file.)
2. Trình sửa mở **ngay trong trang**, thế chỗ danh sách file - không phải cửa sổ bật lên đè lên màn hình. Đây đúng là trình sửa bạn vẫn dùng khi mở file từ khung chat, nên mọi thứ giống hệt: với file dạng chữ (.md, .txt, .json, .yaml, .yml, .csv, .js, .ts, .py, .html, .css, .toml, .ini, .log, .sh, .bat, .xml, .svg, .env) có ô soạn thảo, và riêng .md có thêm hai chế độ **Sửa** (soạn trực quan như Word) / **Nguồn** (markdown thô) cùng thanh định dạng. File `.html` mở ở chế độ **Xem trước**: trang chạy thật như mở bằng trình duyệt (ảnh, CSS, JS đặt cạnh file theo đường dẫn tương đối vẫn hiện đủ), bấm **Mã nguồn** để xem và sửa code. Sửa xong bấm lại Xem trước là thấy thay đổi ngay, chưa cần lưu. Trang chạy trong khung cách ly nên không đọc được dữ liệu của Javis; trang nào tự tải file dữ liệu lúc chạy (kiểu `fetch("./data.json")`) thì dùng nút **↗** mở tab mới hoặc link Chia sẻ.
3. Sửa xong bấm **💾 Lưu** (hoặc `Ctrl` + `S`). Khi lưu thành công, nút đổi thành **✓ Đã lưu** rồi trở lại như cũ.
4. Bấm **✕** (hoặc phím `Esc`) để đóng và quay lại danh sách file. Danh sách tự nạp lại, nên file bạn vừa đổi tên hay xoá ngay trong trình sửa hiện đúng trạng thái mới.
5. Thanh trên trình sửa còn có: đổi tên, xoá, **↗** mở tab mới, **⤓ Tải** về máy, và nút phóng to toàn màn hình.
6. **Số từ và số ký tự** hiện ở cuối thanh công cụ, tự cập nhật khi bạn gõ. Ghi chú `.md` chỉ đếm chữ hiện ra, không tính ký hiệu định dạng (`#`, `**`, đường link). Rê chuột vào con số để xem số ký tự không tính khoảng trắng.

**Khối "Thuộc tính" ở đầu note .md.** Nếu file mở đầu bằng khối `---` (frontmatter: `type`, `status`, `created`...), Javis hiện nó thành một khối riêng, **khoá lại không cho sửa** trong chế độ Sửa. Đó là metadata chứ không phải văn bản, và khoá lại chính là thứ giữ cho nó nguyên vẹn từng ký tự sau mỗi lần lưu. Muốn sửa metadata thì chuyển sang chế độ **Nguồn**.

### Lùi về / Tiến lên giữa các note

Đọc một note wiki là đi theo chuỗi liên kết: bấm một `[[wikilink]]` là sang note khác. Hai nút mũi tên **‹ ›** ở **góc trên bên trái**, ngay trước tên file, đưa bạn đi lại trên vệt đó - đúng như nút Lùi/Tiến của trình duyệt.

- **Bấm mũi tên trái** để quay lại note vừa đọc, **mũi tên phải** để tiến lên lại.
- **Rê chuột vào nút là biết sẽ tới đâu.** Tooltip gọi thẳng tên file, ví dụ "Lùi về: Bát Giác Offer.md". Đi sâu bốn năm tầng liên kết thì nhớ mình từ đâu tới là chuyện không dễ, nên nút nói hộ.
- **Hết chỗ để đi thì nút mờ đi chứ không biến mất.** Nút ẩn hiện làm thanh tiêu đề nhảy, và bạn sẽ không bao giờ biết là có nút đó.
- **Phím tắt: `Alt` + `←` và `Alt` + `→`.** Chuột có nút lùi/tiến bên hông cũng dùng được luôn.
- Vệt đường đi **giữ nguyên khi bạn đóng trình sửa** rồi mở lại (đóng ra để chat về chính note đó là chuyện thường), và **tự xoá khi bạn đổi sang brain khác** - vì mọi bước trong vệt đều thuộc brain cũ.
- Đang đứng giữa vệt mà mở một note mới thì phần phía trước bị cắt, y như trình duyệt.

**Rời một file đang sửa dở thì Javis tự lưu trước.** Bấm mũi tên, bấm một wikilink, hay bấm file khác trong cây - nếu bạn có sửa gì mà chưa bấm Lưu, Javis lưu lại rồi mới đi. Nếu lưu hỏng (mất mạng, file bị khoá) thì **Javis không đi đâu cả** và nút Lưu hiện lỗi, để bài bạn vừa viết không bị vứt đi âm thầm. File bạn chỉ mở ra đọc rồi rời đi thì không bị ghi lại gì cả.

**Mở file nào thì Javis làm việc trên file đó.** Ngay khi mở một file văn bản để sửa, Javis tự **ghim** file đó vào khung chat: một thẻ màu cam hiện phía trên thanh nhập, ghi tên file kèm dòng "đang mở - bấm để sửa tiếp". Từ lúc đó bạn hỏi gì thì Javis cũng đã có sẵn file đó làm đầu vào, khỏi phải dán đường dẫn hay mô tả lại. Bảo "dọn lại phần quá hạn giúp anh" hay "viết thêm mục kết luận" mà không nói file nào thì Javis ghi thẳng vào chính file đang mở.

Thẻ ghim khác thẻ file đính kèm ở ba chỗ:
- **Chỉ có một.** Mở file khác là thẻ đổi theo file mới, không cộng dồn.
- **Không mất sau khi gửi.** File đính kèm gửi xong là biến mất; thẻ ghim ở lại suốt cuộc trò chuyện vì nó là file bạn đang làm việc trên đó. Đóng cửa sổ sửa cũng không bỏ ghim - đóng ra để quay sang chat về chính file đó là chuyện thường.
- **Bấm vào thẻ là quay lại sửa file đó.** Đóng trình sửa rồi chat vài lượt, muốn sửa tiếp thì bấm thẳng vào thẻ (hoặc chọn thẻ bằng phím Tab rồi Enter) - file mở lại trong trình sửa, cây vault bên trái tự xổ tới đúng nhánh chứa nó, khỏi đi tìm lại từ đầu. Nếu file đang mở sẵn thì Javis chỉ đưa bạn về đó chứ không nạp lại, nên chữ đang gõ dở không mất. Trên điện thoại, thẻ mở file trong khung sửa bung giữa màn hình. Bấm dấu **✕** trên thẻ vẫn là bỏ ghim chứ không mở file.

Bỏ ghim bằng cách bấm **✕** trên thẻ. Ghim cũng tự bỏ khi bạn đổi sang brain khác hoặc xoá chính file đang ghim, và nó sống qua F5 nên tải lại trang không mất mạch làm việc.

Lưu ý:
- Nút **Sửa** chỉ xuất hiện với các loại file văn bản nêu trên.
- File lớn hơn 2MB sẽ không mở để xem trong trình duyệt. Javis báo bạn tải về thay vì mở.
- Nếu file là dạng nhị phân (không phải văn bản), trình sửa đề nghị **⤓ Tải** về thay vì hiển thị ô soạn thảo.

### Chữa file .md hỏng từ bản cũ

Bản Javis **trước 0.33.4** có một lỗi âm thầm: mở note `.md` trong trình sửa trực quan rồi bấm Lưu là khối `---` ở đầu note (frontmatter: `type`, `status`, `created`...) bị biến thành `* * *`, và mỗi lần mở ra sửa lại thêm một lớp dấu gạch chéo vào chữ (`1.` → `1\.` → `1\\.`). File vẫn mở được, nhưng metadata coi như mất - Javis, dataview và Obsidian đều đọc trượt từ đó.

Bản này đã bịt đường đó. Với file lỡ hỏng rồi:

1. Vào trang **Tệp tin**. Javis tự soi cả brain một lượt ngay khi bạn vào. **Không có file nào hỏng thì không hiện gì cả** - im lặng là tin tốt.
2. Có thì hiện một khung vàng ở đầu trang, kèm danh sách file và hỏng ở chỗ nào.
3. Bấm **Chữa hết N file**. Javis dựng lại khối thuộc tính và gỡ dấu gạch chéo thừa, rồi báo lại số file đã chữa.

Từ 0.52.8, brain nào soi ra **sạch** thì Javis nhớ và **thôi soi lại** ở những lần mở trang sau. Vòng soi này đọc toàn bộ file `.md` của brain, nên với brain vài nghìn note nó làm trang Tệp tin mở chậm hẳn và cả ô tìm kiếm cũng ì theo. Vết hỏng thì do một bản không còn tồn tại gây ra, nên sạch một lần là sạch hẳn. Brain còn file hỏng thì vẫn soi lại mỗi lần vào, tới khi bạn bấm chữa. Chép một vault cũ từ máy khác vào và muốn soi lại thì mở `/files/md-hong?force=1`.

Javis chỉ sửa thứ mà **chỉ lỗi đó mới tạo ra được**: khối `* * *` ở ngay đầu file kẹp giữa toàn dòng trông như metadata, và chuỗi từ hai dấu gạch chéo trở lên. Đường kẻ ngang giữa bài, file có frontmatter còn lành, hay một dấu gạch chéo lẻ bạn cố ý gõ - đều không bị đụng tới.

### Khi link trỏ trượt: Javis đi tìm hộ

Đường dẫn trong chat có lúc lệch tên file trên đĩa - hay gặp nhất là chat ghi có dấu ("Kế hoạch...") còn file lưu không dấu ("Ke Hoach..."). Trước đây bấm vào là rơi vào một trang trống ghi "Không phải thư mục". Nay:

- Đường dẫn trỏ vào **một file** (dù trông như tên thư mục) thì Javis mở thẳng file đó ra sửa.
- Đường dẫn **không có gì ở đó** thì Javis mở thư mục gần nhất còn tồn tại, nói rõ đã tìm cái gì, rồi **tự dò cả brain theo tên** (không phân biệt dấu tiếng Việt) và bày ra danh sách file tên gần giống - bấm một phát là mở.
- Mở file trực tiếp trong trình sửa mà không thấy file cũng vậy: trình sửa gợi ý luôn các file tên gần giống thay vì báo lỗi rồi thôi.

### Xem ảnh và PDF ngay trong dashboard

1. Rê chuột vào dòng file ảnh (.png, .jpg, .jpeg, .gif, .webp, .bmp, .ico) hoặc .pdf, bấm nút **Xem** (chú thích: "Xem trước"). Bấm thẳng vào tên file cũng ra kết quả y hệt.
2. Ảnh hiện luôn trong trình sửa; PDF nhúng vào khung đọc ngay tại chỗ.
3. Trên thanh còn có **↗** để mở file ở tab riêng và **⤓ Tải** để tải về máy. Bấm **✕** (hoặc `Esc`) để quay lại danh sách.

Các loại file còn lại (video, file nén, file dữ liệu...) không có nút Sửa cũng không có nút Xem, mà có nút **Mở** (chú thích: "Mở trong tab mới"). Nói cách khác, mỗi dòng file luôn có đúng một nút xem/mở, chỉ khác tên tuỳ loại.

### Xem Excel, Word và PDF ở mức cơ bản

Javis mở được ba loại file này để **xem**, không sửa. Bấm **Xem** ở dòng file, hoặc bấm vào link file trong khung chat.

- **Excel (.xlsx, .xlsm):** hiện thành bảng. Chữ cái cột và số hàng luôn đứng yên khi bạn cuộn, hàng tiêu đề mà file đã cố định cũng đứng yên. Các sheet nằm thành hàng nút ở dưới, vuốt ngang để chọn. Chạm vào một ô để đọc hết nội dung ô đó ở thanh phía trên. Số, phần trăm, tiền và ngày hiện theo định dạng của file. Bảng tải từng đợt 200 hàng khi bạn cuộn xuống, tối đa 5.000 hàng và 200 cột mỗi sheet.
- **Word (.docx):** hiện tiêu đề, đoạn văn, chữ đậm nghiêng, danh sách đánh số và bảng, chữ tự xuống dòng theo bề ngang màn hình. Hình trong file chỉ hiện thành ô ghi "Hình ảnh".
- **PDF:** trên máy tính và iPhone vẫn là trình xem của trình duyệt như trước, có thêm nút chuyển **Bản gốc / Bản đọc** (trên điện thoại nút này nằm trong menu **...**). Điện thoại Android không xem được PDF trong trang nên Javis mở thẳng **Bản đọc**: chỉ có chữ của từng trang, dễ đọc trên màn hình hẹp. Trang nào là ảnh chụp thì ghi rõ không có chữ; bấm **Mở bản gốc** để xem bằng ứng dụng PDF của máy.

Chưa xem được: file đời cũ (.xls, .doc), file có mật khẩu, biểu đồ, hình, màu ô và ô gộp trong Excel. Gặp các trường hợp đó Javis nói lý do và để sẵn nút tải về.

### Tạo file mới

1. Bấm **+ File** trên thanh công cụ.
2. Nhập tên file, nhớ kèm đuôi. Ví dụ: `ghi-chu.md`.
3. Javis tạo file rỗng ngay trong thư mục hiện tại. Bạn có thể bấm **Sửa** để nhập nội dung.

### Tạo thư mục mới

1. Bấm **+ Thư mục**.
2. Nhập tên thư mục.
3. Thư mục mới xuất hiện trong thư mục hiện tại.

### Tải file lên

1. Bấm **⤒ Tải lên**.
2. Chọn một hoặc nhiều file từ máy của bạn.
3. Javis tải lần lượt vào thư mục hiện tại rồi làm mới danh sách.

Nếu trong thư mục đã có file trùng tên, Javis tự thêm hậu tố số vào tên file mới (ví dụ `bao-cao_1.pdf`) để không ghi đè file cũ.

### Tải file về máy

1. Bấm nút **⤓ Tải** ở dòng file.
2. File về máy theo cơ chế tải xuống của trình duyệt, giữ nguyên tên gốc kể cả tên tiếng Việt có dấu.

Nút này có ở **mọi loại file**, không riêng .md: ảnh, PDF, video, file nén, bảng tính, file dữ liệu đều tải về được. Kết quả tìm kiếm cũng có nút **⤓ Tải** ngay cạnh nút Mở, nên tìm thấy là tải được luôn, không cần đi vào thư mục chứa nó.

Cửa sổ xem/sửa file cũng luôn có nút **⤓ Tải** trên đầu, kể cả khi file đang mở ở chế độ sửa (trước đây file sửa được chỉ có nút Lưu).

### Tải cả thư mục về máy (nén .zip)

Có hai đường, dùng đường nào cũng ra kết quả như nhau:

- Bấm **⤓ Zip** ở dòng thư mục trong danh sách.
- Đi vào thư mục đó rồi bấm **⤓ Tải thư mục** trên thanh công cụ.

Javis đo thư mục trước, rồi nén toàn bộ bên trong (giữ nguyên cây thư mục con) thành một file .zip đặt theo tên thư mục, ví dụ `attachments.zip`. Vài điều nên biết:

- Trong lúc nén, cuối màn hình hiện một dòng báo "Đang nén..." kèm số file và dung lượng, bên dưới là thanh tiến độ với số phần trăm đã nén xong. Đây là số thật Javis đếm trong lúc nén, không phải ước lượng. Thư mục lớn có thể mất vài chục giây tới vài phút, và trình duyệt chưa hiện thanh tải cho tới khi nén xong. Dòng báo tự tắt khi file bắt đầu tải về; chạm vào nó để tắt sớm.
- Thư mục nặng hơn 200MB thì Javis hỏi lại trước khi nén, kèm số file và dung lượng ước tính, để bạn khỏi ngồi chờ oan.
- Trần an toàn là 20.000 file hoặc 2GB. Vượt trần Javis báo thẳng và đề nghị bạn tải từng thư mục con - rào này để một cú bấm nhầm ở thư mục gốc ổ đĩa không kéo cả ổ đĩa vào file nén.
- Thư mục rỗng thì Javis báo không có gì để tải thay vì đưa bạn một file .zip trống.
- Thư mục con rỗng vẫn được giữ trong file .zip.

Cây file bên trang ghi chú cũng có nút **⤓** y hệt: đứng ở file thì tải file, đứng ở thư mục thì tải cả thư mục dạng .zip.

### Đổi tên

1. Rê chuột vào dòng file hoặc thư mục, bấm **Đổi tên**.
2. Nhập tên mới rồi xác nhận. Bỏ trống hoặc giữ nguyên tên cũ thì không có gì thay đổi.

Ký tự lạ trong tên sẽ được Javis thay bằng dấu gạch dưới cho an toàn, nên tên thực tế có thể khác nhẹ so với tên bạn gõ. Chữ tiếng Việt có dấu, dấu chấm, gạch ngang, gạch dưới, khoảng trắng và ngoặc đơn thì được giữ nguyên.

### Xoá

1. Rê chuột vào dòng cần xoá, bấm **Xoá** (nút màu cảnh báo).
2. Javis hỏi xác nhận: `Xoá "<tên>"? Không thể hoàn tác.` Bấm đồng ý mới xoá.
3. Với thư mục, thao tác xoá sẽ xoá luôn toàn bộ file bên trong.

Cảnh báo: thao tác xoá không có thùng rác, không hoàn tác được. Hãy chắc chắn trước khi xác nhận. Javis không cho phép xoá thư mục gốc của brain cũng như thư mục trần duyệt, báo "Không thể xoá thư mục gốc / brain".

### Chia sẻ một file ra ngoài (link `/s/`)

Trong khung mở file có nút **Chia sẻ**: nó cho ra một đường link gửi cho ai người đó cũng xem được, không cần đăng nhập Javis. File `.md` hiện thành trang đã dựng sẵn (đậm, nghiêng, ảnh), còn file `.html` thì **chạy thật** như một app nhỏ.

Trang chia sẻ chạy trong một hộp cách ly: script trong đó không đọc được cookie đăng nhập của bạn và không gọi được API của Javis. Đó là điều kiện để dám mở một file `.html` do AI viết ra cho người lạ xem. Cái giá của nó là ba điều cần biết khi làm app để chia sẻ:

- **Đọc dữ liệu bằng đường dẫn tương đối** (`./data.json`), đừng trỏ vào `/files/raw`. Link chia sẻ phục vụ được các file nằm **cạnh** trang; còn `/files/raw` đòi cookie đăng nhập nên người xem nhận lỗi 401 và app hiện trống trơn.
- **Để app trong một thư mục riêng** (`apps/bang-gia/index.html` cùng dữ liệu của nó), đừng để ngay gốc brain. Chỉ trang nằm trong thư mục riêng mới được đọc file dữ liệu bên cạnh, vì "thư mục" của một trang ở gốc brain chính là cả kho ghi chú của bạn.
- **Lưu tạm (localStorage) vẫn dùng được** nhưng chỉ sống tới khi đóng tab. Javis tự vá chỗ này khi phục vụ trang, nên app không bị chết giữa chừng như trước; đừng để trong đó thứ người xem không được phép mất.

Thu hồi link: bấm lại nút Chia sẻ rồi chọn thu hồi. Link chết ngay, và mọi file kèm theo nó cũng ngừng phục vụ.

Mọi link đang sống nằm ở trang **Chia sẻ**. Mỗi link có một **tên** tự lấy theo tiêu đề file: thẻ `<title>` của trang `.html`, `title:` hoặc dòng `#` đầu tiên của ghi chú `.md`. File không có tiêu đề thì lấy tên file, riêng `index.html` lấy tên thư mục chứa nó, nên năm app nhỏ không còn cùng hiện là "index.html". Bấm **Đổi tên** để đặt tên khác; để trống là quay về tên theo tiêu đề. Đổi tên không đổi đường link đã gửi đi. Ô tìm kiếm tìm theo tên link, tên file và thư mục.

## Hai thư mục là vùng cache, đừng để dữ liệu quý ở đó

`attachments/` và `inbox/` của mỗi brain được Javis coi là **vùng cache**, không phải kho lưu trữ:

- File trong hai thư mục đó quá **30 ngày** sẽ tự bị dọn, và nếu tổng dung lượng vượt trần **300MB** thì Javis dọn từ cũ tới mới cho tới khi xuống dưới trần.
- Riêng ghi chú `.md` lỡ nằm trong hai thư mục đó thì được chừa ra, không bị dọn.
- Muốn tắt hẳn việc tự dọn, đặt `enabled: false` ở khoá `media` trong `settings.json`. Ngưỡng ngày và dung lượng cũng chỉnh ở đó.
- Ảnh cũ đã hết hạn khi hiện lại trong hội thoại sẽ thành một ô xám viền đứt ghi **"Ảnh đã hết hạn"** thay vì biểu tượng ảnh vỡ.

Kết luận thực dụng: tài liệu bạn muốn giữ lâu dài thì chuyển sang thư mục nguồn hoặc Wiki của brain, đừng để nằm trong `attachments/` hay `inbox/`.

## Bảng tra nhanh nút và trạng thái

| Bạn muốn | Bấm | Ghi chú |
|---|---|---|
| Tìm file theo tên | Ô tìm + chip `Tên` | Không phân biệt dấu tiếng Việt |
| Tìm chữ trong file | Ô tìm + chip `Nội dung` | Chỉ file text, bỏ file >1MB, cần ≥2 ký tự |
| Mở kết quả tìm | `Mở` | Hoặc bấm thẳng vào tên |
| Nhảy tới thư mục chứa file | `Vị trí` | Cuộn tới và tô sáng dòng đó |
| Thoát tìm kiếm | `✕` hoặc phím `Esc` | Về lại danh sách thư mục |
| Vào thư mục | Tên thư mục (📁) | Có breadcrumb để quay ra |
| Lùi một cấp | ↑ Lên | Tự ẩn khi đã ở trần duyệt |
| Về gốc brain | ⌂ Brain | Cần khi bạn duyệt lạc ra ngoài brain |
| Làm mới danh sách | ↻ | Đổi brain thì tự làm mới, không cần bấm |
| Đọc/sửa file chữ | Sửa → 💾 Lưu | Chỉ với file văn bản, dưới 2MB |
| Xem ảnh / PDF / Excel / Word | Xem | Kèm nút ↗ Tab mới và ⤓ Tải |
| Mở file loại khác | Mở | Mở ở tab mới |
| Tạo file rỗng | + File | Nhớ gõ đuôi, vd `.md` |
| Tạo thư mục | + Thư mục | |
| Đưa file từ máy vào | ⤒ Tải lên | Chọn được nhiều file |
| Lấy file về máy | ⤓ Tải | Có ở MỌI loại file, cả trong kết quả tìm kiếm |
| Lấy cả thư mục về máy | ⤓ Zip (ở dòng thư mục) hoặc ⤓ Tải thư mục (thanh công cụ) | Nén .zip; trần 20.000 file / 2GB |
| Đổi tên | Đổi tên | Ký tự lạ bị thay bằng `_` |
| Xoá | Xoá | Có hỏi xác nhận, không hoàn tác |

## Mẹo

- Không nhớ file nằm ở đâu thì đừng duyệt tay: gõ vào ô tìm là nhanh nhất. Nhớ mang máng nội dung thì chuyển sang chip **Nội dung**, nó tìm cả trong thân file.
- File Wiki và ghi chú trong vault đều là .md, nên bạn có thể sửa nhanh ngay tại đây thay vì mở app khác. Nhưng nếu chỉ chỉnh nội dung tri thức, thường tiện hơn khi để Javis làm qua trò chuyện. Xem [Trò chuyện & giọng nói](02-tro-chuyen-va-giong-noi.md) và [Second Brain: bộ nhớ, Wiki, INGEST](13-second-brain-bo-nho-wiki.md).
- Đặt tên file mô tả rõ ý chính, tránh tên chung chung. Điều này giúp bạn và Javis tìm lại dễ hơn.
- Muốn đưa một bài viết, ảnh chụp kiến thức hay tài liệu vào cho Javis tiêu hoá, hãy tải lên thư mục nguồn của brain rồi yêu cầu Javis xử lý trong khung trò chuyện.
- Trên máy cá nhân bạn duyệt được ra cả ổ đĩa, nên hãy nhìn breadcrumb trước khi xoá. Thấy "🏠" không phải tên brain của bạn là đang đứng ngoài brain.
- Trước khi thao tác hàng loạt, kiểm tra lại đang đứng đúng brain qua ô chọn brain trên thanh trên cùng. Sửa nhầm brain là lỗi hay gặp nhất.

## Sự cố thường gặp

**Danh sách báo "Máy chủ Javis chưa có chức năng Tệp tin".** Server đang chạy bản cũ chưa có tính năng này. Khởi động lại server (`stop-javis.bat` rồi `start-javis.vbs`) và tải lại trang.

**Báo "Phiên đăng nhập hết hạn" hoặc lỗi 401.** Tải lại trang và đăng nhập lại. Xem [Bảo mật & tài khoản](14-bao-mat-tai-khoan.md).

**Bấm ↑ Lên mà không thấy nút đâu.** Bạn đã ở trần duyệt rồi, nút tự ẩn. Bấm **⌂ Brain** để về gốc brain.

**Duyệt lạc ra ngoài brain, không biết đường về.** Bấm **⌂ Brain**. Đây đúng là hành vi thiết kế khi chạy cục bộ: trần duyệt là ổ đĩa chứ không phải thư mục brain. Muốn khoá cứng trong brain thì đặt `JAVIS_FILES_ROOT=brain` rồi khởi động lại server.

**Tìm kiếm không ra file mà bạn biết chắc là có.** Ba nguyên nhân hay gặp: file nằm ngoài gốc brain (tìm kiếm chỉ quét trong brain); file nằm trong thư mục bị bỏ qua như `.git`, `node_modules`, `.trash`; hoặc bạn đang ở chip **Nội dung** mà file đó không phải dạng chữ hay nặng hơn 1MB. Thử đổi sang chip **Tên**.

**Tìm kiếm báo "Cần ít nhất 2 ký tự".** Chế độ **Nội dung** cần từ khoá dài tối thiểu 2 ký tự. Gõ thêm một ký tự nữa, hoặc chuyển sang chip **Tên**.

**Mở file báo "File quá lớn để xem (>2MB) - hãy tải về".** File vượt giới hạn xem trực tiếp. Dùng nút **Tải** để tải về máy rồi mở bằng phần mềm phù hợp.

**Mở file báo "File nhị phân - không xem được dạng văn bản".** File không phải văn bản (ví dụ file nén, file dữ liệu). Không sửa được trong trình duyệt, chỉ tải về.

**Tải thư mục báo "Thư mục quá lớn để nén".** Thư mục vượt trần an toàn 20.000 file hoặc 2GB. Đi vào trong rồi tải từng thư mục con. Hay gặp nhất khi bạn đứng ở thư mục gốc ổ đĩa chứ không phải trong brain - nhìn breadcrumb để kiểm tra.

**Tải thư mục báo "không có file nào để tải".** Thư mục rỗng. Javis không tạo file .zip trống.

**Bấm Tải mà không thấy file về đâu.** Kiểm tra thư mục Downloads của trình duyệt, và xem trình duyệt có chặn tải xuống tự động không. Riêng thư mục lớn cần vài giây để nén trước khi trình duyệt bắt đầu nhận file.

**Sửa xong bấm Lưu nhưng nút hiện "⚠ Lỗi".** Lưu thất bại. Thử lại; nếu vẫn lỗi, kiểm tra quyền ghi của thư mục brain và tình trạng ổ đĩa, hoặc xem [Khắc phục sự cố & FAQ](17-khac-phuc-su-co.md).

**Không thấy file vừa tải lên hoặc vừa tạo.** Bấm **↻** để làm mới danh sách. Nếu vẫn không thấy, kiểm tra bạn có đang đứng đúng thư mục và đúng brain hay không.

**Ảnh trong attachments biến mất.** Rất có thể ảnh đã quá 30 ngày hoặc thư mục vượt trần 300MB nên bị dọn tự động. Xem mục "Hai thư mục là vùng cache" bên trên.

**Lỡ xoá nhầm file.** Không có thùng rác trong trình quản lý này, thao tác xoá không hoàn tác được. Nếu brain của bạn được đặt trong thư mục có sao lưu git, có thể khôi phục từ đó; ngoài ra thì file đã mất. Xem [Sao lưu brain lên GitHub](18-sao-luu-github.md).

**Lỡ xoá nhầm cả một brain.** Cái này thì cứu được: brain bị xoá vào thùng rác và giữ 30 ngày trước khi mất hẳn.

## Liên quan

- [Second Brain: bộ nhớ, Wiki, INGEST](13-second-brain-bo-nho-wiki.md) - cấu trúc bên trong một brain.
- [Sao lưu brain lên GitHub](18-sao-luu-github.md) - giữ lịch sử thay đổi và cứu file lỡ xoá.
- [Task & Dataview trong note](19-task-va-dataview.md) - viết task và bảng truy vấn trong file .md.
- [Cấu hình .env](16-cau-hinh-env.md) - biến `JAVIS_FILES_ROOT` và các biến khác.
- [Khắc phục sự cố & FAQ](17-khac-phuc-su-co.md)
