# 37 - Muse (AI của Meta)

***Tiếng Việt** · [English](en/37-muse.md)*

Muse là AI của Meta (ứng dụng ở muse.ai). Javis dùng Muse được theo hai đường, chọn một:

| | Đường 1: API key của Meta | Đường 2: cookie tài khoản Muse |
|---|---|---|
| Thẻ trên trang Models | **OpenAI Compatible** | **Muse** |
| Cần gì | API key tạo ở dev.meta.ai | Tài khoản Muse và chương trình **Muse Gateway** chạy riêng |
| Trả tiền | Meta tính theo mức dùng, cần phương thức thanh toán | Dùng hạn mức sẵn có của tài khoản |
| Chính thức | Có | Không, tài khoản có thể bị Muse khoá |
| Hỗ trợ | Như mọi thẻ API | Bản beta, tự tìm hiểu |

**Khuyên dùng Đường 1.** Đường 2 hợp khi bạn muốn dùng hạn mức sẵn có của tài khoản Muse và chấp nhận rủi ro khoá tài khoản.

Muốn hiểu thứ tự dùng, model dự phòng và model việc nền, xem [Models & engine](10-models-va-engine.md).

## Đường 1: API key của Meta (khuyên dùng)

1. Vào dev.meta.ai, đăng nhập, tạo API key. Meta yêu cầu thêm phương thức thanh toán và tính phí theo lượng dùng.
2. Trong Javis mở trang **Models**, thẻ **OpenAI Compatible**.
3. Điền Base URL `https://api.meta.ai/v1` và API key vừa tạo, bấm **Kết nối**.
4. Javis tự lấy danh sách model của Meta. Chọn một model Muse, ví dụ `muse-spark-1.3`. Tên model đổi theo thời gian, xem danh sách hiện tại ở dev.meta.ai.

Đường này là API chính thức nên Javis gọi như mọi nhà API khác: chat, việc nền, agent đều chạy, không cần chương trình nào thêm.

## Đường 2: cookie tài khoản Muse (beta)

Tài khoản Muse thường không có API. **Muse Gateway** là một chương trình chạy riêng trên máy bạn: nó đăng nhập bằng cookie của từng tài khoản Muse rồi mở một cổng API kiểu OpenAI. Javis chỉ nói chuyện với gateway đó. Cookie nằm trong gateway, Javis không giữ.

### Cài Muse Gateway

Muse Gateway không đi kèm Javis, cài riêng một lần trên máy chạy Javis. Javis build sẵn từ mã nguồn mở (giấy phép MIT, tác giả SuncodeVN.Com) và để ở `https://git.javisos.com/dl/muse/latest/`, kèm mã kiểm tra và mã nguồn.

- **Windows:** mở PowerShell từ menu Start (không mở từ bên trong app khác), dán:
  ```powershell
  irm https://git.javisos.com/dl/muse/latest/install.ps1 | iex
  ```
- **macOS và Linux:**
  ```bash
  curl -fsSL https://git.javisos.com/dl/muse/latest/install.sh | sh
  ```

Lệnh cài tải đúng bản cho máy, so mã kiểm tra rồi đặt gateway tự chạy mỗi lần mở máy. Xong thì trang quản trị của gateway mở ở `http://127.0.0.1:8080/admin/`. Không muốn tự chạy thì tải file `muse-<hệ điều hành>-<loại máy>` ở trang trên rồi bấm đúp.

Lệnh hay dùng: `muse info` (in địa chỉ, khoá quản trị, thư mục dữ liệu), `muse uninstall` (gỡ tự chạy, giữ dữ liệu).

### Javis chạy bằng Docker (VPS, Hostinger)

Cho gateway chạy thành một dịch vụ cạnh Javis, trong cùng file compose:

1. Mở file compose của Javis. Trên Hostinger: Docker Manager, mở dự án Javis, sửa YAML.
2. Dưới `services:`, ngang hàng với `javis:`, thêm:
   ```yaml
     muse:
       image: git.javisos.com/muse-gateway:latest
       restart: unless-stopped
       volumes:
         - muse-data:/data
   ```
   và thêm dòng `muse-data:` vào mục `volumes:` ở cuối file.
