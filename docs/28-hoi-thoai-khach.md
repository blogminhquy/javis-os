# Chatbot (hòm thư bot, tài khoản bot, tạo chatbot)

***Tiếng Việt** · [English](en/28-customer-conversations.md)*

Mọi tin khách nhắn cho **bot chuyên trách** (Telegram hoặc Zalo Bot) và cho **tài khoản Zalo cá nhân** đã nối đều được gom về một hộp thư trong Javis. Bạn đọc lại cuộc trò chuyện giữa khách và bot, thấy cuộc nào bot đang bí, và **tiếp quản** một cuộc chat khi cần người thật.

Từ bản 0.61.0 trang này gộp luôn phần Chatbot: **một mục trên thanh bên, bốn tab** (Hội thoại, Bot, Kênh, Thống kê; tab Hội thoại tên cũ là Hòm thư bot, đổi tên và làm lại giao diện ở 0.372.0), và bạn **trả lời khách ngay trong tab Hội thoại**.

## Mở ở đâu trong Javis

Thanh điều hướng bên trái, nhóm **Năng lực**, mục **Chatbot**. Trong trang có bốn tab:

- **Hội thoại**: mọi tin khách, ai đang lo cuộc chat nào, trả lời, nhờ Javis soạn.
- **Bot**: nhân viên A.I. đứng trực các kênh. Kênh đã có bot hiện thành chip trên thẻ bot; bấm chip để sửa hoặc xoá kênh đó. Xem [Chatbot](25-chatbot.md).
- **Kênh**: mọi nick và Page, bot nào trực, bật tắt A.I. từng nhóm hay người.
- **Thống kê**: A.I. và bạn đã trả lời bao nhiêu, khách chờ bao lâu.

Nói bằng lời cũng được: "mở hộp thư khách", "hòm thư bot", "tài khoản bot", và "mở chatbot" vẫn tới đúng tab Bot. Nói "hội thoại" trần vẫn ra trang Trò chuyện như trước.

## Mô hình

Bốn khái niệm, đọc một lần rồi khỏi đoán:

| | Là gì |
|---|---|
| **Chatbot** | Một nhân viên AI: Agent, brain riêng, mức quyền, và những tài khoản kênh nó đứng trực (một bot trực được nhiều tài khoản). |
| **Kênh** | Nơi khách nhắn tới. Mỗi kênh có nhiều **tài khoản**: một token bot Telegram, một token Zalo Bot, một tài khoản Zalo cá nhân đã quét QR. Sau này thêm Zalo OA, Facebook, Web Chat. |
| **Hội thoại** | Một phiên trao đổi với một khách (hoặc một nhóm) trên một kênh. |
| **Hòm thư bot** | Nơi AI và người thật cùng vận hành hội thoại: đọc, tiếp quản, trả lại AI. |

Bên dưới, mọi kênh đều đưa tin về **một khuôn chung** rồi vào cùng một kho: tài khoản kênh, khách, hội thoại, tin. Hòm thư bot không cần biết tin đến từ Telegram hay Zalo.

## Tab Hội thoại

Từ 0.372.0 (Chatbot v5) máy tính chia **ba cột**: danh sách khách bên trái, khung chat ở giữa, bảng **Thông tin** bên phải. Từ 0.397.0 bảng Thông tin **đóng sẵn** để khung chat rộng, bấm nút ⓘ ở góc phải đầu cuộc chat mới mở (Javis nhớ lựa chọn của bạn trên trình duyệt đó); màn hẹp hơn 1200px thì bảng trượt đè lên khung chat. Chữ trên máy tính cũng gọn lại: danh sách 14px, tin nhắn 15px, và tin nằm trong một cột giữa vừa tầm mắt.

**Trên điện thoại** (từ 0.397.0): không còn chữ "Chatbot" ở đầu trang, bốn tab chỉ còn icon (giữ ngón tay hay đọc màn hình vẫn nghe tên tab). Mở một cuộc chat là nó **chiếm cả màn hình**: một hàng đầu gồm nút quay lại, tên khách, kênh, và một **nút chế độ** màu tím (ví dụ "A.I. trả lời ▾"). Bấm nút đó là một bảng trượt từ dưới lên với ba chế độ, mỗi cái một dòng giải thích, cùng **Thông tin khách và cài đặt A.I.** Ô nhập một hàng, hai nút tròn: ✨ để Javis soạn hộ, mũi tên để gửi.

**Ai đang lo cuộc chat này.** Server tính cho mỗi cuộc chat một trạng thái, mọi chỗ trên trang đọc đúng nó:

| Màu | Tên | Khi nào |
|---|---|---|
| vàng | **Cần bạn** | khách chờ mà không ai lo, có người gọi A.I. ở nhóm chưa cho phép, Javis soạn xong chờ bạn duyệt |
| tím | **A.I. đang xử lý** | A.I. được phép trả lời ở đây và bot đang chạy |
| xanh | **Bạn đang xử lý** | bạn chọn Tôi trả lời và khách không chờ |
| xám | **Chỉ ghi lại** | A.I. không trả lời ở đây (chưa cho phép, kênh chưa có bot, bot tắt) và không ai chờ |

Mỗi dòng khách có **viền trái** theo màu đó, ảnh đại diện có **logo kênh** ở góc, tên, giờ, tin cuối (có "A.I.:" hay "Bạn:" phía trước), **số tin của cả cuộc chat** (ô xám, ví dụ "11 tin") rồi số chưa đọc (ô đỏ), và dòng thứ ba chỉ khi có thẻ: tối đa hai thẻ cộng "+n". Rê chuột lên dòng là đọc tên nick hay Page (khi đang xem nhiều nơi) và một câu nói chuyện gì đang xảy ra.

