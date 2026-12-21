/* i18n giao diện: từ điển phải khớp nhau, và mã chạy của dashboard KHÔNG được lấm lại tiếng Việt.
 *
 *     python tests/run.py i18n
 *
 * Vì sao có mục 6 (chốt chặn thoái lui). Việc dịch hơn 3.500 chuỗi giao diện kéo dài qua nhiều
 * lượt sửa tính năng khác. Không có chốt chặn thì chuyện xảy ra gần như chắc chắn: một lượt sửa
 * tính năng vội nhúng thẳng một chuỗi tiếng Việt vào file vừa dọn, không ai để ý, và vài tháng
 * sau cả file lấm lại như cũ.
 *
 * Trước đây test chỉ canh một danh sách file ĐÃ tuyên bố dọn xong (`I18N_MIGRATED`). Từ khi
 * mọi chữ hiện ra trong `dashboard/*.js` đã về từ điển, chiều canh đảo lại: MỌI file đều phải
 * sạch, trừ những file nằm trong `NGOAI_LE_DU_LIEU` vì tiếng Việt còn lại ở đó là DỮ LIỆU
 * (câu người dùng nói, lời dặn gửi AI, khoá lọc), và file ngoại lệ cũng bị khoá trần số dòng.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const I18N = path.join(ROOT, "dashboard", "i18n");

let loi = 0;
function check(ten, ok, chi_tiet = "") {
  console.log(`${ok ? "ok  " : "FAIL"} ${ten}${ok ? "" : "  " + chi_tiet}`);
  if (!ok) loi++;
}

const doc = (f) => JSON.parse(fs.readFileSync(path.join(I18N, f), "utf8"));
const vi = doc("vi.json");
const en = doc("en.json");

// ---- 1. Khớp key ----
const kVi = Object.keys(vi).sort();
const kEn = Object.keys(en).sort();
const thieu = kVi.filter((k) => !(k in en));
const thua = kEn.filter((k) => !(k in vi));

check("vi.json không rỗng", kVi.length > 20);
// Thiếu key ở bản dịch KHÔNG phải lỗi chết người (nó suy biến về tiếng Việt), nhưng vẫn báo
// để người dịch biết còn nợ gì. Ở giai đoạn này giữ mức cảnh báo cứng cho gọn.
check("en.json không thiếu key nào của vi.json", thieu.length === 0, thieu.slice(0, 8).join(", "));
// Key THỪA thì nguy hiểm hơn: nó nghĩa là bản dịch đang giữ một key đã bị xoá khỏi nguồn,
// hoặc gõ sai tên key - cả hai đều là chữ chết không bao giờ hiện ra.
check("en.json không có key lạ ngoài vi.json", thua.length === 0, thua.slice(0, 8).join(", "));

// ---- 2. Từ điển là DỮ LIỆU, không phải HTML ----
const coThe = (o) => Object.entries(o).filter(([, v]) => /<[a-z/!]/i.test(String(v)));
check("vi.json không chứa thẻ HTML", coThe(vi).length === 0, coThe(vi).map(([k]) => k).join(", "));
check("en.json không chứa thẻ HTML", coThe(en).length === 0, coThe(en).map(([k]) => k).join(", "));

// ---- 3. Chỗ điền {ten} phải khớp giữa hai bản ----
const chua = (v) => (String(v).match(/\{(\w+)\}/g) || []).sort().join(",");
const lechChua = kVi.filter((k) => k in en && chua(vi[k]) !== chua(en[k]));
check("chỗ điền {ten} khớp giữa vi và en", lechChua.length === 0, lechChua.slice(0, 6).join(", "));

// ---- 4. Không em dash (luật toàn dự án) ----
for (const [ten, o] of [["vi.json", vi], ["en.json", en]]) {
  const em = Object.entries(o).filter(([, v]) => String(v).includes("—"));
  check(`${ten} không dùng em dash`, em.length === 0, em.map(([k]) => k).join(", "));
}

// ---- 5. Bản tiếng Anh phải THẬT SỰ được dịch ----
// Chép nguyên tiếng Việt sang en.json thì test khớp key vẫn xanh mà người dùng vẫn thấy
// tiếng Việt. Bắt bằng dấu riêng của tiếng Việt; tên riêng ("Javis", "Telegram") không có dấu
// nên không dính.
const DAU_VIET = /[ăđơưảãạằắẳẵặầấẩẫậẻẽẹềếểễệỉĩịỏõọồốổỗộờớởỡợủũụừứửữựỳỷỹỵ]/i;
const chuaDich = Object.entries(en).filter(([, v]) => DAU_VIET.test(String(v)));
check("en.json không còn chuỗi tiếng Việt", chuaDich.length === 0,
      chuaDich.map(([k]) => k).slice(0, 6).join(", "));

// ---- 6. XƯNG HÔ: dùng "bạn", không dùng "anh" ----
// Javis phục vụ NHIỀU NGƯỜI, không phải một người. Xưng "anh" với người dùng là đoán giới
// tính và đoán quan hệ, và đoán sai với phần lớn người đọc. Chủ repo nói rõ điều này
// (2026-08-14) sau khi thấy chữ "anh" trong chính mấy chuỗi vừa thêm.
//
// Chỉ bắt "anh" đứng RIÊNG làm đại từ. "tiếng Anh", "nước Anh", "giọng Anh" là tên ngôn ngữ
// và quốc gia, hoàn toàn hợp lệ - bắt cả chúng thì test thành thứ phải đi vòng qua.
const XUNG_HO_SAI = /(?<![\p{L}])[Aa]nh(?![\p{L}])/u;
const NGOAI_LE = /(tiếng|nước|người|giọng)\s+[Aa]nh|[Aa]nh\s+ngữ|toàn\s+Anh/iu;
for (const [ten, o] of [["vi.json", vi], ["en.json", en]]) {
  const xau = Object.entries(o).filter(([, v]) => {
    const chuoi = String(v);
    return XUNG_HO_SAI.test(chuoi.replace(NGOAI_LE, ""));
  });
  check(`${ten} xưng "bạn" chứ không xưng "anh" với người dùng`, xau.length === 0,
        xau.map(([k]) => k).join(", "));
}

// ---- 6b. index.html: chữ tiếng Việt tĩnh PHẢI mang data-i18n ----
// Quét xong 0.51.0 thì mọi text node / thuộc tính title-placeholder-aria có dấu Việt trong
// index.html đều đã gắn khoá từ điển. Chốt lại để một dòng HTML thêm sau không lặng lẽ
// đứng ngoài bản dịch. Ngoại lệ là TÊN RIÊNG và chỗ JS tự quản.
//
// Vì sao có ID_JS_TU_QUAN: nút nào mang nhãn HAI TRẠNG THÁI thì nhãn phải do JS đặt, và gắn
// thêm data-i18n tĩnh là hỏng - applyDom() quét lại DOM mỗi lần đổi ngôn ngữ nên nó ghi đè
// nhãn động bằng nhãn tĩnh, tức nút nói sai đúng một nửa thời gian.
//   - themeToggle: theme.js đặt title theo tông sáng/tối.
//   - sslToggle:   branding.js đặt "Bật SSL" hay "Kích hoạt lại" theo trạng thái chứng chỉ.
{
  const html = fs.readFileSync(path.join(ROOT, "dashboard", "index.html"), "utf8")
    .replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>|<!--[\s\S]*?-->/g, "");
  const NGOAI_LE_TEXT = ["Ngọc Thu", "by Javis Foundation", "1.10×"];
  const ID_JS_TU_QUAN = ["themeToggle", "sslToggle"];
  const tuQuan = (attrs) => ID_JS_TU_QUAN.some((id) => attrs.includes('id="' + id + '"'));
  const chuaGan = [];
  for (const m of html.matchAll(/<([a-zA-Z0-9]+)((?:[^<>"]|"[^"]*")*)>([^<>]*)/g)) {
    const [, , attrs, text] = m;
    if (DAU_VIET.test(text) && !attrs.includes("data-i18n") && !tuQuan(attrs)
        && !NGOAI_LE_TEXT.some((x) => text.includes(x))) {
      chuaGan.push(text.trim().slice(0, 50));
    }
  }
  check("index.html: text node tiếng Việt nào cũng có data-i18n", chuaGan.length === 0,
        chuaGan.slice(0, 5).join(" | "));

  const attrChuaGan = [];
  for (const m of html.matchAll(/<[a-zA-Z0-9]+((?:[^<>"]|"[^"]*")*)>/g)) {
    const a = m[1];
    if (tuQuan(a)) continue;   // nhãn/title do JS đặt theo trạng thái - xem ID_JS_TU_QUAN
    for (const [att, can] of [["title", "data-i18n-title"], ["placeholder", "data-i18n-ph"],
                              ["aria-label", "data-i18n-aria"]]) {
      const mm = a.match(new RegExp('(?<![-\\w])' + att + '="([^"]*)"'));
      if (mm && DAU_VIET.test(mm[1]) && !a.includes(can)) attrChuaGan.push(`${att}=${mm[1].slice(0, 40)}`);
    }
  }
  check("index.html: title/placeholder/aria tiếng Việt nào cũng có data-i18n-*",
        attrChuaGan.length === 0, attrChuaGan.slice(0, 5).join(" | "));

  // Khoá nhắc trong HTML phải TỒN TẠI trong vi.json - gõ sai tên khoá là chữ trên màn hình
  // bị applyDom thay bằng chính cái khoá sai đó, và không test nào khác nhìn thấy.
  const khoaThieu = [];
  for (const m of html.matchAll(/data-i18n(?:-title|-ph|-aria)?="([^"]+)"/g)) {
    if (!(m[1] in vi)) khoaThieu.push(m[1]);
  }
  check("mọi khoá data-i18n trong index.html đều có trong vi.json", khoaThieu.length === 0,
        khoaThieu.slice(0, 6).join(", "));
}

// ---- 6c. Từ điển KHÔNG được sống sót qua bản cập nhật (khách báo 2026-08-30) ----
// vi.json được fetch không có ?v=, nên thiếu chốt là trình duyệt cache heuristic giữ bản cũ:
// code mới gọi khoá mới, màn hình in nguyên mã khoá kiểu `models.st_connected`. Ba tầng chắn,
// mỗi tầng một canary:
{
  const idx = fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "index.js"), "utf8");
  check("index.js fetch từ điển với cache: no-cache (luôn hỏi lại server, 304 là rẻ)",
        /fetch\("\/static\/i18n\/" \+ ma \+ "\.json", \{ cache: "no-cache" \}\)/.test(idx));
  check("applyDom KHÔNG ghi đè khi thiếu bản dịch (giữ chữ có sẵn thay vì in mã khoá)",
        idx.includes('v === el.getAttribute(attr) ? null : v'));

  const mainPy = fs.readFileSync(path.join(ROOT, "server", "main.py"), "utf8");
  check("server đóng dấu Cache-Control: no-cache cho /static/i18n/*.json",
        mainPy.includes('startswith("/static/i18n/")')
        && mainPy.includes('resp.headers["Cache-Control"] = "no-cache"'));

  // i18n/index.js nạp qua ?v= immutable 1 năm - sửa nội dung file mà quên bump là client cũ
  // giữ bản cũ VĨNH VIỄN. Bản sửa cache này nằm trong v=2, nên v phải >= 2 từ đây trở đi.
  const html = fs.readFileSync(path.join(ROOT, "dashboard", "index.html"), "utf8");
  const mV = html.match(/\/static\/i18n\/index\.js\?v=(\d+)/);
  check("index.html nạp i18n/index.js với v >= 2", mV && parseInt(mV[1], 10) >= 2,
        mV ? mV[0] : "không thấy");
}

// ---- 6d. Mọi khoá t("...") trong JS phải TỒN TẠI trong vi.json ----
// Bản đối xứng của kiểm tra 6b (bên đó lo index.html): gọi một khoá chưa khai là applyDom/t()
// rơi về chính cái khoá, và không test nào khác nhìn thấy cho tới khi người dùng thấy.
//
// Phải quét CẢ HÀM RÀO, không chỉ `t(`. Module nào được require() trong test node (chat-render,
// dataview, file-editor, chat-ask, background-strip, chat-acts, task-suggest, chat-slash,
// editor-cmds, graph) không gọi window.t thẳng mà bọc qua một hàm rào riêng - `tw()`, `dich()`
// hay `graphTw()` - để chạy được cả ngoài trình duyệt. Regex cũ chỉ bắt `t(`, mà sau chữ t của
// `tw(` là chữ w chứ không phải dấu ngoặc, nên phần lớn khoá của mấy file đó lọt lưới im lặng.
//
// Và quét MỌI file .js trong dashboard/ thay vì một danh sách chép tay: file mới thêm vào sau
// này tự động được canh, không phải nhớ ghi tên vào đây (chuyện không ai nhớ).
{
  const TEN_HAM = /(?<![\w.$])(?:window\.)?(?:graphTw|dich|tw|t)\(\s*"([a-z0-9_.]+)"/g;
  const thuMuc = path.join(ROOT, "dashboard");
  const cacFile = fs.readdirSync(thuMuc).filter((f) => f.endsWith(".js")).sort();
  const thieuJs = [];
  let soKhoa = 0;
  for (const f of cacFile) {
    const src = fs.readFileSync(path.join(thuMuc, f), "utf8");
    for (const m of src.matchAll(TEN_HAM)) {
      if (!m[1].includes(".")) continue;   // "ok", "vi" ... là tham số thường, không phải khoá
      soKhoa++;
      if (!(m[1] in vi)) thieuJs.push(`${f}:${m[1]}`);
    }
  }
  check("mọi khoá t(...)/tw(...) trong JS đều có trong vi.json", thieuJs.length === 0,
        thieuJs.slice(0, 6).join(", "));
  // Canary cho chính vòng quét: regex hỏng thì nó lặng lẽ quét 0 khoá và báo xanh mãi mãi.
  check("vòng quét THẬT SỰ thấy khoá trong JS (regex chưa hỏng)", soKhoa > 500, `${soKhoa} khoá`);
  // Và canary riêng cho nhánh hàm rào: chỉ đếm tổng thì xoá mất `tw|dich|graphTw` vẫn xanh.
  const raoDemDuoc = ["chat-render.js", "dataview.js", "graph.js"].every((f) => {
    const src = fs.readFileSync(path.join(thuMuc, f), "utf8");
    return [...src.matchAll(TEN_HAM)].some((m) => m[1].includes("."));
  });
  check("quét được cả khoá gọi qua hàm rào tw()/dich()/graphTw()", raoDemDuoc);
}

// ---- 6. CHỐT CHẶN THOÁI LUI ----
// MỌI file .js ngay dưới dashboard/ (và i18n/index.js) phải sạch tiếng Việt trong mã chạy. Quét
// cả thư mục thay vì một danh sách chép tay: file mới thêm sau này tự động bị canh, không phải
// nhớ ghi tên vào đây (chuyện không ai nhớ). vendor/ là mã bên thứ ba nên không quét.
//
// NGOAI_LE_DU_LIEU: file mà tiếng Việt còn lại là DỮ LIỆU chứ không phải chữ hiện ra - regex và
// danh sách từ khớp câu người Việt GÕ hoặc NÓI, lời dặn gửi cho AI, tên nhóm dùng làm khoá lọc.
// Dịch mấy thứ đó là làm hỏng tính năng: người dùng vẫn nói "javis ơi" dù giao diện đang tiếng
// Anh. Mỗi file ghi kèm `tran` = số dòng mã chạy có dấu Việt ĐO ĐƯỢC hôm nay.
//
// Trần là bánh cóc HAI CHIỀU, không phải mức trần lỏng:
//   - vượt trần: có người vừa nhúng chữ hiện ra vào file dữ liệu. Đưa chữ đó vào từ điển.
//   - dưới trần: cũng đỏ, đòi hạ trần xuống đúng số mới. Chừa khe là để ngỏ đúng chỗ đó cho một
//     chuỗi giao diện lọt vào sau này mà test vẫn xanh.
//   - về 0: bỏ hẳn file khỏi bảng, từ đó nó chịu luật sạch hoàn toàn như mọi file khác.
//
// Gập dấu kiểu `.replace(/[đĐ]/g, "d")` không cần vào bảng: viết ký tự bằng mã `đĐ`
// là giữ nguyên hành vi mà file vẫn sạch (chat-render.js, studio.js... đã làm vậy).
const NGOAI_LE_DU_LIEU = {
  "app.js": { tran: 12, vi_sao: "khối ngữ cảnh gửi cho AI (file đính kèm, FILE ĐANG MỞ) và tiền tố để bóc chúng khỏi bong bóng" },
  "chat-slash.js": { tran: 5, vi_sao: "lời dặn dùng skill gửi cho AI, và gập dấu tên skill" },
  // 2026-12-13: five of console.js's seven lines (the changelog classifier) moved with the Updates page to
  // console-settings.js.
  "console-settings.js": { tran: 5, vi_sao: "từ khoá xếp loại nhật ký thay đổi (đọc tiêu đề mục trong CHANGELOG tiếng Việt)" },
  // 2026-12-21: one more (the folding of the share search) moved with the Sharing page to share-page.js, which
  // writes the letters as \u escapes.
  "console.js": { tran: 1, vi_sao: "đơn vị thời gian người dùng gõ, tên danh mục làm khoá lọc, gập dấu" },
  "packs.js": { tran: 11, vi_sao: "tên nhóm của kho gói là khoá lọc data-kho-nhom, nhãn hiện ra đã dịch qua tw()" },
  "ui-context.js": { tran: 4, vi_sao: "khối [NGỮ CẢNH GIAO DIỆN: ...] gửi cho AI, server đọc đúng các nhãn này" },
  "voice-adaptive-ui.js": { tran: 1, vi_sao: "regex bóc lời gọi \"javis ơi\" người dùng nói" },
  "voice-attention.js": { tran: 1, vi_sao: "regex bắt lời gọi tên Javis nghe nhầm khi nói tiếng Việt" },
  "voice-chunker.js": { tran: 1, vi_sao: "liên từ tiếng Việt để cắt câu cho giọng đọc" },
  "voice-lang.js": { tran: 2, vi_sao: "Vietnamese letters used to recognise the language of the text being read" },
  "voice-turn-policy.js": { tran: 5, vi_sao: "regex phân loại câu người dùng nói (chờ, gọi, lệnh, chưa nói xong)" },
  "voice-turn.js": { tran: 13, vi_sao: "danh sách từ người dùng nói: bảo chờ, bảo dừng, tiểu từ, liên từ" },
};

// Bỏ chú thích trước khi soi: giải thích bằng tiếng Việt trong chú thích là chuyện TỐT và là quy
// ước của repo này. Chỉ mã chạy mới phải sạch. Chú thích được thay bằng dòng TRỐNG chứ không xoá
// hẳn, để số dòng báo lỗi khớp đúng số dòng trong file.
function dongVietTrongMaChay(src) {
  return src
    .replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ""))
    .split("\n")
    .map((d) => (d.trim().startsWith("//") ? "" : d))
    // Chú thích CUỐI DÒNG cũng phải bóc. Điều kiện "không đứng sau dấu hai chấm" là để
    // không cắt nhầm giữa một URL ("https://..."), chỗ mà hai dấu gạch chéo là dữ liệu
    // chứ không phải chú thích.
    .map((d) => d.replace(/(^|[^:])\/\/.*$/, "$1"))
    .map((d, i) => [i + 1, d])
    .filter(([, d]) => DAU_VIET.test(d));
}
{
  const thuMuc = path.join(ROOT, "dashboard");
  const cacFile = fs.readdirSync(thuMuc).filter((f) => f.endsWith(".js")).sort();
  const quet = [...cacFile.map((f) => ["dashboard/" + f, f]), ["dashboard/i18n/index.js", null]];
  let soDongDuLieu = 0;
  for (const [rel, ten] of quet) {
    const dinh = dongVietTrongMaChay(fs.readFileSync(path.join(ROOT, rel), "utf8"));
    const mau = dinh.slice(0, 3).map(([n, d]) => `${n}: ${d.trim().slice(0, 60)}`).join(" | ");
    const ngoaiLe = ten && NGOAI_LE_DU_LIEU[ten];
    if (!ngoaiLe) {
      check(`${rel} không còn chuỗi tiếng Việt trong mã chạy`, dinh.length === 0,
            `${dinh.length} dòng (chữ hiện ra thì đưa vào vi.json/en.json) ${mau}`);
      continue;
    }
    soDongDuLieu += dinh.length;
    check(`${rel}: tiếng Việt còn lại chỉ là dữ liệu, không vượt trần ${ngoaiLe.tran} dòng`,
          dinh.length <= ngoaiLe.tran,
          `${dinh.length} dòng - dòng mới là chữ hiện ra thì đưa vào từ điển. ${mau}`);
    check(`${rel}: trần ${ngoaiLe.tran} khớp số đo, không chừa khe`,
          dinh.length >= ngoaiLe.tran,
          dinh.length === 0 ? "đã sạch hẳn: bỏ file khỏi NGOAI_LE_DU_LIEU"
                            : `chỉ còn ${dinh.length} dòng: hạ tran xuống ${dinh.length}`);
  }
  // Bảng ngoại lệ không được giữ tên file đã đổi tên hoặc đã xoá: dòng chết làm người đọc tưởng
  // file đó còn được miễn.
  const chet = Object.keys(NGOAI_LE_DU_LIEU).filter((f) => !cacFile.includes(f));
  check("NGOAI_LE_DU_LIEU chỉ nhắc file có thật", chet.length === 0, chet.join(", "));
  check("mỗi ngoại lệ đều ghi lý do", Object.values(NGOAI_LE_DU_LIEU).every((x) => String(x.vi_sao || "").length > 10));
  // Canary cho chính vòng quét: regex hay bộ bóc chú thích hỏng thì nó lặng lẽ thấy 0 dòng và
  // báo xanh mãi mãi. File giọng nói CHẮC CHẮN còn chữ Việt, nên phải đếm được chúng.
  check("vòng quét THẬT SỰ thấy tiếng Việt trong file dữ liệu (bộ quét chưa hỏng)",
        cacFile.length > 40 && soDongDuLieu > 30, `${cacFile.length} file, ${soDongDuLieu} dòng`);
}

console.log("");
if (loi) {
  console.log(`ĐỎ ${loi} mục`);
  process.exit(1);
}
console.log("Tất cả xanh.");