3. Triển khai lại. Mở nhật ký (Logs) của dịch vụ `muse`, chép khoá ở dòng `Admin key`.
4. Trong Javis: thẻ **Muse**, mục **Muse Gateway ở máy khác?**, điền địa chỉ `http://muse:8080` và khoá vừa chép.

Dịch vụ này không mở cổng nào ra Internet, chỉ Javis trong cùng compose gọi được. Trang quản trị của gateway không cần dùng tới: thêm tài khoản bằng cookie ngay trên thẻ Muse của Javis.

### Javis tìm gateway ở đâu

- **Địa chỉ:** mặc định `http://127.0.0.1:8080`, tức gateway chạy cùng máy với Javis. Gateway chạy trong Docker cạnh Javis thì điền `http://muse:8080`.
- **Khoá quản trị:** lệnh `muse info` của gateway in ra khoá này. Gateway cùng máy thì Javis tự đọc khoá trong file cấu hình của gateway:
  - Windows: `%APPDATA%\MuseGateway\config.json`
  - macOS: `~/Library/Application Support/MuseGateway/config.json`
  - Linux: `~/.config/MuseGateway/config.json`
- Gateway ở máy khác hay Javis không tự đọc được khoá: trong thẻ **Muse** mở mục **Muse Gateway ở máy khác?**, điền địa chỉ và khoá quản trị.

**Cổng 8080 đã có chương trình khác dùng:** chạy một lần `muse serve --port 8090` (số cổng tuỳ chọn). Gateway ghi cổng mới vào file cấu hình của nó, và Javis cùng máy tự đọc cổng mới, không cần gõ lại địa chỉ.

### Kết nối tài khoản

1. Mở muse.ai trên máy tính, đăng nhập.
2. Bấm F12, chọn thẻ **Network**, tải lại trang.
3. Bấm dòng đầu, chép cả dòng **Cookie** trong Request Headers (dòng có `hatch_sess=`).
4. Trong Javis: trang **Models**, thẻ **Muse**, đặt tên, dán cookie, bấm **Kết nối Muse**. Javis thử tài khoản, có thể mất tới 1 phút.

Có thêm tài khoản thì bấm **Thêm tài khoản**: gateway tự chia lượt cho tài khoản rảnh nhất. Một tài khoản báo **Cần cookie mới** nghĩa là phiên đã hết: bấm vào dòng đó, chọn **Dán cookie mới**.

Gateway phục vụ thêm model khác (ví dụ `muse-wonder-1.0`) thì gõ tên vào ô **Model khác** trong mục gateway, cách nhau bằng dấu phẩy.

### Nên biết trước

- Đây là đường không chính thức, tài khoản dùng kiểu này có thể bị Muse khoá. Đừng dùng tài khoản quan trọng.
- Muse không tự gọi công cụ, nên Javis dạy nó gọi bằng chữ. Việc nền vẫn chạy được, nhưng chậm và kém chắc hơn Claude hay ChatGPT.
- Cũng có thể trỏ thẻ **OpenAI Compatible** thẳng vào gateway (Base URL `http://127.0.0.1:8080/v1`, khoá `mk_live_...` tạo ở trang quản trị của gateway, model `muse-1`). Đi đường đó Muse chỉ trò chuyện được, không gọi được công cụ nào của Javis, vì gateway bỏ qua phần công cụ. Thẻ **Muse** thì làm được việc nền.
- Không gửi cookie hay khoá quản trị cho ai qua chat.

## Gặp lỗi

- **Không nối được Muse Gateway:** gateway chưa chạy, hoặc sai địa chỉ, sai cổng. Chạy `muse info` xem địa chỉ, bật lại bằng `muse serve`, rồi kiểm lại mục **Muse Gateway ở máy khác?** (để trống nếu gateway cùng máy).
- **Gateway từ chối khoá quản trị:** chạy `muse info` lấy khoá đúng, điền lại vào mục gateway.
- **Cookie phải có hatch_sess=...:** bạn chép thiếu. Chép cả dòng Cookie của muse.ai như bước 3.
- Đường 1 báo sai key hay không thấy model: kiểm lại Base URL có đúng `/v1` ở cuối và key còn hiệu lực ở dev.meta.ai.