Đầu cột trái, từ trên xuống:

- **Ô tìm** (tên, số điện thoại, nội dung), nút **Lọc** là icon nằm ngay trong ô: menu hai tầng gồm Thời gian (tin cuối trong khoảng nào: hôm nay, 7, 30, 90 ngày, tháng trước, đầu tuần, đầu tháng, hoặc chọn ngày trên lịch), Có chứa thẻ, Loại trừ thẻ, Loại cuộc chat, Bot trả lời, Tình trạng (chưa đọc, chờ lâu nhất, đã ẩn), Tin cuối của ai (khách, A.I., bạn), Thông tin khách (có SĐT hay email, chỉ chat đã ghim). Bộ lọc đang bật hiện thành chip có dấu x ngay dưới.
- Hàng dưới có **hai nút thả xuống** (từ 0.397.0, thay cho bốn nút lọc nhanh trước đây hay bị gãy chữ):
  - Bên trái, **ai đang lo**: nút luôn hiện chế độ đang xem kèm số, ví dụ "Cần bạn 4". Bấm ra bốn lựa chọn, mỗi cái một dòng giải thích: **Cần bạn** (khách đang chờ bạn trả lời hoặc duyệt), **A.I. lo** (A.I. đang tự trả lời khách), **Bạn lo** (bạn đã nhận tự trả lời, A.I. im), **Tất cả** (mọi cuộc chat, kể cả chỉ ghi lại). Mở trang lần đầu là ở **Cần bạn**; không còn chat nào cần bạn thì trang nói vậy, kèm nút **Xem tất cả**.
  - Bên phải, **hộp chọn kênh**: bấm để mở danh sách nick và Page có ô tick, xếp theo kênh với logo thật. Tick tên kênh là chọn cả kênh; mỗi nơi có số chat **Cần bạn**. Không tick gì là xem tất cả. Có ô tìm, **Bỏ chọn**, **Xong** và **Quản lý kênh**. Rê chuột lên nút là đọc tên các nơi đang chọn.

Mọi lựa chọn được nhớ ở trình duyệt. Số trên tab **Hội thoại** là số chat **Cần bạn**.

