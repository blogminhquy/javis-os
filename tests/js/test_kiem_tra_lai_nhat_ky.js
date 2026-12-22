/* Nút "Kiểm tra lại" ở trang Cập nhật phải làm mới CẢ danh sách phiên bản.

       node tests/js/test_kiem_tra_lai_nhat_ky.js

   Chủ repo báo (2026-08-12): "trên bản update anh chưa thấy bản 28 check lại giúp anh".

   Kiểm rồi: main ĐÚNG (VERSION 0.28.0, CHANGELOG có mục 0.28.0 trên cùng), GitHub raw cũng
   đã trả 0.28.0. Lỗi nằm ở trang.

   Trang Cập nhật có HAI phần đọc hai đường khác nhau:
     - Khung trên (phiên bản + nút Cập nhật ngay) gọi /version, có cache no-store, bấm
       "Kiểm tra lại" là nạp lại.
     - Danh sách phiên bản bên dưới gọi /changelog, và nó chỉ được nạp ĐÚNG MỘT LẦN lúc mở
       trang. Nút "Kiểm tra lại" trước đây chỉ gọi loadVersion, không đụng gì tới danh sách.

   Nên bấm bao nhiêu lần cũng không thấy bản mới hiện ra, phải rời trang rồi quay lại hoặc F5.
   Không lỗi nào hiện ra, và khung trên thì vẫn báo "có bản mới" đàng hoàng - nên nhìn như là
   dữ liệu sai chứ không phải nút hỏng.

   Cộng thêm một chỗ nữa cùng loại: lời gọi /changelog là lời gọi DUY NHẤT ở trang này quên
   cache:"no-store", tức là chỗ duy nhất có thể ăn bản cũ trong bộ nhớ đệm trình duyệt.

   ĐÃ ĐO TRÊN TRANG THẬT, server thật (uvicorn + dashboard thật, chặn /changelog để dựng đúng
   tình huống "lúc mở chưa có 0.28.0, bấm nút sau khi nó đã lên"):
     - code MỚI: bấm nút -> danh sách hiện v0.28.0, /changelog được gọi 2 lần.
     - code CŨ:  bấm nút -> danh sách vẫn chỉ v0.27.2, /changelog gọi đúng 1 lần.
   CI chỉ có node nên file này khoá phần hợp đồng đọc được từ mã nguồn. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
// 2026-12-13: the Settings, Mascot, Usage and Updates pages moved from console.js to console-settings.js (lazy group
// "settings"); what this test pins about them is read from both files together.
const CON = fs.readFileSync(path.join(ROOT, "dashboard", "console.js"), "utf8") + "\n" +
  fs.readFileSync(path.join(ROOT, "dashboard", "console-settings.js"), "utf8");

const fails = [];
const check = (name, cond) => { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); };

// ============================================================
// 1. Nút phải nạp lại CẢ HAI phần
// ============================================================
check("có hàm nạp riêng cho danh sách phiên bản", /async function napTimeline\(\)/.test(CON));
check("CANARY: hàm đó được truyền vào bộ máy nút bấm",
  /wireUpdateManager\(el, napTimeline\)/.test(CON));
check("CANARY: bấm 'Kiểm tra lại' gọi CẢ loadVersion LẪN nạp danh sách",
  /check\.onclick = async \(\) => \{[\s\S]{0,700}await loadVersion\(\);[\s\S]{0,200}await napLai\(\);/.test(CON));
// The server only reads its kept copy of the release files unless refresh=1 is sent (since 2026-12-22 that asks the
// release address at once), nên nút phải dọn cache trang VÀ gửi refresh=1 -
// thiếu một trong hai là bấm nút lại ra đúng dữ liệu cũ, tức lỗi 2026-08-12 quay lại y nguyên.
check("CANARY: nút dọn cache trang trước khi nạp lại",
  /check\.onclick = async \(\) => \{[\s\S]{0,400}_clReset\(\);/.test(CON));
check("CANARY: nút ép server bỏ cache GitHub (refresh)",
  /_clFetchPage\(0, true\)/.test(CON));
// Bản cũ gán thẳng loadVersion vào onclick - đó chính là cả cái lỗi.
check("CANARY: không còn gán thẳng loadVersion vào nút",
  !/check\.onclick = loadVersion;/.test(CON));

// ============================================================
// 2. Không được ăn bản cũ trong bộ nhớ đệm
// ============================================================
// Mọi lời gọi khác ở trang này đều đã no-store; sót một chỗ là chỗ đó thành nguồn dữ liệu cũ,
// mà lại đúng chỗ hiển thị danh sách phiên bản.
// Từ 0.61.4 danh sách đi qua _clFetchPage (gọi THEO TRANG, dùng chung một lời gọi cho cả
// khung trên lẫn danh sách) - no-store phải nằm ở đó.
check("CANARY: /changelog nạp với cache no-store",
  /fetch\(q, \{ cache: "no-store" \}\)/.test(CON)
  || /fetch\("\/changelog", \{ cache: "no-store" \}\)/.test(CON));
check("CANARY: không còn lời gọi /changelog trần", !/fetch\("\/changelog"\)/.test(CON));
// Lấy cả 680 bản cho một trang vẽ 20 dòng là 923 KB mỗi lần - xem chú thích ở _clFetchPage.
check("CANARY: danh sách lấy THEO TRANG, không lấy cả kho",
  /\/changelog\?offset=\$\{offset\}&limit=\$\{CL_PAGE_SIZE\}/.test(CON));
// Khung trên và danh sách cùng cần những bản mới nhất; gọi mạng hai lần là trả tiền hai lần.
check("CANARY: khung 'có gì mới' dùng chung trang 0 với danh sách",
  /const loadChanges = async \(\) => \{[\s\S]{0,500}_clFetchPage\(0\)/.test(CON));
check("/version vẫn giữ no-store như cũ", /fetch\("\/version", \{ cache: "no-store" \}\)/.test(CON));

// ============================================================
// 3. Đổi trang giữa chừng thì đừng vẽ đè
// ============================================================
// napTimeline chạy bất đồng bộ; người dùng bấm nút rồi đi trang khác là kết quả về muộn và vẽ
// đè lên trang mới. Bộ đếm _renderGen có sẵn để chặn - phải giữ nó trong hàm mới.
check("CANARY: vẫn kiểm _renderGen trước khi vẽ", /myGen !== _renderGen/.test(CON));

console.log("");
if (fails.length) { console.log("THẤT BẠI " + fails.length + ": " + fails.join(", ")); process.exit(1); }
console.log("OK - test_kiem_tra_lai_nhat_ky: tất cả pass");