**"Khách đang chờ" nghĩa là gì** (một trong các lý do của Cần bạn). Khách nhắn cuối, chưa ai đáp, **bạn chưa mở đọc** (mở chat là ra khỏi Cần bạn cho tới khi khách nhắn tiếp), tin đó không chỉ là báo kết bạn ("đã đồng ý kết bạn"), và: là chat riêng, hoặc là nhóm mà bot vừa **cân nhắc nói rồi im** (chưa chắc, hết hạn mức tự nói, hay bộ phán xử lỗi, trong 24 giờ qua và bạn chưa bấm Đúng/Sai). Nhóm thì phải có điều kiện thứ hai, vì bot chỉ nói khi được gọi thì khách nhắn cuối trong nhóm là chuyện bình thường; đếm hết vào thì bộ lọc đầy rác. Cần bật Tự đánh giá thì mới có dấu "bot cân nhắc" này (xem [Bộ phán xử](25-chatbot.md#bộ-phán-xử-bot-tự-quyết-nói-hay-im-và-học-từ-nhóm)).

**Nhóm chỉ giữ 1.000 tin gần nhất** (từ 0.396.0; từ 0.65.12 tới trước đó là 100). Hòm thư lưu hết tin của chat riêng với khách, nhưng mỗi **nhóm** chỉ giữ 1.000 tin mới nhất; tin cũ hơn tự xoá khi có tin mới về. Lý do: kho không phình mãi, và Javis không giữ lời của người lạ trong nhóm lâu hơn cần thiết (nick Zalo cá nhân ở nhiều nhóm thì Hòm thư ghi cả nhóm bot chưa được phép trả lời). Lần đầu cập nhật lên 0.65.12, các nhóm cũ đang có hơn 100 tin đã được cắt xuống 100 (tin đó không tự quay lại khi nâng lên 1.000); Javis **sao lưu nguyên file kho một lần** trước khi cắt (file `customer_conversations.sqlite3.bak-truoc-cat-nhom-...` cạnh file kho) và **tự xoá bản sao lưu sau 14 ngày**. Muốn lấy lại tin đã cắt thì chép bản sao lưu đè lên file kho trong vòng 14 ngày đó. Số "tin từng nhận" của hội thoại không giảm theo.

**Tải dần, không đơ máy** (từ 0.65.11). Danh sách chỉ tải 40 dòng đầu; cuộn gần tới cuối thì tự tải 40 dòng nữa (hoặc bấm **Xem thêm**). Khung tin cũng vậy: mở một hội thoại chỉ tải 40 tin **mới nhất**, kéo lên gần đầu (hoặc bấm **Xem tin cũ hơn**) thì tải thêm 40 tin cũ hơn và giữ nguyên chỗ bạn đang đọc. Cứ 5 giây Javis chỉ hỏi các tin **mới hơn tin cuối** rồi chèn vào cuối khung; đang đọc tin cũ mà có tin mới về thì khung đứng yên, không kéo bạn về đầu như trước.

Bấm một hội thoại là lịch sử tin hiện ở giữa: tin khách bên trái (nền trắng), câu A.I. (nền tím nhạt) và câu bạn (nền xanh) bên phải; tên người gửi và giờ nằm ngay dưới mỗi bong bóng, tên khách chỉ hiện trong nhóm. Đầu cuộc chat có tên khách kèm thẻ của cuộc chat và nút **+ Tag** (mở bảng Thông tin với bộ chọn thẻ), dòng dưới là kênh, nick và **số tin**. Lượt bot bị gãy cũng nằm đó kèm lý do kỹ thuật, để bạn phân biệt "bot trả lời sai" với "bot đang hỏng". Trang tự làm mới mỗi vài giây, không cần tải lại.

## Ai trả lời: đầu cuộc chat và thanh màu

**A.I. được phép trả lời ở đây**: ba chế độ **A.I. trả lời**, **Javis soạn**, **Tôi trả lời** nằm ngay trên đầu cuộc chat, bên phải tên khách (trên điện thoại là nút chế độ mở bảng chọn). Rê chuột lên đó là đọc một câu nói chuyện gì đang xảy ra.

Ngay dưới tên khách là một **thanh mảnh** cùng màu với trạng thái, kèm **một câu** (ví dụ "A.I. đã soạn xong câu trả lời, chờ bạn duyệt"). Từ 0.397.0 thanh này **chỉ hiện khi cần bạn** hoặc khi có việc để bật, còn lúc A.I. đang lo yên ổn thì ẩn đi cho khung chat rộng. Nút đi kèm hợp với lúc đó:

- Đang ở Tôi trả lời mà khách chờ: **Trả lại cho A.I.**
- **Chưa cho phép**: nút **Cho A.I. trả lời ở đây**. Bot vẫn giữ nguyên ai được trả lời ở các cuộc khác.
- **Có người gọi A.I. ở một nhóm chưa cho phép**: **Cho phép** hoặc **Bỏ qua**.
- **Kênh chưa có bot**: **Tạo A.I. cho kênh này** mở form tạo bot với kênh đó tích sẵn.

Mọi thay đổi hiện một dòng báo ở đáy màn hình kèm **Hoàn tác**.

**Javis soạn, tôi duyệt** (mới ở 0.371.0): lượt bot chạy như thường nhưng câu trả lời **không gửi**. Nó nằm ngay **trong khung ô nhập**, phía trên chỗ gõ, nền tím nhạt, cuộc chat chuyển sang Cần bạn. Bạn sửa chữ nếu cần rồi bấm **Gửi** (ghi vào hộp thư là lời A.I.), **Viết lại** (nhờ soạn lần nữa) hoặc **Bỏ**. Tin khách mới tới khi bản cũ chưa duyệt thì bản mới thay bản cũ. Đổi chế độ không xoá bản đang chờ; bạn tự gửi tay thì bản đó bỏ đi.

**Tắt A.I. ở riêng một cuộc chat**: chọn "Không cho A.I. trả lời ở đây" trong bảng Thông tin. Chỉ cuộc chat đó im; khách khác và nhóm khác vẫn như cũ.

## Trả lời khách và nút "Javis soạn"

Ô nhập có hai nút:

- **Gửi**: gửi nguyên văn cho khách. Trên máy tính **Enter** để gửi, Shift+Enter xuống dòng. Trên điện thoại (từ 0.398.0) **Enter là xuống dòng** như khung chat chính, muốn gửi thì bấm nút gửi. Máy tính bảng gắn bàn phím rời (iPad với Magic Keyboard) thì Enter gửi như máy tính. Ở mọi máy, Cmd+Enter hoặc Ctrl+Enter luôn gửi.
- **Javis soạn** (trước 0.397.0 tên là "A.I. trả lời", từ 19/11/2026 là "Javis soạn"): chữ trong ô là **lệnh cho Javis**, ví dụ "báo giá sỉ 20 thùng, hẹn giao thứ 5". Javis viết thành câu trả lời lịch sự ngay trong khung ô nhập, ghi rõ lệnh của bạn, kèm Bỏ / Viết lại / Gửi. Lệnh của bạn là lời mới nhất của chủ: nó thắng tài liệu và cả điều bot từng nói trước đó. Ví dụ bot từng nói "đang kiểm tra lịch", bạn gõ "lịch đã chốt 20h ngày 21" thì câu soạn báo đúng lịch đó. Bạn gõ "báo khách là đang kiểm tra" thì câu soạn nói đúng như vậy. Ô trống thì A.I. tự đọc cuộc chat mà soạn. Trong lúc chờ, chỗ bản nháp hiện khung "Javis đang viết" nói bước đang làm và số giây đã chờ. **Không bao giờ tự gửi.** Lệnh chỉ A.I. đọc, không vào hộp thư.

**Bot học từ câu bạn xác nhận** (từ 19/11/2026): trên bản nháp có ô tick **Bot học câu này**, bật sẵn. Ô hiện khi bản nháp có lệnh của bạn, hoặc khi bạn sửa chữ của bản nháp. Bấm Gửi mà ô còn tick thì câu đó được ghi vào file `tri-thuc-chatbot/<tên-agent>.md` trong brain (câu khách hỏi, lệnh của bạn, câu đã gửi; mục mới nhất ở trên cùng, cùng một lệnh thì giữ một mục), và file được gắn vào mục **Tài liệu** của Agent. Lần sau khách khác hỏi chuyện tương tự, bot tìm thấy câu trả lời đã xác nhận trong tài liệu. Chuyện riêng của một khách (giảm giá riêng, hẹn giao) thì bỏ tick trước khi gửi. Muốn sửa hay xoá điều bot đã học, mở file đó ra sửa như mọi tài liệu khác.

Dưới tin khách cuối có dòng **"Bot im: lý do"** khi bộ phán xử đã ghi lý do (ví dụ "Điểm thấp hơn ngưỡng (0.52 / 0.60)"), kèm nút **Vì sao** mở thẳng bảng Bộ phán xử của bot đó, và nút **Nhờ A.I. trả lời tin này**: A.I. trả lời ngay tin đó và gửi luôn, cuộc chat vẫn ở A.I. tự trả lời. Nếu đó đúng là tin bộ phán xử đã im, bot còn **học thêm một ca**: lần sau gặp tin giống vậy bot sẽ nói. Gửi hỏng mà A.I. đã soạn xong thì câu đó nằm trong ô nhập để bạn gửi tay.

Tin đi qua đúng kênh của cuộc chat: bot Telegram hay Zalo Bot gửi bằng token của tài khoản đó, Zalo cá nhân gửi qua chính tài khoản bạn đã quét QR, **dưới tên bạn** (chữ mờ trong ô nhập nói rõ, ví dụ "Gửi dưới tên Javis Vũ..."). Kênh nào chưa gửi được từ Javis thì ô nhập thay bằng một dòng nói vậy.

Gửi tay ở một cuộc chat đang **A.I. tự trả lời** là bạn **tiếp quản** cuộc đó: A.I. im với khách này cho tới khi bạn chọn lại A.I. tự trả lời. Không thì khách đọc hai giọng một lúc. Chọn **Tôi trả lời** làm y như vậy mà không cần gửi gì; chọn xong bạn trả lời trong app của kênh cũng được.

**Câu của bot chưa tới khách thì có dấu đỏ** (từ 28/12/2026, mọi kênh có sẵn của Javis; Zalo cá nhân đã có từ trước, kênh cài từ Javis Store thì tuỳ bản của gói). Kênh từ chối thì dưới câu đó hiện **Chưa gửi được cho khách** kèm lý do; câu dài gửi dở thì **Khách mới nhận được một phần câu trả lời**; mạng đứt giữa chừng thì **Chưa rõ khách đã nhận tin này chưa** và bot không tự gửi lại, để khách khỏi nhận hai lần. Chuông cũng báo cho bạn, mỗi bot tối đa một lần trong 3 giờ, kèm số câu lỗi từ lần báo trước. Khách chặn Trang hay chặn bot thì chỉ đánh dấu, không báo chuông. Câu không gửi được là câu cuối thì cuộc chat trở lại **Cần trả lời**, và danh sách hiện lại tin của khách. Câu đã tới khách không hiện gì thêm.

## Bảng Thông tin

- **Khách**: tên, nick hay Page, **số điện thoại** và **email** trên hai dòng riêng (email đánh dấu bằng @; Javis tự điền từ tin khách nhắn, bấm cây bút cạnh mỗi dòng để sửa ngay tại chỗ, Enter để lưu, Esc để thôi, xoá trắng rồi lưu là bỏ), **thẻ** (thêm, bớt, tạo thẻ mới ngay tại chỗ) và, ở chat riêng, **hồ sơ khách hàng** (từ 12/11/2026, trước đó là ô ghi chú): A.I. tự ghi những gì cần nhớ về khách sau mỗi lần chat và bot đọc nó khi trả lời, bạn vẫn sửa hay ghi thêm được (lưu khi bạn bấm ra ngoài ô; hồ sơ theo khách, sang cuộc chat khác của cùng khách vẫn thấy). Chi tiết ở [Chatbot](25-chatbot.md), mục "Bot có nhớ khách lâu dài không?". Nhóm thì vẫn là ô **ghi chú** chỉ bạn thấy.
- **A.I. ở cuộc chat này**: Ai trả lời (tắt ở đây, hoặc một trong ba chế độ); với nhóm thì **A.I. lên tiếng khi** (được gọi tên, khi thấy cần, mọi tin); **Bạn nhắn tay thì A.I. nhường** bao lâu. Hai ô sau là cài đặt chung của cả bot, bảng nói rõ điều này. Có lối **Mở cài đặt bot**.
- **Kênh**: logo, tên kênh và nick hay Page.
- **Chặn, Rời nhóm, Xoá hội thoại** (từ 21/11/2026): ba thao tác của menu "..." trên danh sách cũng nằm ở cuối bảng này, cùng chữ và cùng dòng nhỏ nói nó có làm trên Zalo hay Fanpage không. **Rời nhóm** (nhóm Zalo) rời trên Zalo rồi xoá luôn cuộc chat khỏi Javis. Cuộc chat đã xoá không quay lại vì tin cũ: chỉ một tin gửi SAU lúc xoá mới mở lại nó.

Hai điều nên biết:

- Lượt bot đang soạn dở đúng lúc bạn tiếp quản vẫn gửi nốt câu đó. Cắt ngang một câu đang gửi còn khó hiểu hơn với khách.
- Tiếp quản là theo **từng cuộc chat**, không tắt bot. Các khách khác vẫn được bot trả lời.

## Bàn với Agent (từ 30/11/2026)

Đang xem một khách mà muốn hỏi cách xử lý, nhờ soạn tin, hay dạy bot: bấm **nút hai khung chat** ở đầu cuộc chat (cạnh nút ⓘ), hoặc tab **Bàn với Agent** ở cột phải. Đây là cuộc trò chuyện riêng giữa bạn và Agent đứng sau bot của cuộc chat, về đúng khách này. **Khách không thấy gì.** Đầu khung và cạnh mỗi câu trả lời là avatar của chính Agent đó (hình đã chọn hoặc ảnh tự tải lên ở trang Cộng sự), nên nhìn là biết đang bàn với ai.

- **Agent đã đọc sẵn** 30 tin gần nhất với khách, hồ sơ khách và các quy tắc bạn đã dạy; tài liệu thì Agent tự mở khi cần. Bạn hỏi thẳng, không phải dán lại tin nào.
- **Tin gửi khách**: Agent soạn thì tin hiện thành một thẻ. Sửa chữ ngay trong thẻ nếu cần, rồi bấm **Gửi khách** là tin đi thẳng tới khách, như khi bạn tự gõ ở ô trả lời (bot tạm nghỉ ở cuộc chat đó). Ô **Bot học câu này** dưới thẻ (tick sẵn, như ở bản nháp của ô trả lời) đưa câu vừa gửi vào tài liệu của Agent, kèm câu khách hỏi và lời bạn vừa dặn Agent, để lần sau bot trả lời giống vậy; bỏ tick nếu đó là chuyện riêng của khách này. Gửi xong thẻ mờ đi, kèm dấu **Đã gửi khách** và giờ gửi, mở lại vẫn thấy. Nút **Chép** chép đúng chữ đang có trong thẻ. Agent không tự gửi gì cho khách.
- **Bài học cho bot**: bạn dặn kiểu "từ giờ khách hỏi X thì báo Y", Agent viết lại thành một bài học để bạn xem. Chọn **Mọi khách** (lưu vào trí nhớ của Agent: bot làm theo với mọi khách từ tin sau, bài học hiện ở mục **Đã học** của Agent với nhãn "Khi trả lời khách", sửa hay xoá ở đó) hoặc **Chỉ khách này** (bot chỉ dùng ở cuộc chat này, kể cả nhóm hay luồng bình luận; quy tắc hiện ở mục **Bot nhớ riêng cho khách này** trong bảng Thông tin, có nút X để bỏ). Lưu xong vẫn **Hoàn tác** được. Quy tắc dài quá 300 ký tự thì nhờ Agent viết gọn lại trước khi lưu.
- **Thẻ việc cần làm** (từ 13/12/2026): bạn nhờ làm gì đó hoặc đồng ý với đề xuất của Agent, Agent viết thành thẻ, và thẻ chỉ chạy khi bạn bấm. Có ba loại:
  - **Việc cho Agent**: một việc chạy nền giao cho chính Agent này, như giao ở trang Cộng sự. Bạn chọn **Quyền khi chạy**: *Chỉ đọc rồi báo* (đọc tài liệu và file trong brain, không đổi gì), *Được ghi nháp* (đọc thêm dữ liệu từ các kết nối như bán hàng, quảng cáo, và ghi file nháp trong brain) hoặc *Đủ quyền* (tự làm thật ra ngoài như tạo đơn, nhắn tin, đăng bài, không hoàn tác được). Agent đề xuất mức nhẹ nhất đủ làm việc, bạn đổi được; **Đủ quyền** không bao giờ được chọn sẵn, Agent có đề xuất thì thẻ ghi rõ và bạn tự chọn. Để trống ô giờ là làm ngay, chọn giờ là hẹn chạy lúc đó. Kết quả về lại khung này (khung tự đọc lại trong lúc việc còn chạy) và chuông thông báo. Nếu **AI tự vận hành** ở trang Việc đang tắt, thẻ nói rõ việc chỉ nằm chờ.
  - **Lời nhắc**: Javis nhắc bạn đúng giờ đã chọn qua chuông thông báo (và Telegram, Zalo nếu đã nối), như mọi lời nhắc thường. Không chạy gì.
  - **Ghi vào hồ sơ khách**: thêm một dòng có ngày vào hồ sơ khách ở bảng Thông tin.

  Sửa chữ, giờ và quyền ngay trên thẻ trước khi bấm. Mỗi thẻ chạy đúng một lần; **Bỏ qua** thì ẩn nút, vẫn **Hoàn tác** được. Việc giao đi chỉ mang lời bạn đã duyệt, số cuộc chat và tên hiển thị của khách (đánh dấu là dữ liệu), không kèm nguyên văn tin của khách. Chỉ thẻ Agent viết trong câu trả lời của chính khung bàn về đúng khách này mới chạy được; thẻ lẫn trong kết quả của một việc nền chỉ hiện thành chữ. Một việc **Đủ quyền** vẫn tự đọc được tin của khách bằng công cụ của nó, nên đọc kỹ thẻ trước khi bấm.
- **Đính kèm ảnh và file**: nút **+** bên trái ô nhập (hoặc dán ảnh thẳng vào ô), tối đa 10 file mỗi tin. Agent mở file ra đọc rồi mới trả lời. Gửi file không kèm chữ thì Agent tự đọc và nói điều đáng chú ý cho khách này. Tin đã gửi vẫn hiện kèm file khi mở lại (file tạm được giữ vài ngày).
- **Dừng giữa chừng**: khi Agent đang trả lời, nút Gửi đổi thành nút **Dừng** màu đỏ. Bấm là Agent dừng ngay, câu hỏi vẫn còn trong cuộc bàn mà không có câu trả lời, và lần hỏi sau Agent đọc lại toàn bộ cuộc chat với khách.
- **Hỏi nhanh**: Nên xử lý sao, Vì sao bot nói vậy, Soạn tin chốt, và Dạy bot (điền sẵn chữ "Từ giờ," để bạn gõ tiếp quy tắc).
- **Mỗi khách một cuộc bàn**: mở lại khách là thấy lại đoạn đã bàn. Đổi Agent cho bot thì Agent mới bắt đầu cuộc bàn mới, cuộc bàn cũ vẫn nằm trong lịch sử của Agent cũ. Cuộc bàn cũng nằm trong lịch sử của Agent ở trang Cộng sự (nút mở rộng ở đầu khung).

**Agent chỉ đọc** (từ 13/12/2026): cuộc bàn có tin của khách nằm ngay trong đó, mà tin khách là chữ của người lạ, nên ở khung này Agent chỉ được đọc: tài liệu, file trong brain, dữ liệu qua các kết nối ở mức chỉ đọc. Nó không gửi tin cho ai, không ghi hay sửa file, không chạy lệnh máy, không giao việc, không đặt lịch, kể cả khi được bảo. Như bot trả lời khách, nó cũng không đọc web, không mở trang bằng tài khoản đã đăng nhập của bạn và không xem chat của khách khác. Mọi việc cần làm đi qua các thẻ ở trên (tin gửi khách, bài học, thẻ việc cần làm), do bạn bấm. Với Grok Build và Antigravity, phần chặn công cụ riêng của chúng là cờ của chính CLI đó, nên chắc nhất vẫn là Claude Code, ChatGPT hoặc engine API. Nếu bạn tắt MCP Hub, ChatGPT ở khung này chỉ trả lời bằng chữ, còn Claude Code và engine API không dùng kết nối nào.

**Bot học gì từ cuộc bàn**: chỉ những gì bạn bấm. Bài học bạn **Lưu** và câu bạn gửi khi để tick **Bot học câu này**. Những dòng Agent tự ghi chú để nhớ trong lượt bàn không được lưu ở khung này.

Agent trả lời bằng model của chính nó. Việc lẻ thì dùng thẻ việc; muốn Agent tự làm nhiều bước với đủ công cụ ngay trong cuộc trò chuyện thì mở một cuộc chat mới với nó ở trang Cộng sự. Nút **Mở ở trang Cộng sự** mở tiếp đúng cuộc bàn này trong khung chat lớn, nhưng vì tin của khách vẫn nằm trong đó nên Agent vẫn chỉ đọc y như ở khung này, với mọi engine, kể cả khi bạn gọi thoại trong cuộc bàn ấy (từ 13/12/2026). Thẻ việc cần làm chỉ bấm được ở khung Bàn với Agent. Trên điện thoại khung này phủ kín màn hình, nút X đưa bạn về cuộc chat.

## Tab Kênh

Từ 0.377.0 mọi nick và Page nằm ở tab **Kênh** (trước đó là mục "Kênh chưa có bot" dưới tab Bot). Bên trái: nút **Kết nối kênh mới**, công tắc **Xem mọi brain**, rồi từng kênh với logo thật và các nick hay Page của nó; mỗi dòng nói A.I. nào đang trực (hoặc "Chưa có A.I.", "Không cần A.I.") và số chat Cần bạn. Kênh có từ hai nơi thì có **Gắn A.I. cho nhiều Page**: tick các nơi, chọn bot, bấm Lưu.

Bấm một nick hay Page, bên phải hiện:

- **A.I. trực Page này**: một hộp chọn bot. Đổi xong mới hiện **Huỷ** và **Lưu**; chưa bấm Lưu thì chưa có gì thay đổi. Chọn **Không cần A.I.** là nơi đó chỉ ghi lại tin và không bị đếm vào số việc trên tab. Đổi bot thì các cuộc chat cũ của nơi đó cũng theo bot mới. Bot cũ hết nơi để trực thì tự tắt, và Javis nói ra.
- **Thông tin**: nút cạnh hộp chọn bot. Bấm vào là thẻ tài khoản hiện lên dạng popup: trạng thái, ghi hội thoại, nhập tin cũ, sửa, xoá (như mô tả bên dưới), và **Cài đặt bot** khi đã có bot trực. Tài khoản đang lỗi thì nút có chấm đỏ. Từ 0.404.0 thẻ không còn nằm trên đầu danh sách chat.
- **Nhóm và người**: mỗi cuộc chat một công tắc **A.I. ở đây**, câu nói ai đang lo, nút **Cho phép** khi có người gọi A.I. ở nhóm chưa cho phép, và **Mở chat**. Mọi thay đổi có Hoàn tác. Chưa chọn A.I. trực thì công tắc mờ đi, bấm vào sẽ nhắc chọn ở ô phía trên.

Số trên tab Kênh là số nơi cần bạn xử lý: tài khoản lỗi, hoặc chưa có bot mà bạn chưa chọn "Không cần A.I.".

## Tab Thống kê

Bấm nút kỳ để mở bộ chọn ngày: chọn nhanh (hôm nay, hôm qua, 7, 30, 90 ngày qua, tháng trước, đầu tuần, đầu tháng đến nay) hoặc bấm ngày bắt đầu và ngày kết thúc trên lịch rồi **Áp dụng**. Javis nhớ kỳ bạn xem lần cuối. Từ 0.399.0 trang mở đầu bằng **khối lợi ích**: A.I. đã trả lời thay bạn bao nhiêu tin (so với kỳ trước), A.I. lo bao nhiêu phần trăm câu trả lời, **bạn được rảnh bao lâu** (ước 1 phút cho mỗi câu A.I. trả lời thay) và **bao nhiêu tin A.I. trả lời lúc bạn nghỉ** (21h đến 7h, theo múi giờ của brain). Bốn ô: Khách được phục vụ (kèm số khách mới, tức cuộc chat riêng có tin đầu tiên trong kỳ), Trả lời đầu tiên sau (A.I. so với trả lời tay, lấy mức điển hình), Trả lời tay, Đang chờ bạn (bấm vào là mở danh sách Cần bạn). Biểu đồ **Giờ khách nhắn nhiều nhất** có 24 cột, cột giờ bạn nghỉ tô đậm, ghi rõ giờ đông nhất. Dưới cùng là **A.I. và trả lời tay theo tài khoản** (mỗi nick một thanh hai màu kèm phần trăm A.I. lo của riêng nick đó) và A.I. trả lời theo bot. Từ 0.401.0 có ô **chọn tài khoản** cạnh nút kỳ: chọn một nick thì cả trang chỉ tính nick đó, nên nick có người gõ tay không kéo phần trăm của nick chỉ có A.I. trả lời. "Trả lời tay" là tin một người thật gõ, trong Javis hoặc trên điện thoại của chính nick đó. Số liệu tính từ hộp thư của Javis.

## Thẻ tài khoản kênh

Mọi tài khoản khách nhắn tới hiện thành **cùng một kiểu thẻ**, bất kể kênh: logo và tên kênh, tên tài khoản, trạng thái (đang chạy, đang tắt, lỗi kèm lý do), bot đang trực, số hội thoại và số chưa đọc, và các năng lực của kênh đó (vào nhóm, gửi file, trả lời từ Javis). Không kênh nào có mục riêng, kể cả Zalo. Kênh thêm về sau chỉ việc xuất hiện thêm một thẻ.

Có hai loại tài khoản, khác nhau ở cách có nó chứ không ở cách hiện ra:

**Tài khoản bot** (Telegram, Zalo Bot) là một token. Bấm **Thêm kênh**, chọn loại kênh, dán token, bấm **Kiểm tra** để Javis hỏi đúng nền tảng token đó là bot nào, đặt tên gợi nhớ rồi Lưu. Tài khoản bot ghi vào hộp thư khi bot trực nó đang bật; chưa có bot trực thì thẻ nói thẳng và có nút **Tạo bot cho kênh này** mở sẵn form Bot mới với kênh đó được tick.

### Tài khoản bot thuộc về một brain (0.62.4)

Trước 0.62.4 mục này hiện tài khoản của **mọi** brain, vì một token Telegram là tài khoản có thật ngoài đời nên nó không thuộc brain nào cả. Đúng về kỹ thuật nhưng khó dùng: đứng ở brain của mình mà nhìn một danh sách trộn lẫn thì không biết cái nào là của mình.

Từ 0.62.4 mỗi tài khoản có một **brain chủ**:

- **Thêm ở brain nào thì thuộc brain đó.** Mục chỉ hiện tài khoản của brain đang mở.
- **Form tạo bot cũng chỉ cho chọn tài khoản trong brain đó**, nên không còn tạo ra liên kết chéo brain.
- **Công tắc "Xem mọi brain"** ở đầu mục để tìm lại một tài khoản lỡ thêm nhầm chỗ. Khi đó mỗi thẻ tự ghi brain của nó, và mục liệt kê cả kênh đang do bot của brain khác trực (bot đó không hiện ở trang này, nên đây là chỗ duy nhất để sửa hoặc xoá kênh ấy). Zalo cá nhân là kết nối ở trang Ứng dụng nên không thuộc brain nào và brain nào cũng thấy.
- **Đổi chủ:** bấm **Sửa**, chọn lại ở mục **Brain của tài khoản**. Lịch sử hội thoại giữ nguyên, vì nó khoá theo id tài khoản chứ không theo brain.
- **Tài khoản cũ không đoán ra được chủ** (lúc nâng cấp không có bot nào trực nó) thì để **chưa gán** và hiện ở **mọi** brain kèm ghi chú. Chủ ý: thà thấy thừa một thẻ còn hơn có một token tồn tại mà không màn hình nào hiện ra, không ai xoá hay gắn lại được. Gắn nó vào một bot là nó nhận brain của bot đó.

Zalo cá nhân (`kind: account`) không bị lọc: nó là một kết nối ở trang **Ứng dụng**, không thuộc brain nào, nên luôn hiện.

Đây là bước đầu của hướng dài hơn: chia quyền quản lý tài khoản cho brain, rồi tới agent, skill, workflow và chatbot, để sau này lên được bản nhiều người dùng.

**Xoá một tài khoản:** bấm **Xoá**. Nếu đang có bot trực nó, Javis nói rõ bot nào, ở brain nào, rồi hỏi một câu duy nhất: gỡ khỏi bot đó rồi xoá luôn? Đồng ý là xong trong một lần, không phải đổi brain rồi đi tìm bot để tự gỡ. Bot vẫn còn và vẫn trực các tài khoản khác của nó. Nếu đó là tài khoản **duy nhất** của bot thì Javis nói trước, và sau khi xoá sẽ tắt bot đó đi (bản ghi bot vẫn còn, gắn tài khoản khác vào là bật lại được). Hội thoại đã ghi vẫn nằm nguyên trong hộp thư.

**Tài khoản của chính bạn** (Zalo cá nhân) đến từ trang **Ứng dụng** (quét QR ở Zalo Agent MCP) và hiện ở đây với công tắc **Ghi hội thoại**. Bật lên là Javis đọc tin mới mỗi 20 giây qua MCP và đổ vào hộp thư. Ba điều về kênh này, nói thẳng:

- **Mặc định tắt.** Bật là giữ phiên Zalo của bạn sống liên tục qua API không chính thức, tức tài khoản đăng nhập 24/7 trên máy chạy Javis. Đó là lựa chọn của bạn, không phải của Javis. Nên dùng tài khoản phụ.
- **Chỉ lưu từ lúc bật.** Không kéo lịch sử cũ. Tin do chính bạn (hay nhân viên dùng chung nick) gửi từ điện thoại hiện là tin "Bạn". Với Zalo cá nhân điều này cần Javis 0.108.0 trở lên: các bản trước dùng javis-zalo 1.2.0, bản đó bỏ mọi tin của chính tài khoản khỏi luồng tin mới nên tin bạn nhắn tay không bao giờ vào Hộp thư.
- **Không có bot trực.** Trả lời từ Hòm thư bot là gửi dưới tên bạn. Muốn nick này tự trả lời khách thì tạo một Bot chuyên trách và chọn kênh Zalo cá nhân (chat riêng từ 0.64.80, nhóm và chế độ Tự đánh giá từ 0.64.82), xem [Chatbot](25-chatbot.md).

## Dữ liệu lưu ở đâu, giữ gì

Kho nằm trong thư mục trạng thái của Javis (`customer_conversations.sqlite3`), tách khỏi kho phiên chat. Giữ **chữ** lâu dài; ảnh, file, tin thoại chỉ giữ loại tin và mô tả, file gốc theo hạn dọn của Javis. Tin trùng (đọc lại cùng một tin sau khi khởi động lại) không sinh dòng thứ hai.

Xoá một bot **không** xoá hội thoại của nó, và cũng không xoá tài khoản kênh nó trực: lịch sử khách là tài sản của bạn, token là thứ dùng lại được. Bot tạo trước 0.61.0 (token nằm trong bot) tự chuyển sang mô hình tài khoản khi bạn cập nhật; token, hội thoại, nhóm cho phép đều giữ nguyên.

## Cho ai muốn nối thêm kênh

Từ 0.61.0 mọi thứ lõi biết về một kênh nằm trong **sổ đăng ký kênh** (`server/channels/`, mỗi kênh một file). Một file kênh khai: id, tên, khoá logo, loại (`bot` dùng token, `account` dùng phiên đăng nhập sẵn có, `webhook` cho nền tảng gọi ngược), năng lực (nhóm, gửi chữ, gửi file), cách lấy token; và một bộ hàm: kiểm token và lớp long-poll (loại bot), liệt kê tài khoản và bật ghi (loại account), `gui` để trả lời từ Javis. Tin nhận về thì đưa về khuôn chung (`channel`, `account_id`, `external_chat_id`, `sender_type`, `text`, `external_message_id`, `created_at`) rồi gọi kho.

Thêm một kênh = thêm một file ở sổ, một dòng đăng ký, một logo trong `icons.js`. Kho bot, bộ giám sát, API và cả hai tab tự nhận, không sửa gì khác. Chi tiết ở `docs/dev/2026-09-kenh-hoi-thoai-spec.md`. Đường API:

- `GET /channels` các loại kênh và năng lực; `GET /channels/accounts` mọi tài khoản, một khuôn.
- `POST /channels/verify-token`, `POST /channels/accounts`, `POST /channels/accounts/{id}/update`, `.../watch` (loại account), `.../delete`.
- `POST /conversations/{id}/ai-reply` (từ 0.65.5): `mode=send` hoặc `draft`; lỗi trả `code` (`human`, `bot_off`, `no_bot`, `already_answered`, `busy`, `no_message`, `send_failed`, `engine`).
- `GET /conversations` danh sách kèm số liệu, lọc theo `channel`, `bot_id` (`-` = cuộc chat không có bot), `account_id`, `q`, và từ 0.65.3 `status` (`unread`, `need_reply`, `human`) và `chat_type` (`group`, `private`; giá trị lạ thì bỏ qua bộ lọc đó). Trả thêm `bot_name` và `need_reply` cho từng dòng, `facets` (số đếm cho dropdown, toàn hòm thư) và `bots` (bot có hội thoại, kèm tên).
- `GET /conversations/{id}/messages` lịch sử tin; `POST /conversations/{id}/reply` trả lời qua kênh.
- `POST /conversations/{id}/read`, `POST /conversations/{id}/mode` (`ai` hoặc `human`).
- `GET /conversations/channels` và `POST /conversations/zalo/{conn_id}/watch` là bí danh cũ, còn giữ.

## Xử lý lỗi

- **Bot đang bật mà không thấy hội thoại nào**: kho chỉ ghi từ lúc kênh được nối; nhắn thử cho bot một câu. Nếu vẫn trống, bấm Nhật ký trên thẻ bot ở tab Bot.
- **Thẻ bot báo "chưa có tài khoản kênh nào"**: bot chưa trực token nào. Bấm Sửa, tích một tài khoản có sẵn hoặc dán token mới.
- **Gửi từ Hòm thư bot báo lỗi**: câu lỗi là của chính nền tảng (token bị thu hồi, khách đã chặn bot, phiên Zalo hết hạn). Tin không đi thì không được ghi vào kho.
- **Zalo cá nhân báo lỗi đỏ ở tab Kênh**: thường là phiên QR hết hạn hoặc máy thiếu Node.js 20. Vào trang Ứng dụng kiểm tra kết nối Zalo, quét QR lại nếu cần. Vòng đọc tự thử lại sau 90 giây.
- **Gạt sang Tôi trả lời mà bot vẫn trả lời một câu**: đó là lượt đã chạy dở từ trước khi bấm. Từ tin sau bot im.

## Muốn hơn thế: gói Quản lý khách hàng (CRM)

Kho cài đặt có gói **Quản lý khách hàng (CRM)** (`javis.crm`, cần bản 0.440.0 trở lên) đặt lên chính hộp thư này. Cài xong hỏi Javis bằng lời: "khách nào chờ hơn 2 tiếng chưa được trả lời", "chị Lan đã hỏi gì", "gắn tag VIP cho chị Lan", "tuần này bao nhiêu khách mới", "xuất danh sách khách đã hỏi giá ra Excel". Kèm một trợ lý chăm sóc khách và một quy trình rà soát mỗi ngày. Gói chỉ đọc hộp thư và ghi tag, ghi chú lên khách; không gửi tin cho ai.

## Tham khảo

- [Chatbot (Bot chuyên trách)](25-chatbot.md)
- [Kênh Zalo Bot](26-kenh-zalo-bot.md)
- [Zalo Agent MCP](12-zalo.md)
